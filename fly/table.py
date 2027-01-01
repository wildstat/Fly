"""The data table: columns of equal length, plus which rows are selected and excluded."""

import datetime as dt
import re
from collections import namedtuple

import numpy as np

from . import design_record, stats
from . import formula as fx
from . import values as v
from .column import MEASURES, Column
from .commands import command, variable_name
from .errors import StatError, UnclearNumber, choose, suggest

# design is what is remembered about an experimental design, as design_record.py describes it, or None
State = namedtuple("State", "name columns selected excluded design", defaults=(None,))
Step = namedtuple("Step", "state command code logged")

UNDO_STEPS = 100
UNDO_BYTES = 300_000_000


def _frozen(array):
    array.flags.writeable = False
    return array


def _names(value, what="columns"):
    """Accept one name or a list of names."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    out = list(value)
    if len(set(out)) != len(out):
        raise StatError(f"The same name appears twice in {what}.")
    return out


def _whole(value, what, low, high):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise StatError(f"{what} must be a whole number.")
    if not low <= value <= high:
        raise StatError(f"{what} must be from {low} to {high}, not {value}.")
    return int(value)


def _guess_type(values):
    """The column type that suits a list of Python values."""
    if isinstance(values, np.ndarray) and values.dtype != object:
        return {"M": "date", "U": "text"}.get(values.dtype.kind, "number")
    present = [x for x in values if x is not None and x != ""]
    if all(isinstance(x, (bool, int, float, np.number, np.bool_)) for x in present):
        return "number"
    if all(isinstance(x, (dt.date, np.datetime64)) for x in present):
        return "date"
    return "text"


def _one_or_list(names):
    """One name on its own, however it was given, and None for no names."""
    if not isinstance(names, (list, tuple)):
        return names
    return names[0] if len(names) == 1 else list(names) or None


def _comma_note(name, texts, mark, decimal_mark):
    """A note, in a list, if numbers that could be read two ways were read with a decimal comma."""
    text = v.unclear(texts) if mark == "," and decimal_mark == "auto" else None
    return [f'"{name}" was read with a decimal comma, so {text} is {v.readings(text)[","]}.'] if text else []


class Table:
    """A data table. Make one with fly.open(path) or fly.table(name, columns)."""

    def __init__(self, name, columns=(), rows=None, selected=None, excluded=None, notes=()):
        columns = tuple(columns)
        n = len(columns[0].data) if columns else (rows or 0)
        for c in columns:
            if len(c.data) != n:
                raise StatError(f'Every column needs the same number of values, but "{c.name}" has '
                                f'{len(c.data)} and "{columns[0].name}" has {n}.')
        selected = np.zeros(n, bool) if selected is None else np.array(selected, bool)
        excluded = np.zeros(n, bool) if excluded is None else np.array(excluded, bool)
        self._state = State(self._check_name(name, "table"), columns, _frozen(selected), _frozen(excluded))
        self._running = False
        self._undo, self._redo = [], []
        self._log = []
        self.workspace = None
        self.origin = None  # the code that made this table
        self.variable = variable_name(self.name)
        self.version = 0
        self._saved = None  # the state last saved or opened
        self.notes = list(notes)
        self.unclear = None  # a number that set_cells last kept as text, because it could be read two ways
        names = [c.name for c in columns]
        for x in names:
            if names.count(x) > 1:
                raise StatError(f'There are two columns called "{x}".')
        self._recalculate()

    # ------------------------------------------------------------ looking

    @property
    def name(self):
        return self._state.name

    @property
    def column_names(self):
        """The column names, in order."""
        return [c.name for c in self._state.columns]

    @property
    def row_count(self):
        return len(self._state.selected)

    @property
    def selected_rows(self):
        """The numbers of the selected rows. The first row is 1."""
        return (np.flatnonzero(self._state.selected) + 1).tolist()

    @property
    def excluded_rows(self):
        """The numbers of the excluded rows. The first row is 1."""
        return (np.flatnonzero(self._state.excluded) + 1).tolist()

    @property
    def design(self):
        """What is remembered about the experimental design that this table was made as, or None."""
        return self._state.design

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def unsaved(self):
        """Would closing the table lose anything?"""
        now, then = self._state, self._saved
        if then is None:
            return bool(now.columns)
        return not (now.name == then.name and len(now.columns) == len(then.columns)
                    and all(a is b for a, b in zip(now.columns, then.columns)) and np.array_equal(now.excluded, then.excluded))

    def __len__(self):
        return self.row_count

    def __bool__(self):
        return True

    def column(self, name):
        """The Column with this name."""
        for c in self._state.columns:
            if c.name == name:
                return c
        raise StatError(f'There is no column called "{name}" in "{self.name}".{suggest(name, self.column_names)}')

    def array(self, column, rows="all"):
        """The values in a column as a NumPy array."""
        return self.column(column).data[self.find_rows(rows)].copy()

    def find_rows(self, rows):
        """Turn any way of naming rows into an array of True and False.

        "all", "none", "selected", "excluded", "included"
        5, [1, 2, 9], "1-5, 9"          row numbers, starting at 1
        'age > 30 and sex = "F"'        a condition
        """
        n, state = self.row_count, self._state
        if isinstance(rows, np.ndarray) and rows.dtype == bool:
            if len(rows) != n:
                raise StatError(f"Expected {n} true or false values, but was given {len(rows)}.")
            return rows
        if isinstance(rows, str):
            word = rows.strip().lower()
            simple = {"all": lambda: np.ones(n, bool), "none": lambda: np.zeros(n, bool),
                      "selected": lambda: state.selected, "excluded": lambda: state.excluded,
                      "included": lambda: ~state.excluded}
            if word in simple:
                return simple[word]()
            if not fx.ROW_LIST.fullmatch(rows):
                if not word:
                    raise StatError("Say which rows, such as: age > 30")
                return fx.matches(rows, self.column, n)
            spans = [[int(x) for x in part.split("-")] for part in rows.split(",")]
        elif isinstance(rows, (int, float, np.integer)) and not isinstance(rows, bool) and rows == rows // 1:
            spans = [[int(rows)]]
        elif isinstance(rows, (list, tuple, set, range, np.ndarray)):
            spans = [[_whole(x, "A row number", 1, max(n, 1))] for x in rows]
        else:
            raise StatError('Say which rows as a condition such as "age > 30", or as row numbers such as "1-5, 9".')
        out = np.zeros(n, bool)
        for span in spans:
            first, last = span[0], span[-1]
            if first > last:
                raise StatError(f"Rows {first}-{last} run backwards. Write {last}-{first}.")
            if first < 1 or last > n:
                raise StatError(f'There is no row {last if last > n else first}. "{self.name}" has {n} rows.')
            out[first - 1:last] = True
        return out

    def __repr__(self):
        return self.show()

    def show(self, rows=10, width=100):
        """The first rows as text, with a line about the table."""
        s = self._state
        facts = [f"{self.row_count:,} rows", f"{len(s.columns)} columns"]
        facts += [f"{int(x.sum()):,} {word}" for x, word in ((s.selected, "selected"), (s.excluded, "excluded")) if x.any()]
        lines = [f"{self.name}: " + ", ".join(facts)]
        shown = min(rows, self.row_count)
        blocks = [["", *(str(i + 1) + ("*" if s.selected[i] else "") + ("x" if s.excluded[i] else "")
                         for i in range(shown))]]
        used, hidden = max(map(len, blocks[0])), 0
        for i, c in enumerate(s.columns):
            decimals = c.decimals
            if c.type == "number" and decimals is None:
                texts = [f"{x:.6g}" if x == x and not float(x).is_integer() else v.show(x) for x in c.data[:shown]]
            else:
                texts = v.show_all(c.data[:shown], decimals)
            texts = [t if len(t) <= 24 else t[:23] + "…" for t in [c.name, *texts]]
            wide = max(map(len, texts))
            if used + wide + 2 > width and i:
                hidden = len(s.columns) - i
                break
            used += wide + 2
            blocks.append([t.ljust(wide) if c.type == "text" else t.rjust(wide) for t in texts])
        if len(s.columns) or shown:
            first = max(map(len, blocks[0]))
            blocks[0] = [t.ljust(first) for t in blocks[0]]
            lines += ["  ".join(parts).rstrip() for parts in zip(*blocks)]
        more = []
        if self.row_count > shown:
            more.append(f"{self.row_count - shown:,} more rows")
        if hidden:
            more.append(f"{hidden} more columns: {', '.join(self.column_names[-hidden:])}")
        if more:
            lines.append("... " + "; ".join(more))
        if s.selected[:shown].any() or s.excluded[:shown].any():
            lines.append("(* selected, x excluded)")
        return "\n".join(lines)

    # ------------------------------------------------------------ machinery

    @staticmethod
    def _check_name(name, what):
        if not isinstance(name, str) or not name.strip():
            raise StatError(f"A {what} needs a name.")
        if re.search(r"[\n\r\t]", name):
            raise StatError(f"A {what} name must fit on one line.")
        return name.strip()

    def _set(self, **changes):
        self._state = self._state._replace(**changes)

    def _put(self, column, changed=True):
        """Swap in a new version of a column, matched by name."""
        self._set(columns=tuple(column if c.name == column.name else c for c in self._state.columns))
        if changed:
            self._recalculate({column.name})

    def _keep_design(self, design):
        """Remember a design for as long as the table has its factors."""
        self._set(design=design_record.kept(design, self.column_names))
        return self

    def _take(self, index):
        """Keep the rows at these positions, in this order. -1 adds an empty row."""
        index = np.asarray(index, dtype=np.int64)

        def marks(x):
            return _frozen(np.where(index >= 0, x[index], False) if len(x) else np.zeros(len(index), bool))
        s = self._state
        self._set(columns=tuple(c.take(index) for c in s.columns), selected=marks(s.selected), excluded=marks(s.excluded))
        self._recalculate()

    def _recalculate(self, changed=None):
        """Work out formula columns again. changed names the columns that differ; None means all."""
        formulas = {c.name: fx.columns_used(c.formula) for c in self._state.columns if c.formula}
        if not formulas:
            return
        done, visiting = [], []

        def visit(name):
            if name in done or name not in formulas:
                return
            if name in visiting:
                raise StatError("These formulas go round in a circle: "
                                + " needs ".join(f'"{x}"' for x in visiting[visiting.index(name):] + [name]) + ".")
            visiting.append(name)
            for needed in sorted(formulas[name]):
                self.column(needed)
                visit(needed)
            visiting.pop()
            done.append(name)

        for name in formulas:
            visit(name)
        changed = None if changed is None else set(changed)
        for name in done:
            if changed is not None and name not in changed and not formulas[name] & changed:
                continue
            c = self.column(name)
            try:
                result = fx.evaluate(c.formula, self.column, self.row_count)
            except StatError as e:
                raise StatError(f'The formula for "{name}" doesn\'t work: {e}') from None
            measure = c.measure
            if result.type != c.type:
                measure = "nominal" if result.type == "text" else "continuous"
            self._put(c.change(type=result.type, data=result.data.copy(), measure=measure,
                               order=c.order if result.type == c.type else None,
                               decimals=c.decimals if result.type == "number" else None), changed=False)
            if changed is not None:
                changed.add(name)

    def _editable(self, name):
        c = self.column(name)
        if c.formula:
            raise StatError(f'"{name}" is worked out by a formula, so its values can\'t be typed in. '
                            f"Use remove_formula to turn it into ordinary values.")
        return c

    def _finish_change(self, name, given, before, code):
        self.version += 1
        self._redo.clear()
        if name == "select_rows" and given.get("mode", "replace") == "replace" and self._undo \
                and self._undo[-1].command in ("select_rows", "invert_selection") and self._last_logged(self._undo[-1].code) \
                and not (isinstance(given["rows"], str) and given["rows"].strip().lower() == "selected"):
            last = self._undo.pop()  # a new selection replaces the one just made
            before = last.state
            self._unrecord()
        self._undo.append(Step(before, name, code, self._record(code)))
        self._trim()

    def _trim(self):
        """Forget the oldest undo steps when there are many or they take too much memory."""
        del self._undo[:-UNDO_STEPS]
        seen, total = {id(c.data) for c in self._state.columns}, 0
        for i in range(len(self._undo) - 1, -1, -1):
            for c in self._undo[i].state.columns:
                if id(c.data) not in seen:
                    seen.add(id(c.data))
                    total += c.data.nbytes
            if total > UNDO_BYTES and i < len(self._undo) - 1:
                del self._undo[:i + 1]
                return

    @property
    def log(self):
        """The lines of code that repeat what has been done."""
        return self._log if self.workspace is None else self.workspace.log

    def _record(self, code):
        self.log.append(code)
        return code

    def _unrecord(self):
        self.log.pop()

    def _last_logged(self, code):
        return bool(self.log) and self.log[-1] == code

    def _adopt(self, result):
        """A new table made by a command joins this table's workspace."""
        if self.workspace is not None:
            self.workspace.add(result)
        else:
            result._log = self._log
            if result.variable == self.variable:
                result.variable += "_2"
            self._record(f"{result.variable} = {result.origin}")

    def _new_name(self, name, fallback):
        return fallback if name is None else name

    # ------------------------------------------------------------ rows

    @command("Rows")
    def select_rows(self, rows, mode="replace"):
        """Select rows, so that you can see them or act on them.

        rows: Which rows: a condition such as "age > 30", row numbers such as "1-5, 9",
            or "all", "none", "excluded" or "included".
        mode: "replace" starts a new selection, "add" selects these as well, "narrow" keeps only
            rows that are already selected and match, "remove" unselects these.
        """
        found, now = self.find_rows(rows), self._state.selected
        choose(mode, ("replace", "add", "narrow", "remove"), "mode")
        self._set(selected=_frozen({"replace": lambda: found.copy(), "add": lambda: now | found,
                                    "narrow": lambda: now & found, "remove": lambda: now & ~found}[mode]()))

    @command("Rows")
    def invert_selection(self):
        """Select the rows that are not selected, and unselect the rest."""
        self._set(selected=_frozen(~self._state.selected))

    @command("Rows")
    def exclude_rows(self, rows="selected"):
        """Leave rows out of calculations without deleting them.

        Excluded rows stay in the table. Statistics, summaries, stacking, splitting and joining ignore them.

        rows: Which rows, written as for select_rows.
        """
        self._set(excluded=_frozen(self._state.excluded | self.find_rows(rows)))

    @command("Rows")
    def include_rows(self, rows="selected"):
        """Bring excluded rows back into calculations.

        rows: Which rows, written as for select_rows.
        """
        self._set(excluded=_frozen(self._state.excluded & ~self.find_rows(rows)))

    @command("Rows")
    def add_rows(self, count=1, position=None):
        """Add empty rows.

        count: How many rows to add.
        position: The row number the first new row will have. Left out, rows go at the end.
        """
        n = self.row_count
        count = _whole(count, "The count", 1, 10_000_000)
        at = n if position is None else _whole(position, "The position", 1, n + 1) - 1
        self._take(np.concatenate([np.arange(at), np.full(count, -1), np.arange(at, n)]))

    @command("Rows")
    def delete_rows(self, rows="selected"):
        """Delete rows from the table.

        rows: Which rows, written as for select_rows.
        """
        gone = self.find_rows(rows)
        if not gone.any():
            raise StatError("There are no rows to delete. Select some rows first.")
        self._take(np.flatnonzero(~gone))

    @command("Rows")
    def sort_rows(self, by, descending=False):
        """Put the rows in order. Missing values go last.

        by: One column, or a list of columns with the most important first.
        descending: True for largest first, or a list of the columns to sort largest first.
        """
        by = _names(by)
        if not by:
            raise StatError("Choose at least one column to sort by.")
        down = by if descending in (True, 1) else _names(descending or [])
        for name in down:
            if name not in by:
                raise StatError(f'"{name}" is in descending but not in by.')
        keys = []
        for name in by:
            levels, codes = self.column(name).codes()
            keys.append(np.where(codes < 0, len(levels), len(levels) - 1 - codes if name in down else codes))
        self._take(np.lexsort(keys[::-1]))

    # ------------------------------------------------------------ cells

    @command("Cells")
    def set_cells(self, row, column, values, decimal_mark="auto"):
        """Type or paste values into cells.

        Pasting past the last row or column adds rows and columns. A column that is still empty takes the
        type of what is put in it.

        Text such as "1,5" is read as a number with a decimal comma. Text such as "1,234" could be 1234 or 1.234. If the
        other values don't settle it, it is refused in a column of numbers, and kept as text in an empty column.

        row: The row number of the first cell.
        column: The column of the first cell.
        values: One value, a list of values going down, or a list of rows. None is missing.
        decimal_mark: How decimals are written in text: "." for 1.5, "," for 1,5, or "auto" to decide from the values.
        """
        choose(decimal_mark, v.DECIMAL_MARKS, "decimal mark")
        n = self.row_count
        row = _whole(row, "The row", 1, n + 1)
        if isinstance(values, np.ndarray):
            values = values.tolist()
        if not isinstance(values, (list, tuple)):
            values = [[values]]
        elif not any(isinstance(r, (list, tuple)) for r in values):
            values = [[x] for x in values]
        if not values or not all(isinstance(r, (list, tuple)) for r in values):
            raise StatError("Give one value, a list of values, or a list of rows.")
        width = max(len(r) for r in values)
        self.column(column)
        first = self.column_names.index(column)
        if row - 1 + len(values) > n:
            self.add_rows(row - 1 + len(values) - n)
        while len(self.column_names) < first + width:
            self.add_column(self._free_column_name())
        blocks = [[r[k] if k < len(r) else None for r in values] for k in range(width)]
        texts = [v.number_texts(block) for block in blocks]
        marks = v.choose_marks(texts) if decimal_mark == "auto" else [decimal_mark] * width
        changed, notes, self.unclear = set(), [], None
        for name, block, written, mark in zip(self.column_names[first:first + width], blocks, texts, marks):
            c = self._editable(name)
            if c.type == "number" and c.missing().all():
                if all(x is None or isinstance(x, str) for x in block):
                    type = v.guess(written, mark)[0]
                    if type == "text" and mark is None:
                        text = v.unclear(written)
                        found = v.readings(text)
                        self.unclear = self.unclear or {"text": text, "readings": found}
                        notes.append(f'"{name}" was kept as text, because {text} could be {found["."]} or {found[","]}. To read it '
                                     "as numbers, undo this and choose a point or a comma as the decimal mark.")
                    elif type == "text" and decimal_mark != "auto" and v.possible_marks(written) == ("," if mark == "." else "."):
                        notes.append(f'"{name}" was kept as text, because its values are not numbers with "{mark}" as the '
                                     "decimal mark.")
                else:
                    type = _guess_type(block)
                if type != "number":
                    c = Column(name, type, v.empty(type, self.row_count), units=c.units, description=c.description)
            data = c.data.copy()
            try:
                if c.type == "number":
                    v.check_numbers(written, mark)
                for i, x in enumerate(block):
                    data[row - 1 + i] = v.to_stored(x, c.type, mark)
            except UnclearNumber:
                raise
            except StatError as e:
                raise StatError(f'{e} "{name}" holds {c.type} values.') from None
            if c.type == "number":
                notes += _comma_note(name, written, mark, decimal_mark)
            self._put(c.change(data=data), changed=False)
            changed.add(name)
        self._recalculate(changed)
        self.notes += notes

    @command("Cells")
    def fill_cells(self, column, value, rows="selected", decimal_mark="auto"):
        """Put the same value in many rows of a column.

        column: The column to fill.
        value: The value. None makes the cells missing.
        rows: Which rows, written as for select_rows.
        decimal_mark: How decimals are written in text: "." for 1.5, "," for 1,5, or "auto" to decide from the value.
            Text such as "1,234" could be either, so it is refused until you say.
        """
        choose(decimal_mark, v.DECIMAL_MARKS, "decimal mark")
        c, hit = self._editable(column), self.find_rows(rows)
        if not hit.any():
            raise StatError("There are no rows to fill. Select some rows first.")
        data = c.data.copy()
        mark = v.one_mark(v.number_texts([value]), decimal_mark) if c.type == "number" else "."
        data[hit] = v.to_stored(value, c.type, mark)
        self._put(c.change(data=data))

    @command("Cells")
    def replace_values(self, column, changes, into=None, decimal_mark="auto"):
        """Replace values throughout a column, for example to fix spellings or join groups.

        column: The column to change.
        changes: Old and new values, such as {"M": "male", "F": "female"}. None stands for missing.
            Write old numbers the way Fly shows them, with a decimal point.
        into: Name of a new column for the result. Left out, the column itself is changed.
        decimal_mark: How decimals are written in new values that are text: "." for 1.5, "," for 1,5, or "auto" to decide
            from the new values. If they could be read two ways, such as "1,234", they are refused until you say.
        """
        choose(decimal_mark, v.DECIMAL_MARKS, "decimal mark")
        c = self.column(column) if into is not None else self._editable(column)
        if not isinstance(changes, dict) or not changes:
            raise StatError('Give the old and new values, such as {"M": "male", "F": "female"}.')
        present = {v.to_python(x) for x in c.data}
        plan = {}
        for old, new in changes.items():
            key = v.to_python(v.to_stored(old, c.type))
            if key not in present:
                raise StatError(f'"{column}" has no value "{v.show(key) or "missing"}".'
                                f'{suggest(v.show(key), [v.show(x) for x in present])}')
            plan[key] = new
        type, mark, texts = c.type, ".", v.number_texts(plan.values())
        if type == "number":
            if all(t is None or v.is_number(t) for t in texts):
                mark = v.one_mark(texts, decimal_mark)
            else:
                type = "text"
        try:
            read = {old: v.to_python(v.to_stored(new, type, mark)) for old, new in plan.items()}
        except StatError:
            type = "text"
            read = {old: v.to_python(v.to_stored(new, type)) for old, new in plan.items()}
        plan = read
        fresh = [plan.get(v.to_python(x), v.to_python(x)) for x in c.data]
        data = v.to_array(fresh, type)
        order = None
        if c.order:
            order = tuple(dict.fromkeys(v.to_python(v.to_stored(plan.get(x, x), type)) for x in
                                        (v.to_python(v.to_stored(x, c.type)) for x in c.order)))
            order = tuple(v.show(x) if isinstance(x, dt.datetime) else x for x in order if x is not None)
        measure = "nominal" if type == "text" and c.measure == "continuous" else c.measure
        fresh = c.change(type=type, data=data, order=order, measure=measure, formula=None,
                         decimals=c.decimals if type == "number" else None)
        if into is None:
            self._put(fresh)
        else:
            self._insert(fresh.change(name=self._free(into)), self.column_names.index(column) + 2)
        if type == "number":
            self.notes += _comma_note(into or column, texts, mark, decimal_mark)

    # ------------------------------------------------------------ columns

    def _free(self, name):
        name = self._check_name(name, "column")
        if name in self.column_names:
            raise StatError(f'There is already a column called "{name}".')
        return name

    def _free_column_name(self):
        i = len(self.column_names) + 1
        while f"Column {i}" in self.column_names:
            i += 1
        return f"Column {i}"

    def _insert(self, column, position=None):
        columns = list(self._state.columns)
        at = len(columns) if position is None else _whole(position, "The position", 1, len(columns) + 1) - 1
        columns.insert(at, column)
        self._set(columns=tuple(columns))
        if len(columns) == 1 and len(column.data) != self.row_count:
            n = len(column.data)
            self._set(selected=_frozen(np.zeros(n, bool)), excluded=_frozen(np.zeros(n, bool)))
        self._recalculate({column.name})

    @command("Columns")
    def add_column(self, name, values=None, formula=None, type=None, position=None, decimal_mark="auto"):
        """Add a column, either empty, with values, or worked out by a formula.

        name: The name of the new column.
        values: A list with one value per row.
        formula: How to work the column out, such as "weight / height ^ 2". It stays up to date.
        type: "number", "text" or "date". Left out, it is decided from the values.
        position: Where the column goes, counting from 1. Left out, it goes last.
        decimal_mark: How decimals are written when type is "number" and the values are text: "." for 1.5, "," for 1,5, or
            "auto" to decide from the values. If they could be read two ways, such as "1,234", they are refused until you say.
        """
        choose(decimal_mark, v.DECIMAL_MARKS, "decimal mark")
        name, notes = self._free(name), []
        if values is not None and formula is not None:
            raise StatError("Give values or a formula, not both.")
        if type is not None:
            choose(type, v.TYPES, "type")
        if formula is not None:
            fx.parse(formula)
            if type is not None:
                raise StatError("The formula decides the type. Use number(), text() or date() in the formula to change it.")
            column = Column(name, "number", v.empty("number", self.row_count), formula=formula)
        elif values is not None:
            if isinstance(values, (str, dict)) or not hasattr(values, "__len__"):
                raise StatError("Give the values as a list, with one value per row.")
            if len(values) != self.row_count and (self.column_names or self.row_count):
                raise StatError(f'"{name}" has {len(values)} values, but the table has {self.row_count} rows.')
            type = type or _guess_type(values)
            mark = "."
            if type == "number" and not isinstance(values, np.ndarray):
                texts = v.number_texts(values)
                mark = v.one_mark(texts, decimal_mark, rows=True)
                notes = _comma_note(name, texts, mark, decimal_mark)
            column = Column(name, type, v.to_array(values, type, mark))
        else:
            column = Column(name, type or "number", v.empty(type or "number", self.row_count))
        self._insert(column, position)
        self.notes += notes

    @command("Columns")
    def add_linear_model_columns(self, y, x, interactions=None, squares=None, predicted=None, residuals=None):
        """Add the predicted values and the residuals of a linear model as two columns.

        The model is fitted as linear_model does, leaving out excluded rows. Every row that has values for x gets a predicted
        value, and the excluded ones too. The columns hold ordinary values, and don't change when the data do.

        y: The column to explain, as for linear_model.
        x: The columns that explain it, as for linear_model.
        interactions: Pairs of x columns, as for linear_model.
        squares: The continuous x columns to square, as for linear_model.
        predicted: The name of the column of predicted values. Left out, it is "Predicted" and the name of y.
        residuals: The name of the column of residuals, which are y minus the predicted value. Left out, it is "Residual" and
            the name of y.
        """
        from .linear_model import LinearModel
        model = LinearModel(self, y, x, interactions, squares)
        about = f"linear model of {model.y.name} on {', '.join(c.name for c in model.x)}"
        for given, usual, what, data in zip((predicted, residuals), ("Predicted", "Residual"), ("Predicted value", "Residual"),
                                            model.predicted_rows()):
            name = self._clear(f"{usual} {model.y.name}", self.column_names) if given is None else self._free(given)
            self._insert(Column(name, "number", data, description=f"{what} of a {about}", units=model.y.units))

    @command("Columns")
    def delete_columns(self, columns):
        """Delete columns from the table.

        columns: One column, or a list of columns.
        """
        gone = _names(columns)
        if not gone:
            raise StatError("Choose at least one column to delete.")
        for name in gone:
            self.column(name)
        for c in self._state.columns:
            if c.formula and c.name not in gone:
                needed = [x for x in gone if x in fx.columns_used(c.formula)]
                if needed:
                    raise StatError(f'"{needed[0]}" is used in the formula for "{c.name}". Delete "{c.name}" too, '
                                    f"or use remove_formula on it first.")
        self._set(columns=tuple(c for c in self._state.columns if c.name not in gone))
        self._keep_design(self.design)

    @command("Columns")
    def rename_column(self, column, name):
        """Change a column's name. Formulas that use it are updated.

        column: The column to rename.
        name: The new name.
        """
        old = self.column(column)
        if name == column:
            return
        name = self._free(name)
        self._set(columns=tuple(
            (c.change(name=name) if c is old else c).change(
                formula=c.formula and fx.rename_in(c.formula, column, name))
            for c in self._state.columns))
        if self.design:
            self._set(design=design_record.renamed(self.design, column, name))

    @command("Columns")
    def move_column(self, column, position):
        """Move a column to another place in the table.

        column: The column to move.
        position: Its new place, counting from 1 at the left.
        """
        c = self.column(column)
        rest = [x for x in self._state.columns if x is not c]
        rest.insert(_whole(position, "The position", 1, len(rest) + 1) - 1, c)
        self._set(columns=tuple(rest))

    @command("Columns")
    def set_column(self, column, type=None, measure=None, units=None, description=None, decimals=None, order=None,
                   invalid="refuse", decimal_mark="auto"):
        """Change what a column holds and how it is treated and shown. Settings left out stay as they are.

        column: The column to change.
        type: What is stored: "number", "text" or "date".
        measure: How analyses treat it: "continuous" for amounts, "ordinal" for ordered groups,
            "nominal" for groups with no order.
        units: The units, such as "mm". Use "" for none.
        description: A note about the column. Use "" for none.
        decimals: How many decimal places to show, 0 to 15, or "auto". The stored values don't change.
        order: The order of the groups, such as {"low", "medium", "high"}. Use {} for the usual order.
        invalid: What to do with values that don't fit a new type: "refuse" or "missing".
        decimal_mark: How decimals are written when text becomes numbers: "." for 1.5, "," for 1,5, or "auto" to decide
            from the values. If they could be read two ways, such as "1,234", they are refused until you say, whatever
            invalid is.
        """
        choose(decimal_mark, v.DECIMAL_MARKS, "decimal mark")
        c, notes = self.column(column), []
        choose(invalid, ("refuse", "missing"), "choice for invalid")
        if type is not None:
            choose(type, v.TYPES, "type")
            if type != c.type and c.formula:
                raise StatError(f'"{column}" gets its type from its formula. '
                                f"Use number(), text() or date() in the formula to change it.")
            mark = "."
            if type == "number" and c.type == "text":
                texts = v.number_texts(c.data)
                mark = v.mark_for_some(texts, decimal_mark)
                notes = _comma_note(column, [t if t and v.is_number(t) else None for t in texts], mark, decimal_mark)
            c = c.convert(type, invalid, mark)
        if measure is not None:
            choose(measure, MEASURES, "measure")
            if measure == "continuous" and c.type == "text":
                raise StatError(f'"{column}" holds text, so it can\'t be continuous. Change its type to number first.')
            c = c.change(measure=measure)
        if units is not None:
            c = c.change(units=str(units).strip())
        if description is not None:
            c = c.change(description=str(description).strip())
        if decimals is not None:
            if c.type != "number":
                raise StatError(f'"{column}" holds {c.type} values, so it has no decimal places.')
            c = c.change(decimals=None if decimals == "auto" else _whole(decimals, "The decimals", 0, 15))
        if order is not None:
            order = [v.to_python(v.to_stored(x, c.type)) for x in _names(order, "order")]
            levels = c.codes()[0]
            for x in order:
                if x not in levels:
                    raise StatError(f'"{column}" has no value "{v.show(x)}".{suggest(v.show(x), map(v.show, levels))}')
            c = c.change(order=tuple(v.show(x) if isinstance(x, dt.datetime) else x for x in order) or None)
        self._put(c, changed=type is not None)
        self.notes += notes

    @command("Columns")
    def set_formula(self, column, formula):
        """Work a column out by a formula. It stays up to date when the data change.

        column: The column to change. Its present values are replaced.
        formula: The formula, such as "log(income)" or "[Body mass] / 1000".
        """
        c = self.column(column)
        fx.parse(formula)
        self._put(c.change(formula=formula))

    @command("Columns")
    def remove_formula(self, column):
        """Turn a formula column into ordinary values that you can edit.

        column: The column to change. Its present values stay.
        """
        c = self.column(column)
        if not c.formula:
            raise StatError(f'"{column}" has no formula.')
        self._put(c.change(formula=None), changed=False)

    # ------------------------------------------------------------ questions

    @command("Questions", kind="query")
    def column_values(self, column, rows="all"):
        """The values in a column, as a list.

        column: The column to read.
        rows: Which rows, written as for select_rows.
        """
        return [v.to_python(x) for x in self.column(column).data[self.find_rows(rows)]]

    @command("Questions", kind="query")
    def column_settings(self, column):
        """Everything set for a column: its type, measure, formula, units, description, decimals and order.

        column: The column to look at.
        """
        c = self.column(column)
        return {"name": c.name, "type": c.type, "measure": c.measure, "formula": c.formula, "units": c.units,
                "description": c.description, "decimals": c.decimals, "order": list(c.order or [])}

    @command("Questions", kind="query")
    def column_statistics(self, columns=None):
        """Summary statistics, with one row for each column. Excluded rows are left out.

        Quartiles use linear interpolation, the default in R.

        columns: The columns to describe. Left out, all of them.
        """
        chosen = [self.column(x) for x in (_names(columns) or self.column_names)]
        keep = ~self._state.excluded
        out = {"column": [], "type": [], "measure": [], "count": [], "missing": [], "distinct": []}
        numeric = [s for s in stats.STATISTICS if s != "count"]
        dates = {"first": [], "last": []}
        out.update({s: [] for s in numeric})
        for c in chosen:
            data, missing = c.data[keep], c.missing()[keep]
            present = data[~missing]
            out["column"].append(c.name)
            out["type"].append(c.type)
            out["measure"].append(c.measure)
            out["count"].append(len(present))
            out["missing"].append(int(missing.sum()))
            out["distinct"].append(len(set(present.tolist())))
            for s in numeric:
                out[s].append(stats.compute(s, present) if c.type == "number" else None)
            is_date = c.type == "date" and len(present)
            dates["first"].append(present.min() if is_date else None)
            dates["last"].append(present.max() if is_date else None)
        types = {"column": "text", "type": "text", "measure": "text"}
        made = [Column(k, types.get(k, "number"), v.to_array(x, types.get(k, "number"))) for k, x in out.items()]
        if any(c.type == "date" for c in chosen):
            made += [Column(k, "date", v.to_array(x, "date")) for k, x in dates.items()]
        return Table(f"{self.name} column statistics", made)

    @command("Questions", kind="query")
    def value_counts(self, column):
        """The distinct values in a column, with how often each appears. Excluded rows are left out.

        column: The column to look at.
        """
        c = self.column(column)
        found, codes = c.codes()
        counts = np.bincount(codes[~self._state.excluded & (codes >= 0)], minlength=len(found))
        used = [(x, int(k)) for x, k in zip(found, counts) if k]
        total = sum(k for _, k in used)
        return Table(f"{column} value counts", [
            Column("value", c.type, v.to_array([x for x, _ in used], c.type)),
            Column("count", "number", v.to_array([k for _, k in used], "number")),
            Column("percent", "number", v.to_array([100 * k / total for _, k in used], "number"), decimals=1)])

    # ------------------------------------------------------------ graphs

    @command("Graphs", kind="query")
    def graph(self, x=None, y=None, overlay=None, color=None, panels_across=None, panels_down=None, separate=False,
              graph_type="auto", statistic="mean", stacked=False, bin_width="auto", title=None, x_title=None, y_title=None,
              width=800, height=500):
        """Draw a graph. In the window, this is GraphIt.

        Give the graph a name to use it, such as g = t.graph("height"). Then g.save("height.svg") saves it as a
        picture, and g.show() shows it in your web browser. Excluded rows, and rows with a missing value for x, y or
        the panels, are left out.

        x: The column across the graph, or a list of columns.
        y: The column up the graph, or a list of columns.
        overlay: A column of groups. Each gets a line, box or bar of its own, all on the same graph.
        color: The column that colors show: groups, or a continuous column. It colors points, lines, boxes and bars
            by their rows, and doesn't split them into groups.
        panels_across: A column of groups. Each gets a panel of its own, side by side.
        panels_down: A column of groups. Each gets a panel of its own, one below another.
        separate: Whether each pair of an x and a y column gets a graph of its own, instead of sharing one graph.
        graph_type: "points", "line_of_fit", "smooth_curve", "line", "bars", "histogram", "box_plot", "heatmap",
            or "auto" for the one that suits the columns.
        statistic: What a line or bars show of a continuous column: "mean", "median", "sum", "min" or "max".
        stacked: Whether the bars of different groups stand on top of each other. Only for counts and sums.
        bin_width: How wide the ranges of a histogram are, in days for a date, or "auto".
        title: The title. Left out, it names the columns. Use "" for none.
        x_title: The title of the x axis. Left out, it names the column. Use "" for none.
        y_title: The title of the y axis. Left out, it names the column. Use "" for none.
        width: The width of the picture, from 200 to 4000.
        height: The height of the picture, from 200 to 4000.
        """
        from .graph import SIZES, Graph
        return Graph(self, {
            "x": _one_or_list(x), "y": _one_or_list(y), "overlay": overlay, "color": color, "panels_across": panels_across,
            "panels_down": panels_down, "separate": bool(separate), "graph_type": graph_type,
            "statistic": statistic, "stacked": stacked, "bin_width": bin_width, "title": title, "x_title": x_title, "y_title": y_title,
            "width": _whole(width, "The width", *SIZES), "height": _whole(height, "The height", *SIZES)})

    # ------------------------------------------------------------ analyses

    @command("Analyses", kind="query")
    def one_variable_analysis(self, columns, overlay=None, test_mean=None, distributions=None):
        """Describe one column at a time, with graphs, statistics and 95% intervals.

        What is done depends on what a column is treated as. A continuous column gets a histogram, a box plot, statistics
        and quantiles. An ordinal or nominal column gets bars, counts and percents. The result is a report.

        columns: The column, or a list of columns. Each is analyzed on its own.
        overlay: A column of groups. Each group is described on its own, and they share the graphs and tables.
        test_mean: A number to compare the mean of each continuous column with, by a t test. Left out, there is no test.
        distributions: Distributions to fit to each continuous column: "all", or a list of these: "normal", "students_t",
            "logistic", "smallest_extreme_value", "largest_extreme_value", "exponential", "gamma", "lognormal", "weibull",
            "beta" and "smooth", a kernel density. All but "smooth" are tested and ranked by how well they fit.
        """
        from .analysis import one_variable
        return one_variable(self, _names(columns), overlay, test_mean, distributions)

    @command("Analyses", kind="query")
    def two_variable_analysis(self, y, x, overlay=None, equal_variances=False, distributions=None, fits="line"):
        """Describe how one column depends on another, with a graph, tests and 95% intervals.

        What is done depends on what the columns are treated as:
        continuous y and continuous x: a line of fit;
        continuous y and groups x: a comparison of the means of the groups;
        groups y and groups x: counts, percents and a test of independence;
        two groups y and continuous x: logistic regression.
        The result is a report.

        y: The column to explain, or a list of columns.
        x: The column that may explain it, or a list of columns. Every y is analyzed with every x.
        overlay: A column of groups. The analysis is done for each group on its own, and they share the graphs and tables.
        equal_variances: Whether groups are taken to vary equally around their means. If not, Welch's tests are used.
        distributions: When comparing means, distributions to fit to each group, which a panel beside the graph shows. Written
            as for one_variable_analysis. The panel shows the one that fits a group best, and "smooth" as well if it is chosen.
        fits: What to fit when x and y are both continuous. One of these or a list: "line", "quadratic", "cubic", "quartic",
            "quintic", "spline" (a smoothing spline), "bivariate_normal" and "kernel_density". The last two draw contours that
            hold 50, 75, 90 and 95 percent of the rows.
        """
        from .analysis import two_variables
        return two_variables(self, _names(y, "y"), _names(x, "x"), overlay, bool(equal_variances), distributions, fits)

    @command("Analyses", kind="query")
    def linear_model(self, y, x, interactions=None, squares=None, compare_groups_with="mean", predict=None):
        """Explain one continuous column with several others at the same time, by linear regression.

        The effect of each x is worked out with the others held still. The result is a report, with how well the model fits,
        a test of each term, estimates with 95% intervals, graphs of the residuals, and predictions if they are asked for.

        y: The column to explain. It must be continuous.
        x: The columns that may explain it: one or a list. Each can be continuous or groups.
        interactions: Pairs of x columns whose effects depend on each other, such as {{"dose", "age"}, {"dose", "sex"}}, or
            "all" for every pair.
        squares: The continuous x columns whose effect may bend: one, a list, or "all" for each of them.
        compare_groups_with: What the estimates of groups are compared with: "mean", the mean of all the groups, or "first",
            the first group. The fit, the tests of the terms and the predictions are the same.
        predict: Values of x to predict y for, such as {"dose": {10, 20}, "sex": "female"}. With several values, every
            combination is predicted. A continuous x without a value is put at about its mean, and groups without one are
            all predicted.
        """
        from .linear_model import linear_model
        return linear_model(self, y, x, interactions, squares, compare_groups_with, predict)

    @command("Analyses", kind="query")
    def evaluate_design(self, factors=None, interactions=None, squares=None, block=None, response=None, high_correlation=0.5):
        """Show which effects an experimental design can tell apart, and how precisely it estimates them.

        It uses only the settings of the factors, so it works before there are results, and for any table. The result is a report,
        with the effects that are completely mixed up (aliased), a graph and a list of the correlations between effects, how
        precise each estimate is, and how effects outside the model would bias it.

        factors: The columns that are factors: one, a list, or a map that also gives the low and high of continuous ones, such as
            {"Temperature": {150, 200}}. Left out, a design made in Fly uses its own factors, blocks and model.
        interactions: The pairs of factors whose interaction is in the model, such as {{"A", "B"}, {"A", "C"}}, or "all". The
            other pairs are looked at as effects outside the model.
        squares: The continuous factors whose square is in the model: one, a list, or "all". A square needs three different
            settings or more.
        block: A column that says which block each run is in.
        response: A column of results. Only the runs that have one are used, to see what can still be estimated without the others.
        high_correlation: From which size a correlation is listed as high, above 0 and up to 1.
        """
        from .design_evaluation import evaluate_design
        return evaluate_design(self, factors, interactions, squares, block, response, high_correlation)

    # ------------------------------------------------------------ new tables

    def _parts(self, columns, rows):
        """Plain copies of some columns, for a new table."""
        return [self.column(x).change(formula=None).take(rows) for x in columns]

    @command("New tables", kind="new table")
    def subset(self, rows="selected", columns=None, name=None):
        """Copy some rows and columns to a new table. Formula columns become ordinary values.

        rows: Which rows, written as for select_rows.
        columns: Which columns. Left out, all of them.
        name: The name of the new table.
        """
        index = np.flatnonzero(self.find_rows(rows))
        if not len(index):
            raise StatError("There are no rows to copy. Select some rows first.")
        return Table(self._new_name(name, f"{self.name} subset"), self._parts(_names(columns) or self.column_names, index),
                     excluded=self._state.excluded[index])._keep_design(self.design)

    @command("New tables", kind="new table")
    def summarize(self, columns=None, by=None, statistics=("count", "mean", "sd"), name=None):
        """Make a table of statistics, with one row for each group. Excluded rows are left out.

        The column called rows is the size of each group. Rows with a missing group make a group of their own.

        columns: The columns to summarize. Left out, only the group sizes are given.
        by: The column or columns that define the groups. Left out, all rows are one group.
        statistics: Any of "count", "mean", "sd", "min", "q1", "median", "q3", "max" and "sum".
        name: The name of the new table.
        """
        columns, by, statistics = _names(columns), _names(by, "by"), _names(statistics, "statistics")
        for s in statistics:
            choose(s, tuple(stats.STATISTICS), "statistic")
        rows = np.flatnonzero(~self._state.excluded)
        first, codes = self._groups(by, rows)
        made = self._parts(by, first)
        made.append(Column(self._clear("rows", by), "number",
                           np.bincount(codes, minlength=len(first)).astype(float)))
        for x in columns:
            c = self.column(x)
            for s in statistics:
                found = stats.grouped(s, c.data[rows], c.missing()[rows], codes, len(first), c.type, x)
                type = "date" if c.type == "date" and s != "count" else "number"
                made.append(Column(self._clear(f"{x}_{s}", [m.name for m in made]), type, v.to_array(found, type)))
        return Table(self._new_name(name, f"{self.name} summary"), made)

    @staticmethod
    def _clear(name, taken):
        out, i = name, 2
        while out in taken:
            out, i = f"{name} {i}", i + 1
        return out

    def _groups(self, by, rows):
        """Number the groups made by some columns, in sorted order with missing last.

        Returns (a row position from each group, the group number of each row).
        """
        if not by:
            return rows[:1] if len(rows) else np.array([-1]), np.zeros(len(rows), np.int64)
        keys = []
        for x in by:
            levels, codes = self.column(x).codes()
            codes = codes[rows]
            keys.append(np.where(codes < 0, len(levels), codes))
        _, first, group = np.unique(np.array(keys), axis=1, return_index=True, return_inverse=True)
        return rows[first], group.reshape(-1)

    @command("New tables", kind="new table")
    def stack(self, columns, label="label", value="value", name=None):
        """Turn several columns into one long column, with another column saying which each value came from.

        Excluded rows are left out. The other columns are repeated.

        columns: The columns to stack. They must be the same type.
        label: The name of the new column that says where each value came from.
        value: The name of the new column of values.
        name: The name of the new table.
        """
        columns = _names(columns)
        if len(columns) < 2:
            raise StatError("Choose at least two columns to stack.")
        parts = [self.column(x) for x in columns]
        for c in parts:
            if c.type != parts[0].type:
                raise StatError(f'"{parts[0].name}" holds {parts[0].type} values but "{c.name}" holds {c.type} values. '
                                f"Stacked columns must be the same type.")
        rows, k = np.flatnonzero(~self._state.excluded), len(columns)
        kept = self._parts([x for x in self.column_names if x not in columns], np.repeat(rows, k))
        labels = np.array(columns * len(rows), dtype=object)
        data = np.stack([c.data[rows] for c in parts], axis=1).reshape(-1)
        kept += [Column(self._check_name(label, "column"), "text", labels, order=tuple(columns), measure="nominal"),
                 Column(self._check_name(value, "column"), parts[0].type, data, measure=parts[0].measure)]
        return Table(self._new_name(name, f"{self.name} stacked"), kept)

    @command("New tables", kind="new table")
    def split(self, labels, values, by=None, name=None):
        """Turn one long column into several, with one new column for each label. The opposite of stack.

        Excluded rows are left out.

        labels: The column whose values become the new column names.
        values: The column whose values fill the new columns.
        by: The columns that say which values belong in the same row. Left out, all the other columns.
        name: The name of the new table.
        """
        key, c = self.column(labels), self.column(values)
        if labels == values:
            raise StatError("The labels and the values must be different columns.")
        by = _names(by, "by") or [x for x in self.column_names if x not in (labels, values)]
        if labels in by or values in by:
            raise StatError("The columns in by can't also be the labels or the values.")
        levels, codes = key.codes()
        rows = np.flatnonzero(~self._state.excluded & (codes >= 0))
        if not len(rows):
            raise StatError(f'There are no labels in "{labels}".')
        first, group = self._groups(by, rows)
        cell = group * len(levels) + codes[rows]
        found, counts = np.unique(cell, return_counts=True)
        if (counts > 1).any():
            where = np.flatnonzero(cell == found[counts > 1][0])[:2]
            raise StatError(f"Rows {rows[where[0]] + 1} and {rows[where[1]] + 1} belong in the same place. "
                            f"Add a column to by that tells them apart, such as an ID.")
        made = self._parts(by, first)
        for j, level in enumerate(levels):
            hit = codes[rows] == j
            if not hit.any():
                continue
            index = np.full(len(first), -1)
            index[group[hit]] = rows[hit]
            made.append(c.change(name=self._clear(v.show(level), [m.name for m in made]), formula=None, order=None).take(index))
        return Table(self._new_name(name, f"{self.name} split"), made)

    @command("New tables", kind="new table")
    def join(self, other, by, keep="matching", name=None):
        """Put the columns of two tables side by side, matching rows by shared columns.

        A row that matches several rows appears once for each. Missing values never match. Excluded rows are left out.

        other: The other table.
        by: The column or columns to match, which must be in both tables.
        keep: "matching" keeps only rows with a match, "first_table" also keeps every row of this
            table, "both_tables" keeps every row of both.
        name: The name of the new table.
        """
        self._check_table(other)
        by = _names(by, "by")
        choose(keep, ("matching", "first_table", "both_tables"), "choice for keep")
        if not by:
            raise StatError("Choose at least one column to match by.")
        sides = []
        for x in by:
            a, b = self.column(x), other.column(x)
            if a.type != b.type:
                raise StatError(f'"{x}" holds {a.type} values in "{self.name}" but {b.type} values in "{other.name}".')
            sides.append((a, b))

        def keys(table, k):
            rows = np.flatnonzero(~table._state.excluded)
            pairs = [side[k] for side in sides]
            gaps = np.any([c.missing()[rows] for c in pairs], axis=0)
            return rows, [None if gap else key for gap, key in
                          zip(gaps, zip(*[c.data[rows].tolist() for c in pairs]))]
        left_rows, left_keys = keys(self, 0)
        right_rows, right_keys = keys(other, 1)
        places = {}
        for row, key in zip(right_rows, right_keys):
            if key is not None:
                places.setdefault(key, []).append(row)
        left, right, matched = [], [], set()
        for row, key in zip(left_rows, left_keys):
            hits = places.get(key, []) if key is not None else []
            if hits:
                matched.add(key)
                left += [row] * len(hits)
                right += hits
            elif keep != "matching":
                left.append(row)
                right.append(-1)
        if keep == "both_tables":
            extra = [row for row, key in zip(right_rows, right_keys) if key is None or key not in matched]
            left += [-1] * len(extra)
            right += extra
        if not left:
            raise StatError("No rows match.")
        left, right = np.array(left), np.array(right)
        made = self._parts(self.column_names, left)
        for i, c in enumerate(made):
            if c.name in by:
                theirs = other.column(c.name).take(right)
                made[i] = c.change(data=np.where(left < 0, theirs.data, c.data))
        for c in other._parts([x for x in other.column_names if x not in by], right):
            taken = [m.name for m in made]
            made.append(c.change(name=self._clear(c.name if c.name not in taken else f"{c.name} ({other.name})", taken)))
        return Table(self._new_name(name, f"{self.name} joined"), made)._keep_design(self.design)

    @command("New tables", kind="new table")
    def append(self, other, name=None):
        """Put the rows of another table under the rows of this one, matching columns by name.

        Columns that are only in one table are missing for the rows of the other.

        other: The other table.
        name: The name of the new table.
        """
        self._check_table(other)
        n, m, made = self.row_count, other.row_count, []
        top = np.concatenate([np.arange(n), np.full(m, -1)])
        bottom = np.concatenate([np.full(n, -1), np.arange(m)])
        for x in self.column_names + [x for x in other.column_names if x not in self.column_names]:
            if x not in self.column_names:
                made += other._parts([x], bottom)
                continue
            c = self._parts([x], top)[0]
            if x in other.column_names:
                d = other._parts([x], bottom)[0]
                if c.type != d.type:
                    raise StatError(f'"{x}" holds {c.type} values in "{self.name}" but {d.type} values in "{other.name}".')
                c = c.change(data=np.concatenate([c.data[:n], d.data[n:]]))
            made.append(c)
        return Table(self._new_name(name, f"{self.name} appended"), made,
                     excluded=np.concatenate([self._state.excluded, other._state.excluded]))

    def _check_table(self, other):
        if not isinstance(other, Table):
            raise StatError(f'Expected another table, but was given "{other}".')
        if self.workspace is not None and other.workspace is None:
            self.workspace.add(other)

    # ------------------------------------------------------------ the whole table

    @command("Table")
    def rename_table(self, name):
        """Change the name of the table.

        name: The new name.
        """
        name = self._check_name(name, "table")
        if self.workspace is not None:
            self.workspace.check_free(name, self)
        self._set(name=name)

    @command("Table", kind="other")
    def save(self, path):
        """Save the table to a file, replacing any file already there.

        A .flytable file keeps everything: types, formulas, units and which rows are excluded.
        A .csv or .tsv file keeps only the names and values, for use in other programs.

        path: Where to save. The ending decides the format: .flytable, .csv or .tsv.
        """
        from . import files
        files.save(self, path)
        if str(path).lower().endswith(".flytable") or not (self._state.excluded.any() or any(c.formula for c in self._state.columns)):
            self._saved = self._state
        return self

    @command("Table", kind="other")
    def close(self):
        """Remove the table from the workspace. This does not delete any file."""
        if self.workspace is not None:
            self.workspace.remove(self)

    @command("Table", kind="other")
    def undo(self):
        """Take back the last change to this table."""
        if not self._undo:
            raise StatError("There is nothing to undo.")
        step = self._undo.pop()
        clean = self._last_logged(step.code)
        if clean:
            self._unrecord()
        else:
            self._record(f"{self.variable}.undo()")
        self._redo.append(Step(self._state, step.command, step.code, clean))
        self._undone(step)
        return self

    def _undone(self, step):
        self._state = step.state
        self.version += 1

    @command("Table", kind="other")
    def redo(self):
        """Repeat the last change that was undone."""
        if not self._redo:
            raise StatError("There is nothing to redo.")
        step = self._redo.pop()
        code = step.code if step.logged else f"{self.variable}.redo()"
        self._undo.append(Step(self._state, step.command, step.code, self._record(code)))
        self._state = step.state
        self.version += 1
        return self
