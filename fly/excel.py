"""Reading Excel files (.xlsx and .xlsm).

Such a file is a .zip that holds XML. Files come from other people, so nothing in them is trusted: macros and links are never
looked at, XML that defines its own entities is refused, and what a file may unpack to has a limit.
"""

import math
import posixpath
import re
import zipfile
import zlib
from datetime import datetime
from xml.parsers import expat

import numpy as np

from . import values as v
from .column import Column
from .errors import StatError, suggest

ENDINGS = (".xlsx", ".xlsm")
MOST_BYTES = 1_000_000_000  # that the parts of a file may unpack to
MOST_CELLS = 50_000_000  # in a table, empty ones included
MOST_REPEATED = 10_000_000  # rows of merged cells given a value
MOST_ROWS, MOST_COLUMNS = 1_048_576, 16_384  # Excel's own limits
MOST_TEXT = 1_000_000  # characters in a cell. Excel's own limit is 32,767

# What a cell holds. A code is a number shown with zeros in front, and hours are a time without a date. Unreadable cells are missing.
NUMBER, TEXT, DATE, HOURS, CODE, UNREADABLE = "number", "text", "date", "time", "code", "unreadable"

EPOCH = datetime(1970, 1, 1)
DAY = 86_400
# Excel's own numbers for formats that it does not write out
DATE_FORMATS = {14, 15, 16, 17, 22, *range(27, 32), 36, *range(50, 55), 57, 58}
TIME_FORMATS = {18, 19, 20, 21, *range(32, 36), 45, 47, 55, 56}
ELAPSED_FORMAT = 46


class _Damaged(Exception):
    """The file does not hold what an Excel file holds."""


# ---- the parts of a file

class _File:
    """An open Excel file: its sheets, and its other parts when they are asked for."""

    def __init__(self, path):
        self.unpacked = 0
        with path.open("rb") as f:
            old = f.read(8) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        if old:
            raise StatError(f'Can\'t open "{path.name}", because it has a password or was saved by an old version of Excel. In Excel, '
                            "save it as an Excel Workbook (.xlsx) without a password.")
        self.zip = zipfile.ZipFile(path)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.zip.close()

    def read(self, part, start, end=lambda tag: None, text=None):
        """Go through a part's XML, calling start(tag, settings), end(tag) and text(words). Tags come without their namespace."""
        try:
            info = self.zip.getinfo(part)
        except KeyError:
            raise _Damaged from None
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or info.flag_bits & 1:
            raise _Damaged
        self.unpacked += info.file_size  # never more than this is unpacked, whatever the file holds
        if self.unpacked > MOST_BYTES:
            raise StatError(f"This file is too large. It unpacks to more than {MOST_BYTES // 1_000_000:,} MB.")
        names = {}

        def local(tag):
            out = names.get(tag)
            if out is None:
                out = names[tag] = tag.rpartition(" ")[2]
            return out

        def refuse(*_):
            raise _Damaged
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.StartDoctypeDeclHandler = refuse  # Excel never writes one. Without it there are no entities to expand
        parser.StartElementHandler = lambda tag, settings: start(local(tag), settings)
        parser.EndElementHandler = lambda tag: end(local(tag))
        if text:
            parser.buffer_text = True
            parser.CharacterDataHandler = text
        with self.zip.open(info) as f:
            while chunk := f.read(1 << 16):
                parser.Parse(chunk, False)
        parser.Parse(b"", True)

    def links(self, part):
        """The parts that a part points to: {id: (kind, part)}. Links to anything outside the file are left out."""
        folder, name = posixpath.split(part)
        where, found = posixpath.join(folder, "_rels", name + ".rels"), {}

        def start(tag, settings):
            if tag == "Relationship" and settings.get("TargetMode") != "External":
                target = posixpath.normpath(posixpath.join("/" + folder, settings.get("Target", ""))).lstrip("/")
                found[settings.get("Id")] = settings.get("Type", "").rpartition("/")[2], target
        if where in self.zip.NameToInfo:
            self.read(where, start)
        return found

    def workbook(self):
        """Find the sheets: [(name, part, hidden)], in the order that Excel shows them."""
        main = next((target for kind, target in self.links("").values() if kind == "officeDocument"), "xl/workbook.xml")
        links, self.sheets, self.from_1904 = self.links(main), [], False

        def start(tag, settings):
            if tag == "workbookPr":
                self.from_1904 = settings.get("date1904") in ("1", "true")
            elif tag == "sheet":
                link = next((x for k, x in settings.items() if k.endswith(" id")), None)
                kind, part = links.get(link, (None, None))
                if kind == "worksheet":  # and not a sheet that is only a chart
                    self.sheets.append((settings["name"], part, settings.get("state", "visible") != "visible"))
        self.read(main, start)
        if not self.sheets:
            raise _Damaged
        parts = {kind: part for kind, part in links.values()}
        self.strings_part, self.styles_part = parts.get("sharedStrings"), parts.get("styles")
        return self

    def usual_sheet(self):
        """The first sheet that is not hidden."""
        return next((s for s in self.sheets if not s[2]), self.sheets[0])

    def strings(self):
        """The texts that cells refer to by number."""
        found, pieces, inside = [], [], {"t": 0, "rPh": 0}

        def start(tag, _):
            if tag == "si":
                pieces.clear()
            elif tag in inside:
                inside[tag] += 1

        def end(tag):
            if tag == "si":
                found.append(_text(pieces))
            elif tag in inside:
                inside[tag] -= 1

        def text(words):
            if inside["t"] and not inside["rPh"]:  # rPh is how to pronounce the text
                pieces.append(words)
        if self.strings_part:
            self.read(self.strings_part, start, end, text)
        return found

    def styles(self):
        """How each style shows a number: a pair of the kind it makes it, and the digits to fill with zeros."""
        codes, used, inside = {}, [], [False]

        def start(tag, settings):
            if tag == "numFmt":
                codes[int(settings["numFmtId"])] = settings.get("formatCode", "")
            elif tag == "cellXfs":
                inside[0] = True
            elif tag == "xf" and inside[0]:
                used.append(int(settings.get("numFmtId", 0)))

        def end(tag):
            if tag == "cellXfs":
                inside[0] = False
        if self.styles_part:
            self.read(self.styles_part, start, end)
        return [_kind_of_format(x, codes.get(x)) for x in used]


def _text(pieces):
    """Put a cell's text together. Excel writes characters that XML can't hold as _x000D_."""
    out = "".join(pieces)
    if len(out) > MOST_TEXT:
        raise _Damaged
    if "_x" in out:
        out = re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m[1], 16)), out)
        out = out.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return out.replace("\r\n", "\n")


def _kind_of_format(number, code):
    """(NUMBER, 0), (DATE, 0), (HOURS, 1 if it can pass 24 hours), or (CODE, how many digits to show)."""
    if code is None:
        return (DATE, 0) if number in DATE_FORMATS else (HOURS, 1) if number == ELAPSED_FORMAT else \
            (HOURS, 0) if number in TIME_FORMATS else (NUMBER, 0)
    code = re.sub(r'"[^"]*"?|[\\_*].', "", code).split(";")[0].lower()
    if re.fullmatch("0{2,}", code):
        return CODE, len(code)
    if re.search(r"\[(h+|m+|s+)\]", code):
        return HOURS, 1
    code = re.sub(r"\[[^\]]*\]|am/pm|a/p|general", "", code)
    if re.search("[yd]", code):
        return DATE, 0
    if re.search("[hs]", code):
        return HOURS, 0
    return (DATE, 0) if "m" in code else (NUMBER, 0)


# ---- the cells of a sheet

class _Cells:
    """The cells of one sheet that hold something. columns is {column: ([rows], [kinds], [values])}, all counted from 1."""

    def __init__(self, file, part):
        self.columns, self.merged, self.hidden_rows = {}, [], 0
        self.errors, self.unsaved, self.bad_dates = [], [], []  # the cells with each problem
        self.texts, self.styles, self.from_1904 = file.strings(), file.styles(), file.from_1904
        self.row = self.column = 0
        self.in_data = self.keep = self.formula = False
        self.pieces, self.pronounced, self.letters = [], 0, {}
        file.read(part, self.start, self.end, self.words)
        self.repeat_merged()

    def start(self, tag, settings):
        if tag == "c":
            at = settings.get("r")
            if at:
                letters = at.rstrip("0123456789")
                column = self.letters.get(letters)
                if column is None:
                    column = self.letters[letters] = _column_number(letters)
                self.column = column
            else:
                self.column += 1
            self.type, self.style = settings.get("t", "n"), settings.get("s")
            self.pieces, self.formula = [], False
        elif tag in ("v", "t"):
            self.keep = self.in_data and not self.pronounced
        elif tag == "f":
            self.formula = True
        elif tag == "rPh":
            self.pronounced += 1
        elif tag == "row":
            at = settings.get("r")
            self.row, self.column = int(at) if at else self.row + 1, 0
            if not 1 <= self.row <= MOST_ROWS:
                raise _Damaged
            self.hidden_rows += settings.get("hidden") in ("1", "true")
        elif tag == "sheetData":
            self.in_data = True
        elif tag == "mergeCell":
            first, _, last = settings["ref"].partition(":")
            (top, left), (bottom, _) = _position(first), _position(last or first)
            if bottom > top:
                self.merged.append((top, bottom, left))

    def words(self, words):
        if self.keep:
            self.pieces.append(words)

    def end(self, tag):
        if tag in ("v", "t"):
            self.keep = False
        elif tag == "c" and self.in_data:
            if self.pieces:
                self.add(_text(self.pieces))
            elif self.formula and self.type != "str":
                self.unsaved.append((self.row, self.column))
                self.put(UNREADABLE, None)
        elif tag == "rPh":
            self.pronounced -= 1
        elif tag == "sheetData":
            self.in_data = False

    def put(self, kind, value):
        if not 1 <= self.column <= MOST_COLUMNS or not self.row:
            raise _Damaged
        cells = self.columns.get(self.column)
        if cells is None:
            cells = self.columns[self.column] = [], [], []
        cells[0].append(self.row)
        cells[1].append(kind)
        cells[2].append(value)

    def add(self, text):
        """Keep a cell, given what the file holds for it."""
        if self.type == "n":
            return self.add_number(float(text))
        if self.type == "s":
            at = int(text)
            if at < 0:
                raise _Damaged
            text = self.texts[at]
        elif self.type == "b":
            text = "TRUE" if text.strip() in ("1", "true") else "FALSE"
        elif self.type == "e":
            self.errors.append((self.row, self.column))
            return self.put(UNREADABLE, None)
        elif self.type == "d":
            date = v.parse_date(text)
            if date is not None:
                return self.put(DATE, int(date.astype(np.int64)))
        if text.strip():
            self.put(TEXT, text)

    def add_number(self, x):
        if not math.isfinite(x):
            return self.put(UNREADABLE, None)
        kind, detail = NUMBER, 0
        if self.style:
            at = int(self.style)
            if 0 <= at < len(self.styles):
                kind, detail = self.styles[at]
        if kind == HOURS and not detail and x >= 1:
            kind = DATE  # a date of which only the time is shown
        if kind == CODE:
            digits = str(int(x)) if x >= 0 and x.is_integer() else ""
            kind, x = (CODE, digits.zfill(detail)) if 0 < len(digits) < detail else (NUMBER, x)
        elif kind == HOURS:
            x = round(x * DAY, 3) / 3600
        elif kind == DATE:
            x = self.seconds(x)
            if x is None:
                self.bad_dates.append((self.row, self.column))
                kind = UNREADABLE
        self.put(kind, x)

    def seconds(self, days):
        """The seconds from 1970 of a date that Excel keeps as days, or None if it isn't one."""
        if self.from_1904 and days >= 0:
            days += 1462
        elif days < 1:
            return None  # shown as 0 January 1900. It usually comes from a formula about an empty cell
        elif days < 60:
            days += 1  # Excel counts 29 February 1900, which never was
        out = round((days - 25_569) * DAY)
        return out if out < 253_402_300_800 else None  # the year 10000

    def repeat_merged(self):
        """Give every row of a merged cell its value. Excel keeps it only in the first."""
        self.repeated, room = [], MOST_REPEATED
        last = max((max(cells[0]) for cells in self.columns.values()), default=0)
        by_column = {}
        for top, bottom, left in self.merged:
            by_column.setdefault(left, []).append((top, min(bottom, last)))
        for left, blocks in by_column.items():
            cells = self.columns.get(left)
            if not cells:
                continue
            at = {row: i for i, row in enumerate(cells[0])}
            for top, bottom in sorted(blocks):
                room -= max(0, bottom - top)
                if room < 0:
                    raise _Damaged
                if top in at and bottom > top:
                    kind, value = cells[1][at[top]], cells[2][at[top]]
                    for row in range(top + 1, bottom + 1):
                        if row not in at:
                            for part, x in zip(cells, (row, kind, value)):
                                part.append(x)
                    if any(row not in at for row in range(top + 1, bottom + 1)):
                        self.repeated.append((top, left))


def _column_number(letters):
    if not 1 <= len(letters) <= 3 or not letters.isascii() or not letters.isupper():
        raise _Damaged
    out = 0
    for x in letters:
        out = out * 26 + ord(x) - 64
    return out


def _position(cell):
    """B5 as (5, 2)."""
    cell = cell.replace("$", "")
    letters = cell.rstrip("0123456789")
    row = int(cell[len(letters):])
    if not 1 <= row <= MOST_ROWS:
        raise _Damaged
    return row, _column_number(letters)


def _cell(position):
    """(5, 2) as B5."""
    row, column = position
    letters = ""
    while column:
        column, x = divmod(column - 1, 26)
        letters = chr(65 + x) + letters
    return f"{letters}{row}"


def _shown(kind, value):
    """A cell's value as text."""
    if kind == DATE:
        return v.show(np.datetime64(value, "s"))
    if kind == HOURS:
        seconds = round(value * 3600)
        minutes, seconds = divmod(abs(seconds), 60)
        return f"{'-' if value < 0 else ''}{minutes // 60}:{minutes % 60:02d}" + (f":{seconds:02d}" if seconds else "")
    return v.show(value)


# ---- what Fly uses

def _opened(path, work):
    """Do some work with an Excel file, explaining what is wrong with a file that can't be read."""
    try:
        with _File(path) as file:
            return work(file.workbook())
    except StatError:
        raise
    except OSError as e:
        if e.errno is not None:
            raise
    except (_Damaged, expat.ExpatError, zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError, KeyError,
            IndexError, OverflowError):
        pass
    raise StatError(f'"{path.name}" is damaged or is not an Excel file.') from None


def sheets(path):
    """The names of an Excel file's sheets, in the order that Excel shows them, and the one that is opened if none is chosen."""
    return _opened(path, lambda file: ([name for name, _, _ in file.sheets], file.usual_sheet()[0]))


def read_excel(path, sheet=None, header=True, first_row=None, missing=()):
    """Read one sheet. Returns its name if the file has several (otherwise None), a list of names and columns, and notes."""
    return _opened(path, lambda file: _read_sheet(file, path, sheet, header, first_row, missing))


def _read_sheet(file, path, wanted, header, first_row, missing):
    names, notes = [name for name, _, _ in file.sheets], []
    if wanted is None:
        name, part, _ = file.usual_sheet()
        others = [f'"{x}"' for x in names if x != name]
        if others:
            listed = ", ".join(others[:10]) + (f" and {len(others) - 10} more" if len(others) > 10 else "")
            notes.append(f'"{path.name}" has {len(names)} sheets, and "{name}" was opened. To open another, open the file again and '
                         f"choose its sheet: {listed}.")
    else:
        found = next((s for s in file.sheets if s[0] == wanted), None) or \
            next((s for s in file.sheets if s[0].casefold() == wanted.casefold()), None)
        if not found:
            listed = ", ".join(f'"{x}"' for x in names[:20])
            raise StatError(f'"{path.name}" has no sheet called "{wanted}".{suggest(wanted, names)} It has: {listed}.')
        name, part, _ = found
    cells = _Cells(file, part)
    rows = _rows(cells, header, first_row, notes)
    if not len(rows):
        raise StatError(f'The sheet "{name}" of "{path.name}" is empty' + (f" from row {first_row} on." if first_row else "."))
    top = int(rows[0])
    data = rows[1:] if header else rows
    columns = {at: cells.columns[at] for at in sorted(cells.columns) if max(cells.columns[at][0]) >= top}
    if len(data) * len(columns) > MOST_CELLS:
        raise StatError(f'The sheet "{name}" of "{path.name}" is too large. Its values are spread over {len(data):,} rows '
                        f"and {len(columns):,} columns.")
    _tell_problems(cells, top, notes)
    titles, out, column_notes = [], [], []
    for at, (places, kinds, values) in columns.items():
        title, kept = "", []
        for row, kind, value in zip(places, kinds, values):
            if header and row == top:
                title = "" if kind == UNREADABLE else _shown(kind, value)
            elif row >= top and kind != UNREADABLE and not (kind == TEXT and value.strip() in missing):
                kept.append((row, kind, value))
        made, note = _column(kept, at, data)
        titles.append(title)
        out.append(made)
        column_notes.append(note)
    return name if len(names) > 1 else None, titles, out, notes, column_notes


def _rows(cells, header, first_row, notes):
    """The numbers of the rows that hold something, from the first row of the table. Titles above the column names are left out."""
    if not cells.columns:
        return np.empty(0, np.int64)
    each = [np.unique(np.array(c[0], dtype=np.int64)) for c in cells.columns.values()]
    rows, filled = np.unique(np.concatenate(each), return_counts=True)
    if first_row is not None:
        return rows[rows >= first_row]
    if header and filled[0] == 1 and (filled > 1).any():
        start = int(np.argmax(filled > 1))
        left = f"Row {rows[0]} was" if start == 1 else f"Rows {rows[0]} to {rows[start - 1]} were"
        notes.append(f"{left} left out, because the column names seem to be in row {rows[start]}. If they are not, open the file again and "
                     "choose the first row.")
        return rows[start:]
    return rows


def _tell_problems(cells, top, notes):
    def tell(places, one, several):
        places = sorted(p for p in places if p[0] >= top)
        if len(places) == 1:
            notes.append(f"Cell {_cell(places[0])} {one}, so it is missing.")
        elif places:
            notes.append(f"{len(places):,} cells {several}, so they are missing. The first is {_cell(places[0])}.")
    tell(cells.errors, "holds an error, such as #N/A", "hold errors, such as #N/A")
    tell(cells.unsaved, "has a formula without a saved result", "have formulas without a saved result")
    tell(cells.bad_dates, "has a date before 1900 or after 9999", "have dates before 1900 or after 9999")
    repeated = [p for p in cells.repeated if p[0] >= top]
    if repeated:
        notes.append(f"The value of a cell merged over several rows was put in each of them. The first is {_cell(min(repeated))}.")
    if cells.hidden_rows:
        rows = "1 row that is hidden" if cells.hidden_rows == 1 else f"{cells.hidden_rows:,} rows that are hidden"
        notes.append(f"The sheet has {rows} in Excel. Hidden rows were read too.")


def _column(kept, at, data):
    """Make a column from its cells, which each have a row, a kind and a value. Returns it without a name, and a note or None."""
    first = {}
    for row, kind, _ in kept:
        first.setdefault(kind, row)
    kinds, where = set(first), np.searchsorted(data, [row for row, _, _ in kept]) if kept else []
    units, note = "", None
    if kinds <= {NUMBER} or kinds == {HOURS} or kinds == {DATE}:
        type = "date" if kinds == {DATE} else "number"
        out = v.empty(type, len(data))
        if kept:
            values = [value for _, _, value in kept]
            out[where] = np.array(values, dtype=np.int64).astype("datetime64[s]") if type == "date" else values
        if kinds == {HOURS}:
            _, _, value = kept[0]
            units, note = "hours", f"read in hours, so {_shown(HOURS, value)} is {v.show(float(f'{value:.6g}'))}"
    else:
        type, out = "text", v.empty("text", len(data))
        for i, (_, kind, value) in zip(where, kept):
            out[i] = _shown(kind, value)
        if kinds == {TEXT}:
            looks, _, reason = v.guess([value for _, _, value in kept])
            note = reason if looks == "text" else (
                f"kept as text, because Excel holds its {looks}s as text. To use them as {looks}s, change what the column holds to {looks}")
        elif CODE in kinds and kinds <= {NUMBER, CODE}:
            note = "kept as text because some values start with 0, like a code"
        else:
            words = [f"cell {_cell((row, at))} holds {'text' if kind == TEXT else f'a {NUMBER if kind == CODE else kind}'}"
                     for kind, row in sorted(first.items(), key=lambda x: x[1])][:2]
            note = f"kept as text, because {' and '.join(words)}"
    return Column("", type, out, units=units), note
