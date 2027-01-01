"""The formula language, used for formula columns and for choosing rows.

    weight / height ^ 2
    if([Body mass] > 4000, "heavy", "light")
    species in {"Adelie", "Gentoo"} and year >= 2008

A formula is read into a small tree and worked out one whole column at a time.
It can only use columns and the functions listed here, so it is safe to accept
formulas from other programs.
"""

import datetime as dt
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from . import stats
from . import values as v
from .errors import StatError, suggest

KEYWORDS = ("and", "or", "not", "in", "missing", "true", "false")
_NAME = r"[^\W\d][\w.]*"
_TOKEN = re.compile(rf"""
    (?P<space>\s+)
  | (?P<number>(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?)
  | (?P<text>"(?:[^"]|"")*"|'(?:[^']|'')*')
  | (?P<column>\[(?:[^\]]|\]\])+\])
  | (?P<name>{_NAME})
  | (?P<variable>\$[^\W\d]\w*)
  | (?P<op>\*\*|<=|>=|==|!=|<>|[-+*/^<>=(),{{}}])
""", re.VERBOSE)
_INSERTED = re.compile(r"\[\$+[^\W\d]\w*\]")
ROW_WORDS = ("all", "none", "selected", "excluded", "included")
ROW_LIST = re.compile(r"\s*\d+(\s*-\s*\d+)?(\s*,\s*\d+(\s*-\s*\d+)?)*\s*")


class Formula(str):
    """A formula kept as a value in a script."""

    def __repr__(self):
        return f"formula({for_script(self)})"


@dataclass
class Vec:
    """A whole column of values part way through a calculation."""

    type: str | None  # None when every value is missing and no type is known
    data: np.ndarray
    const: object = None  # the value, when it was written literally in the formula

    def missing(self):
        return v.is_missing(self.data)


def quote_name(name):
    """Write a column name the way a formula needs it: plain, or in [brackets]."""
    if re.fullmatch(_NAME, name) and name.lower() not in KEYWORDS:
        return name
    return "[" + name.replace("]", "]]") + "]"


def quote_text(text):
    """Write text the way a formula needs it."""
    return '"' + text.replace('"', '""') + '"'


def is_condition(rows):
    """Is this way of naming rows a condition, not a word or a list of row numbers?"""
    return rows.strip().lower() not in ROW_WORDS and not ROW_LIST.fullmatch(rows)


def for_script(source):
    """Write a formula as it must appear in a script, where [$name] has a special meaning."""
    return "".join("[$" + text[1:] if kind == "column" and _INSERTED.fullmatch(text) else text
                   for kind, text in _pieces(source))


def _pieces(source):
    at = 0
    for kind, text, start in _tokens(source):
        yield "space", source[at:start]
        yield kind, text
        at = start + len(text)


def insert(source, lookup):
    """Replace $name by the value of a script variable, and [$name] by the column it names."""
    out = []
    for kind, text in _pieces(source):
        if kind == "variable":
            value = lookup(text[1:])
            alone = text == source.strip()
            text = str(value) if alone and isinstance(value, Formula) else _written(value, text)
        elif kind == "column" and _INSERTED.fullmatch(text):
            if text.startswith("[$$"):
                text = "[" + text[2:]
            else:
                value = lookup(text[2:-1])
                if not isinstance(value, str):
                    raise StatError(f'{text} needs "{text[2:-1]}" to be a column name in quotes.')
                text = quote_name(value)
        out.append(text)
    return "".join(out)


def _written(value, name):
    if isinstance(value, (list, tuple)):
        return "{" + ", ".join(_written(x, name) for x in value) + "}"
    if isinstance(value, Formula):
        return f"({value})"
    if value is None:
        return "missing"
    if isinstance(value, (str, dt.date)):
        return quote_text(v.show(value))
    if isinstance(value, (int, float)):
        text = v.show(float(value))
        return f"({text})" if value < 0 else text
    raise StatError(f"{name} can't be used in a formula. Only numbers, text, dates, lists and other formulas can.")


# ---------------------------------------------------------------- reading

def _tokens(source):
    out, at = [], 0
    while at < len(source):
        m = _TOKEN.match(source, at)
        if not m:
            c = source[at]
            hint = {'"': " A quote is not closed.", "'": " A quote is not closed.",
                    "[": " A [ is not closed.", "&": ' Write "and".', "|": ' Write "or".'}.get(c, "")
            raise StatError(f'Can\'t read the formula at "{source[at:at + 12]}" (character {at + 1}).{hint}')
        if m.lastgroup != "space":
            out.append((m.lastgroup, m.group(), at))
        at = m.end()
    out.append(("end", "", at))
    return out


class _Parser:
    def __init__(self, source):
        self.tokens = _tokens(source)
        self.at = 0

    def peek(self):
        kind, text, _ = self.tokens[self.at]
        return text.lower() if kind == "name" and text.lower() in KEYWORDS else (text if kind == "op" else None)

    def next(self):
        self.at += 1
        return self.tokens[self.at - 1]

    def accept(self, *options):
        found = self.peek()
        if found in options:
            self.at += 1
            return found
        return None

    def expect(self, option):
        if not self.accept(option):
            self.fail(f'Expected "{option}"')

    def fail(self, what):
        kind, text, at = self.tokens[self.at]
        where = "at the end" if kind == "end" else f'at "{text}" (character {at + 1})'
        raise StatError(f"{what} {where} of the formula.")

    def parse(self):
        tree = self.either()
        if self.tokens[self.at][0] != "end":
            self.fail("Did not expect more")
        return tree

    def either(self):
        left = self.both()
        while self.accept("or"):
            left = ("or", left, self.both())
        return left

    def both(self):
        left = self.negated()
        while self.accept("and"):
            left = ("and", left, self.negated())
        return left

    def negated(self):
        return ("not", self.negated()) if self.accept("not") else self.compared()

    def compared(self):
        left = self.added()
        op = self.accept("=", "==", "!=", "<>", "<", "<=", ">", ">=")
        if op:
            right = self.added()
            if self.peek() in ("=", "==", "!=", "<>", "<", "<=", ">", ">="):
                self.fail('Compare two things at a time, joined with "and". Problem')
            return ("compare", {"==": "=", "<>": "!="}.get(op, op), left, right)
        if self.accept("in"):
            return ("in", left, self.options())
        if self.accept("not"):
            self.expect("in")
            return ("not", ("in", left, self.options()))
        return left

    def added(self):
        left = self.multiplied()
        while op := self.accept("+", "-"):
            left = ("math", op, left, self.multiplied())
        return left

    def multiplied(self):
        left = self.signed()
        while op := self.accept("*", "/"):
            left = ("math", op, left, self.signed())
        return left

    def signed(self):
        if self.accept("-"):
            return ("negative", self.signed())
        if self.accept("+"):
            return self.signed()
        return self.powered()

    def powered(self):
        left = self.single()
        return ("math", "^", left, self.signed()) if self.accept("^", "**") else left

    def options(self):
        """The list after "in". Formulas saved by earlier versions have it in ( )."""
        return self.arguments() if self.peek() == "(" else self.arguments("{", "}")

    def arguments(self, start="(", stop=")"):
        self.expect(start)
        out = []
        if self.accept(stop):
            return out
        while True:
            out.append(self.either())
            if self.accept(stop):
                return out
            if not self.accept(","):
                self.fail(f'Expected "," or "{stop}"')

    def single(self):
        if self.accept("("):
            inside = self.either()
            self.expect(")")
            return inside
        if self.accept("missing"):
            return ("missing",)
        if found := self.accept("true", "false"):
            return ("number", float(found == "true"))
        kind, text, _ = self.tokens[self.at]
        if kind == "number":
            self.at += 1
            return ("number", float(text))
        if kind == "text":
            self.at += 1
            return ("text", text[1:-1].replace(text[0] * 2, text[0]))
        if kind == "column":
            self.at += 1
            return ("column", text[1:-1].replace("]]", "]"))
        if kind == "name" and self.peek() is None:
            self.at += 1
            if self.peek() != "(":
                return ("column", text)
            name = text.lower()
            if name not in FUNCTIONS:
                raise StatError(f'There is no function called "{text}".{suggest(text, FUNCTIONS)}')
            args = self.arguments()
            low, high = FUNCTIONS[name].arity
            if not low <= len(args) <= high:
                raise StatError(f"{name} is written {FUNCTIONS[name].signature}, but was given {len(args)} "
                                f"value{'' if len(args) == 1 else 's'}.")
            return ("call", name, args)
        if self.peek() == "{":
            raise StatError('A formula is written without { } around it, such as: age > 30. '
                            'Only a list goes in { }, such as: species in {"Adelie", "Gentoo"}')
        self.fail("Expected a value")


@lru_cache(maxsize=512)
def parse(source):
    """Read a formula into a tree, or raise StatError saying where it goes wrong."""
    if not isinstance(source, str) or not source.strip():
        raise StatError("The formula is empty.")
    try:
        return _Parser(source).parse()
    except RecursionError:
        raise StatError("The formula has too many levels of brackets.") from None


def columns_used(source):
    """The names of the columns a formula refers to."""
    found, waiting = set(), [parse(source)]
    while waiting:
        node = waiting.pop()
        if isinstance(node, tuple) and node[0] == "column":
            found.add(node[1])
        elif isinstance(node, (tuple, list)):
            waiting.extend(x for x in node if isinstance(x, (tuple, list)))
    return found


def rename_in(source, old, new):
    """Rewrite a formula after a column has been renamed."""
    tokens = _tokens(source)
    out, last = [], 0
    for i, (kind, text, at) in enumerate(tokens):
        if kind == "column":
            hit = text[1:-1].replace("]]", "]") == old
        else:
            hit = (kind == "name" and text == old and text.lower() not in KEYWORDS
                   and tokens[i + 1][1] != "(")
        if hit:
            out += [source[last:at], quote_name(new)]
            last = at + len(text)
    return "".join(out) + source[last:]


# ---------------------------------------------------------------- calculating

def evaluate(source, column, n):
    """Work out a formula. column(name) must return a Column; n is the row count."""
    tree = parse(source)
    try:
        with np.errstate(all="ignore"):
            out = _run(tree, column, n)
    except RecursionError:
        raise StatError("The formula has too many parts.") from None
    if out.type is None:
        return Vec("number", v.empty("number", n))
    if out.type == "number":
        bad = ~np.isfinite(out.data)
        if bad.any():
            out = Vec("number", np.where(bad, np.nan, out.data))
    return out


class Unclear:
    """The values that number could read two ways in one calculation, and so made missing."""

    def __init__(self):
        self.where, self.example = None, None

    def add(self, where, example):
        self.where = where if self.where is None else self.where | where
        self.example = self.example or example

    @property
    def count(self):
        return 0 if self.where is None else int(self.where.sum())

    def note(self, place=""):
        """What to tell the person. place says where it happened, such as 'In the formula for "x", '."""
        found = v.readings(self.example)
        one = self.count == 1
        return (f"{place}{self.count:,} value{'' if one else 's'} could be read two ways, so number makes {'it' if one else 'them'} "
                f'missing. For example, {self.example} could be {found["."]} or {found[","]}. Write number(x, ".") or number(x, ",") '
                "to say which mark is the decimal mark.")


_watching = ContextVar("watching", default=None)


@contextmanager
def watch_unclear():
    """Collect the values that number can't settle in the calculations done inside the with statement."""
    found = Unclear()
    before = _watching.set(found)
    try:
        yield found
    finally:
        _watching.reset(before)


def matches(source, column, n):
    """Which rows satisfy a condition. A missing answer counts as no."""
    out = evaluate(source, column, n)
    if out.type != "number":
        raise StatError(f'"{source}" is not a condition. Write something that is true or false, such as: age > 30')
    return (out.data != 0) & ~np.isnan(out.data)


def _run(node, column, n):
    kind = node[0]
    if kind == "column":
        c = column(node[1])
        return Vec(c.type, c.data)
    if kind == "number":
        return Vec("number", np.full(n, node[1]), node[1])
    if kind == "text":
        return Vec("text", np.full(n, node[1], dtype=object), node[1])
    if kind == "missing":
        return Vec(None, v.empty("number", n))
    if kind == "negative":
        x = _need(_run(node[1], column, n), "number", '"-"')
        return Vec("number", -x.data, None if x.const is None else -x.const)
    if kind == "math":
        return _math(node[1], _run(node[2], column, n), _run(node[3], column, n))
    if kind == "compare":
        if ("missing",) in node[2:]:
            raise StatError("Nothing equals missing. Use is_missing(column) to find missing values.")
        return _compare(node[1], _run(node[2], column, n), _run(node[3], column, n))
    if kind == "in":
        if not node[2]:
            raise StatError('List at least one value after "in".')
        x = _run(node[1], column, n)
        out = np.zeros(n)
        for option in node[2]:
            out = np.fmax(out, _compare("=", x, _run(option, column, n)).data)
        return Vec("number", np.where(x.missing(), np.nan, out))
    if kind == "not":
        x = _truth(_run(node[1], column, n), "not").data
        return Vec("number", np.where(np.isnan(x), np.nan, x == 0))
    if kind in ("and", "or"):
        a = _truth(_run(node[1], column, n), kind).data
        b = _truth(_run(node[2], column, n), kind).data
        unknown = np.isnan(a) | np.isnan(b)
        if kind == "and":
            settled, value = (a == 0) | (b == 0), 0.0
        else:
            settled = ((a != 0) & ~np.isnan(a)) | ((b != 0) & ~np.isnan(b))
            value = 1.0
        return Vec("number", np.where(settled, value, np.where(unknown, np.nan, 1.0 - value)))
    f = FUNCTIONS[node[1]]
    return f.run(n, *[_run(a, column, n) for a in node[2]])


def _need(x, type, who):
    if x.type == type:
        return x
    if x.type is None:
        return Vec(type, v.empty(type, len(x.data)))
    if type == "date" and x.type == "text" and x.const is not None:
        return Vec("date", np.full(len(x.data), v.to_stored(x.const, "date")), x.const)
    raise StatError(f"{who} needs a {type}, but was given a {x.type}.")


def _truth(x, who):
    if x.type not in ("number", None):
        raise StatError(f'"{who}" joins conditions, such as: age > 30 {"" if who == "not" else who + " "}...')
    return x


def _math(op, a, b):
    seconds = "timedelta64[s]"
    if op == "-" and a.type == "date" and b.type in ("date", "text"):
        gap = a.data - _need(b, "date", '"-"').data
        return Vec("number", np.where(np.isnat(gap), np.nan, gap.astype(float) / 86400))
    if op in "+-" and "date" in (a.type, b.type) and not (op == "-" and b.type == "date"):
        day, step = (a, b) if a.type == "date" else (b, a)
        days = _need(step, "number", f'Adding to a date with "{op}"').data
        shift = np.round(np.nan_to_num(days) * 86400).astype(np.int64).astype(seconds)
        out = day.data + (shift if op == "+" else -shift)
        out[np.isnan(days)] = np.datetime64("NaT", "s")
        return Vec("date", out)
    if "text" in (a.type, b.type) and op == "+":
        raise StatError('"+" adds numbers. To join text, use join_text(first, second).')
    x, y = _need(a, "number", f'"{op}"').data, _need(b, "number", f'"{op}"').data
    if op == "/":
        out = np.where(y == 0, np.nan, x / y)
    else:
        out = {"+": np.add, "-": np.subtract, "*": np.multiply, "^": np.power}[op](x, y)
        if op == "^":
            out = np.where(np.isnan(x) | np.isnan(y), np.nan, out)
    return Vec("number", out)


def _align(a, b, who):
    if a.type is None and b.type is not None:
        a = _need(a, b.type, who)
    elif b.type is None and a.type is not None:
        b = _need(b, a.type, who)
    elif "date" in (a.type, b.type) and "text" in (a.type, b.type):
        a, b = _need(a, "date", who), _need(b, "date", who)
    if a.type != b.type:
        raise StatError(f"{who} a {a.type} with a {b.type}. Text goes in quotes; numbers do not.")
    return a, b


def _compare(op, a, b):
    a, b = _align(a, b, "Can't compare")
    unknown = a.missing() | b.missing()
    x, y = a.data, b.data
    if a.type == "text":
        x, y = np.where(unknown, "", x), np.where(unknown, "", y)
    test = {"=": np.equal, "!=": np.not_equal, "<": np.less, "<=": np.less_equal,
            ">": np.greater, ">=": np.greater_equal}[op]
    return Vec("number", np.where(unknown, np.nan, test(x, y).astype(float)))


# ---------------------------------------------------------------- functions

@dataclass
class Function:
    name: str
    signature: str
    group: str
    description: str
    arity: tuple
    run: object


FUNCTIONS = {}


def _function(signature, group, description, low, high=None):
    name = signature.split("(")[0]

    def register(run):
        FUNCTIONS[name] = Function(name, signature, group, description, (low, low if high is None else high), run)
        return run
    return register


def _numeric(name, description, f):
    def run(n, x):
        return Vec("number", f(_need(x, "number", name).data))
    _function(f"{name}(x)", "Number", description, 1)(run)


_numeric("abs", "Size without the sign", np.abs)
_numeric("sqrt", "Square root", np.sqrt)
_numeric("exp", "e to the power x", np.exp)
_numeric("log", "Natural logarithm (base e)", np.log)
_numeric("log10", "Logarithm, base 10", np.log10)
_numeric("log2", "Logarithm, base 2", np.log2)
_numeric("floor", "Round down to a whole number", np.floor)
_numeric("ceiling", "Round up to a whole number", np.ceil)
_numeric("sin", "Sine of an angle in radians", np.sin)
_numeric("cos", "Cosine of an angle in radians", np.cos)
_numeric("tan", "Tangent of an angle in radians", np.tan)


def _constant(x, who, whole=True, positive=False):
    if not isinstance(x.const, float) or (whole and x.const != int(x.const)) or (positive and x.const <= 0):
        kind = "a whole number" if whole else "a number"
        raise StatError(f"{who} must be {kind}{' above 0' if positive else ''} written in the formula, such as 2.")
    return int(x.const) if whole else x.const


@_function("round(x, digits)", "Number", "Round to this many decimal places. Halves round away from zero", 1, 2)
def _round(n, x, digits=None):
    x = _need(x, "number", "round").data
    scale = 10.0 ** (0 if digits is None else _constant(digits, "The digits in round"))
    return Vec("number", np.sign(x) * np.floor(np.abs(x) * scale + 0.5) / scale)


@_function("bin(x, width)", "Number", "Lower edge of the bin of this width that x falls in", 2)
def _bin(n, x, width):
    width = _constant(width, "The width in bin", whole=False, positive=True)
    return Vec("number", np.floor(_need(x, "number", "bin").data / width) * width)


def _whole_column(name, description):
    def run(n, x, by=None):
        if x.type is None:
            x = _need(x, "number", name)
        if not stats.applies(name, x.type):
            raise StatError(f"{name} needs a number, but was given a {x.type}.")
        if by is None:
            codes, groups = np.zeros(n, dtype=np.int64), 1
        else:
            from .column import Column
            by = _need(by, "number", name) if by.type is None else by
            levels, codes = Column("by", by.type, by.data.copy()).codes()
            groups = len(levels)
        type = "date" if x.type == "date" and name != "count" else "number"
        results = stats.grouped(name, x.data, x.missing(), codes, groups, x.type)
        table = v.empty(type, groups + 1)
        for i, r in enumerate(results):
            if r is not None:
                table[i] = r
        return Vec(type, table[codes])
    _function(f"{name}(x, group)", "Whole column", description, 1, 2)(run)


for _name, (_what, _) in stats.STATISTICS.items():
    _whole_column(_name, f"{_what} in the whole column, or within each group if a group is given")


def _across(name, what, f):
    def run(n, *xs):
        rows = np.array([_need(x, "number", name).data for x in xs])
        present = ~np.isnan(rows)
        out = np.full(n, np.nan)
        some = present.any(axis=0)
        out[some] = f(rows[:, some])
        return Vec("number", out)
    _function(f"{name}(x, y, ...)", "Across columns", what, 1, 1000)(run)


_across("row_mean", "Average of several columns in the same row, ignoring missing", lambda r: np.nanmean(r, axis=0))
_across("row_sum", "Total of several columns in the same row, ignoring missing", lambda r: np.nansum(r, axis=0))
_across("row_min", "Smallest of several columns in the same row", lambda r: np.nanmin(r, axis=0))
_across("row_max", "Largest of several columns in the same row", lambda r: np.nanmax(r, axis=0))


@_function("if(condition, then, otherwise)", "Choose",
           "Pick a value by a condition. Add more condition, value pairs before the last value", 2, 1000)
def _if(n, *parts):
    pairs = [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]
    otherwise = parts[-1] if len(parts) % 2 else Vec(None, v.empty("number", n))
    options = [value for _, value in pairs] + [otherwise]
    known = {o.type for o in options if o.type is not None}
    if len(known) > 1:
        raise StatError(f"The values in if must be the same type, but these are {' and '.join(sorted(known))}.")
    type = known.pop() if known else "number"
    out = _need(otherwise, type, "if").data.copy()
    open = np.ones(n, dtype=bool)
    for condition, value in pairs:
        test = _truth(condition, "and").data
        hit = open & (test != 0) & ~np.isnan(test)
        out[hit] = _need(value, type, "if").data[hit]
        unknown = open & np.isnan(test)
        out[unknown] = v.empty(type, 1)[0]
        open &= (test == 0)
    return Vec(type, out)


@_function("is_missing(x)", "Choose", "1 if the value is missing, otherwise 0", 1)
def _is_missing(n, x):
    return Vec("number", x.missing().astype(float))


@_function("if_missing(x, instead)", "Choose", "The value, or another value where it is missing", 2)
def _if_missing(n, x, instead):
    x, instead = _align(x, instead, "if_missing can't mix")
    return Vec(x.type, np.where(x.missing(), instead.data, x.data))


@_function("row()", "Order", "The row number, starting at 1", 0)
def _row(n):
    return Vec("number", np.arange(1.0, n + 1))


@_function("lag(x, rows)", "Order", "The value this many rows above (1 if not given; negative looks below)", 1, 2)
def _lag(n, x, rows=None):
    k = 1 if rows is None else _constant(rows, "The rows in lag")
    out = v.empty(x.type or "number", n)
    if abs(k) < n:
        if k >= 0:
            out[k:] = x.data[:n - k]
        else:
            out[:k] = x.data[-k:]
    return Vec(x.type, out)


@_function("rank(x)", "Order", "Position from smallest (1) to largest. Ties share their average position", 1)
def _rank(n, x):
    data = _need(x, "number", "rank").data
    keep = ~np.isnan(data)
    out = np.full(n, np.nan)
    if keep.any():
        _, inverse, counts = np.unique(data[keep], return_inverse=True, return_counts=True)
        last = np.cumsum(counts)
        out[keep] = (last - (counts - 1) / 2)[inverse]
    return Vec("number", out)


def _text_function(signature, description, f, type="text", count=1):
    name = signature.split("(")[0]

    def run(n, *xs):
        columns = [_need(x, "text", name).data for x in xs]
        out = v.empty(type, n)
        for i, parts in enumerate(zip(*columns)):
            if None not in parts:
                out[i] = f(*parts)
        if type == "text":
            out[np.equal(out, "").astype(bool)] = None
        return Vec(type, out)
    _function(signature, "Text", description, count)(run)


_text_function("upper(text)", "Capital letters", str.upper)
_text_function("lower(text)", "Small letters", str.lower)
_text_function("trim(text)", "Remove spaces at both ends", str.strip)
_text_function("length(text)", "Number of characters", len, "number")
_text_function("contains(text, part)", "1 if the part appears in the text", lambda a, b: b in a, "number", 2)
_text_function("starts_with(text, part)", "1 if the text starts with the part", str.startswith, "number", 2)
_text_function("ends_with(text, part)", "1 if the text ends with the part", str.endswith, "number", 2)
_text_function("replace(text, old, new)", "Replace every old with new", str.replace, "text", 3)


@_function("substring(text, start, length)", "Text", "Part of the text. The first character is 1", 3)
def _substring(n, x, start, length):
    start, length = _constant(start, "The start in substring", positive=True), _constant(length, "The length in substring", positive=True)
    out = v.empty("text", n)
    for i, t in enumerate(_need(x, "text", "substring").data):
        out[i] = (t[start - 1:start - 1 + length] or None) if t is not None else None
    return Vec("text", out)


@_function("join_text(first, second, ...)", "Text", "Join values into one text. Missing if any part is missing", 1, 1000)
def _join_text(n, *xs):
    parts = [[None if m else v.show(d) for d, m in zip(x.data, x.missing())] for x in xs]
    out = v.empty("text", n)
    for i, row in enumerate(zip(*parts)):
        out[i] = None if None in row else "".join(row)
    return Vec("text", out)


def _conversion(type):
    def run(n, x):
        if x.type is None:
            return Vec(type, v.empty(type, n))
        out = v.empty(type, n)
        for i, value in enumerate(x.data):
            try:
                out[i] = v.to_stored(v.show(value), type)
            except StatError:
                pass
        return Vec(type, out)
    return run


@_function("number(x, mark)", "Convert", 'Read text as a number. The mark is "." or ",", whichever is the decimal mark in the text. '
           "Without it, each value is read by itself. Missing where it can't be read, or could be read two ways, such as 1,234", 1, 2)
def _number(n, x, mark=None):
    if mark is not None and mark.const not in (".", ","):
        raise StatError('The decimal mark in number must be "." or ",", such as number(x, ",").')
    if x.type == "number":
        return Vec("number", x.data)
    out, unclear, example = v.empty("number", n), np.zeros(n, bool), None
    for i, text in enumerate(x.data if x.type == "text" else ()):
        if text is None:
            continue
        if mark is not None:
            value = v.parse_number(text, mark.const)
        else:
            value, unclear[i] = v.number_alone(text)
            if unclear[i]:
                example = example or text.strip()
        if value is not None:
            out[i] = value
    if example and _watching.get():
        _watching.get().add(unclear, example)
    return Vec("number", out)


_function("text(x)", "Convert", "Write a value as text", 1)(_conversion("text"))
_function("date(x)", "Convert", "Read text such as 2026-01-31 as a date", 1)(_conversion("date"))


def _date_part(name, description, f):
    def run(n, x):
        data = _need(x, "date", name).data
        bad = np.isnat(data)
        return Vec("number", np.where(bad, np.nan, f(np.where(bad, np.datetime64(0, "s"), data)).astype(float)))
    _function(f"{name}(date)", "Date", description, 1)(run)


_date_part("year", "The year", lambda d: d.astype("datetime64[Y]").astype(np.int64) + 1970)
_date_part("month", "The month, 1 to 12", lambda d: d.astype("datetime64[M]").astype(np.int64) % 12 + 1)
_date_part("day", "The day of the month", lambda d: (d.astype("datetime64[D]") - d.astype("datetime64[M]")).astype(np.int64) + 1)
_date_part("weekday", "The day of the week, Monday 1 to Sunday 7", lambda d: (d.astype("datetime64[D]").astype(np.int64) + 3) % 7 + 1)
