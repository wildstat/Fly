"""Opening and saving tables."""

import csv
import io
import json
import os
import re
from pathlib import Path

import numpy as np

from . import excel
from . import values as v
from .column import Column
from .errors import StatError, choose
from .table import Table, _whole

TEXT_KINDS = {".csv": ",", ".tsv": "\t", ".txt": None}
FORMAT = 1


def _path(path):
    if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
        raise StatError("Give the name of a file.")
    return Path(path).expanduser()


def _explain(error, path, doing):
    reasons = {FileNotFoundError: "it doesn't exist", PermissionError: "you don't have permission",
               IsADirectoryError: "it is a folder", NotADirectoryError: "its folder doesn't exist"}
    return StatError(f'Can\'t {doing} "{path}": {reasons.get(type(error), error.strerror or error)}.')


def open_table(path, name=None, header=True, missing=v.MISSING_WORDS, decimal_mark="auto", sheet=None, first_row="auto"):
    choose(decimal_mark, v.DECIMAL_MARKS, "decimal mark")
    first_row = None if first_row == "auto" else _whole(first_row, "The first row", 1, 1_000_000_000)
    table = _open(path, name, header, missing, decimal_mark, sheet, first_row)
    table._saved = table._state
    return table


def _open(path, name, header, missing, decimal_mark, sheet, first_row):
    path = _path(path)
    kind = path.suffix.lower()
    if kind in excel.ENDINGS:
        return _open_excel(path, name, header, missing, sheet, first_row)
    if sheet is not None:
        raise StatError(f'"{path.name}" has no sheets to choose from. Only Excel files do.')
    try:
        raw = path.read_bytes()
    except OSError as e:
        raise _explain(e, path, "open") from None
    if kind == ".flytable":
        return _read_native(raw, path, name)
    if kind in (".xls", ".xlsb"):
        raise StatError(f'Can\'t open "{path.name}". In Excel, save it as an Excel Workbook (.xlsx) first.')
    if kind not in TEXT_KINDS:
        raise StatError(f'Can\'t open "{path.name}". Fly opens .xlsx, .xlsm, .csv, .tsv, .txt and .flytable files.')
    return read_text(raw, name or path.stem, TEXT_KINDS[kind], header, missing, decimal_mark, first_row)


def _open_excel(path, name, header, missing, sheet, first_row):
    if sheet is not None and not isinstance(sheet, str):
        raise StatError("Give the sheet by its name, in quotes.")
    try:
        called, titles, columns, notes, column_notes = excel.read_excel(path, sheet, header, first_row, _missing_words(missing))
    except OSError as e:
        raise _explain(e, path, "open") from None
    names, name_notes = _column_names(titles, header)
    notes += name_notes + [f'"{x}" was {note}.' for x, note in zip(names, column_notes) if note]
    name = name or (f"{path.stem} {called}" if called else path.stem)
    return Table(name, [c.change(name=x) for c, x in zip(columns, names)], notes=notes)


def sheets(path):
    """The names of the sheets in an Excel file, and the one that is opened if none is chosen."""
    path = _path(path)
    if path.suffix.lower() not in excel.ENDINGS:
        raise StatError(f'"{path.name}" has no sheets. Only Excel files (.xlsx and .xlsm) do.')
    try:
        return excel.sheets(path)
    except OSError as e:
        raise _explain(e, path, "open") from None


def _missing_words(missing):
    return {"", *([missing] if isinstance(missing, str) else missing or ())}


def _column_names(given, header):
    """Names for the columns of a file, all different, and notes about those that had to be made up."""
    final, used, notes = [], set(), []
    for i, x in enumerate(given):
        neat = " ".join(x.split())
        x = neat or f"Column {i + 1}"
        base, k = x, 2
        while x in used:
            x, k = f"{base} {k}", k + 1
        if x != neat and header:
            notes.append(f'Column {i + 1} was named "{x}" because its name was {"repeated" if neat else "blank"}.')
        final.append(x)
        used.add(x)
    return final, notes


def _decode(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _delimiter(text, decimal_mark="auto"):
    """The separator that divides the first lines most evenly."""
    sample = [r for r in text[:20000].splitlines() if r.strip()][:20]
    best, score, commas = ",", 0, 0
    for d in (",", "\t", ";", "|"):
        counts = [len(r) - 1 for r in csv.reader(sample, delimiter=d)]
        if counts and min(counts) > 0 and min(counts) * (2 if len(set(counts)) == 1 else 1) > score:
            best, score = d, min(counts) * (2 if len(set(counts)) == 1 else 1)
        if d == ",":
            commas = score
    if best == "," and "," in text and not re.search(r"(?<!\d),|,(?!\d)", "\n".join(sample)):
        # Every comma is inside a number, so they may be decimal marks: 1,5;2,5
        others = [d for d in ("\t", ";", "|") if all(d in r for r in sample)]
        if others:
            return others[0]
        if not commas or decimal_mark == ",":
            return "\t"  # one column
    return best


def _choose_marks(columns, delimiter, decimal_mark):
    """Decide the decimal mark of each column of text. Returns the marks and notes about them.

    A column whose mark is None could be read two ways, and stays text.
    """
    if decimal_mark != "auto":
        other = "," if decimal_mark == "." else "."
        return [decimal_mark] * len(columns), [
            (i, f'kept as text, because its values are not numbers with "{decimal_mark}" as the decimal mark')
            for i, c in enumerate(columns) if v.possible_marks(c) == other]
    marks, notes = v.choose_marks(columns, delimiter == ";"), []
    for i, (cells, mark) in enumerate(zip(columns, marks)):
        if mark == ".":
            continue
        first = next(c.strip() for c in cells if c and ("," in c or "." in c))
        found = v.readings(first)
        if mark == ",":
            notes.append((i, f"read with a decimal comma, so {first} is {found[',']}"))
        else:
            notes.append((i, f"kept as text, because {first} could be {found['.']} or {found[',']}. To read it as numbers, open the "
                             "file again and choose a point or a comma as the decimal mark"))
    return marks, notes


def read_text(raw, name, delimiter=None, header=True, missing=v.MISSING_WORDS, decimal_mark="auto", first_row=None):
    """Read delimited text, deciding each column's type from all of its values."""
    text, missing, above = _decode(raw), _missing_words(missing), (first_row or 1) - 1
    if above:
        text = "".join(io.StringIO(text, newline="").readlines()[above:])
    if delimiter != "\t":
        delimiter = _delimiter(text, decimal_mark)
    csv.field_size_limit(10_000_000)
    reader, rows, lines = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), [], []
    try:
        for row in reader:
            rows.append(row)
            lines.append(reader.line_num + above)
    except csv.Error as e:
        raise StatError(f'Can\'t read "{name}" at line {reader.line_num + above}: {e}.') from None
    while rows and not rows[-1]:
        rows.pop()
    wide = max(map(len, rows), default=0)
    if wide > 1:
        kept = [(r, k) for r, k in zip(rows, lines) if r]
        rows, lines = [r for r, _ in kept], [k for _, k in kept]
    if not rows:
        raise StatError(f'"{name}" is empty.')
    if header:
        names, rows, lines = [x.strip() for x in rows[0]], rows[1:], lines[1:]
    else:
        names = [""] * wide
    for row, line in zip(rows, lines):
        if len(row) > len(names):
            if any(x.strip() for x in row[len(names):]):
                raise StatError(f'Line {line} of "{name}" has {len(row)} values, but there are {len(names)} column names.')
    final, notes = _column_names(names, header)
    columns = []
    cells = [[None if i >= len(r) or r[i].strip() in missing else r[i] for r in rows] for i in range(len(final))]
    marks, mark_notes = _choose_marks(cells, delimiter, decimal_mark)
    notes += [f'"{final[i]}" was {note}.' for i, note in mark_notes]
    for x, texts, mark in zip(final, cells, marks):
        type, data, note = v.guess(texts, mark)
        if note:
            notes.append(f'"{x}" was {note}.')
        columns.append(Column(x, type, data))
    return Table(name, columns, notes=notes)


def write_text(table, delimiter=","):
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\n")
    writer.writerow(table.column_names)
    data = [v.show_all(table.column(x).data) for x in table.column_names]
    if len(data) == 1:  # a lone empty cell must not look like a blank line
        out.writelines((f'"{x}"' if x == "" else _one(x, delimiter)) + "\n" for x in data[0])
    else:
        writer.writerows(zip(*data))
    return out.getvalue()


def _one(value, delimiter):
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator="").writerow([value])
    return out.getvalue()


def _pack(c):
    data = c.data.tolist() if c.type != "date" else [v.show(x) or None for x in c.data]
    if c.type == "number":
        data = [None if x != x else int(x) if x.is_integer() and abs(x) < 1e15 else x for x in data]
    keep = {"name": c.name, "type": c.type, "measure": c.measure, "formula": c.formula, "units": c.units,
            "description": c.description, "decimals": c.decimals, "order": list(c.order) if c.order else None}
    return {**{k: x for k, x in keep.items() if x not in (None, "")}, "values": data}


def write_native(table):
    return json.dumps({"fly_table": FORMAT, "name": table.name, "rows": table.row_count,
                       "excluded": table.excluded_rows, "columns": [_pack(c) for c in table._state.columns]},
                      ensure_ascii=False, allow_nan=False, indent=None, separators=(",", ":")) + "\n"


def _read_native(raw, path, name):
    try:
        saved = json.loads(raw.decode("utf-8"))
        version = saved["fly_table"]
        if version > FORMAT:
            raise StatError(f'"{path.name}" was saved by a newer version of Fly.')
        columns = []
        for c in saved["columns"]:
            c = dict(c)
            data = v.to_array(c.pop("values"), c["type"])
            order = c.pop("order", None)
            columns.append(Column(data=data, order=tuple(order) if order else None, **c))
        excluded = np.zeros(saved["rows"], bool)
        excluded[[x - 1 for x in saved["excluded"]]] = True
        return Table(name or saved["name"], columns, rows=saved["rows"], excluded=excluded)
    except StatError:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise StatError(f'"{path.name}" is damaged or is not a Fly table.') from None


def save(table, path):
    path = _path(path)
    kind = path.suffix.lower()
    if kind == ".flytable":
        text = write_native(table)
    elif kind in (".csv", ".tsv"):
        if not table.column_names:
            raise StatError("The table has no columns to save.")
        text = write_text(table, TEXT_KINDS[kind])
    else:
        raise StatError(f'Can\'t save as "{path.name}". End the name with .flytable, .csv or .tsv.')
    waiting = path.with_name(path.name + ".part")
    try:
        waiting.write_text(text, encoding="utf-8", newline="")
        os.replace(waiting, path)  # so a failure part way never spoils an existing file
    except OSError as e:
        waiting.unlink(missing_ok=True)
        raise _explain(e, path, "save") from None
