"""The Fly language: reading and running scripts.

    penguins = open("penguins.csv")
    limit = 4000
    penguins.select_rows(body_mass_g > $limit)
    heavy = penguins.subset(name: "Heavy penguins")
    print(heavy.row_count)

Calculations are done by the same code as formulas, so an expression means the
same thing in a script as it does in a column.
"""

import datetime as dt
import glob
import math
import os
import re
from pathlib import Path

import numpy as np

from . import formula as fx
from . import values as v
from .column import Column
from .commands import COMMANDS, Command, bind
from .errors import StatError, suggest
from .formula import Formula
from .graph import GRAPH_COMMANDS, Graph
from .report import REPORT_COMMANDS, Report
from .table import Table, _guess_type
from .workspace import Workspace

KEYWORDS = ("if", "else", "end", "for", "in", "to", "while", "function", "return", "try", "catch",
            "and", "or", "not", "missing", "true", "false")
_TOKEN = re.compile(r"""
    (?P<space>[ \t\r\f]+|\#[^\n]*)
  | (?P<line>\n)
  | (?P<number>(\d+\.\d+|\.\d+|\d+)([eE][+-]?\d+)?)
  | (?P<text>"(?:[^"]|"")*"|'(?:[^']|'')*')
  | (?P<inserted>\$[^\W\d]\w*)
  | (?P<name>[^\W\d]\w*)
  | (?P<op>\*\*|<=|>=|==|!=|<>|[-+*/^<>=(),.:\[\]{}])
""", re.VERBOSE)
_NAMED = re.compile(r"(?:\s|\#[^\n]*\n)*([^\W\d]\w*)\s*:")
_FORMULA_PART = re.compile(r"""
    (?P<comment>\#[^\n]*)
  | (?P<whole>"(?:[^"]|"")*"|'(?:[^']|'')*'|\[(?:[^\]]|\]\])+\]|[^"'\[\](){},\#]+)
  | (?P<start>[({])
  | (?P<stop>[)}])
  | (?P<comma>,)
  | (?P<other>[\[\]])
""", re.VERBOSE)
_TEXT = re.compile(r'"(?:[^"]|"")*"' + r"|'(?:[^']|'')*'")
FORMULA_SETTINGS = ("rows", "formula")  # settings of commands in which names are columns
_CONTINUES = ("+", "-", "*", "/", "^", "**", "<=", ">=", "==", "!=", "<>", "<", ">", "=", ",", ":", ".",
              "and", "or", "not", "in", "to")
MAX_DEPTH = 150


class ScriptError(StatError):
    """A problem in a script, with the line it is on."""

    def __init__(self, message, line, source=None):
        super().__init__(f"{source or 'Line'}{', line' if source else ''} {line}: {message}")
        self.message, self.line = message, line


class Incomplete(ScriptError):
    """The script stops in the middle of something, so more lines could finish it."""


class Stopped(Exception):
    """The person asked for the script to stop."""


# ---------------------------------------------------------------- reading

def _settings_of(out):
    """The names of the settings that follow a bracket, if any of them can be a formula."""
    kind, name, _ = out[-1] if out else ("", "", 0)
    before = out[-2][1] if len(out) > 1 else ""
    if kind == "name" and before == "." and name in COMMANDS:
        return [p["name"] for p in COMMANDS[name].parameters]
    return ["formula"] if kind == "name" and name == "formula" and before not in (".", "function") else []


def _formula_text(source, at, line):
    """Read a formula up to the comma or bracket that ends it. Returns the text, without comments, and where it ends."""
    out, depth = [], 0
    while at < len(source):
        m = _FORMULA_PART.match(source, at)
        if not m:
            raise Incomplete("A quote is not closed.", line + source.count("\n", 0, at))
        kind = m.lastgroup
        if not depth and kind in ("stop", "comma"):
            return "".join(out), at
        depth += (kind == "start") - (kind == "stop")
        if kind != "comment":
            out.append(m.group())
        at = m.end()
    problem = Incomplete("A bracket is not closed.", line)
    problem.in_formula = True
    raise problem


def _tokens(source, inserted=False):
    """Split a script into pieces. inserted says whether $name is allowed outside a formula."""
    out, at, line, depth = [], 0, 1, 0
    calls = []  # for each open bracket, [names of its settings, how many have been read]
    formula = None  # the setting whose formula starts here
    while at < len(source):
        m = _TOKEN.match(source, at)
        if not m:
            c = source[at]
            if c in "\"'":
                raise Incomplete("A quote is not closed.", line)
            hint = {";": " Put each step on its own line."}.get(c, "")
            raise ScriptError(f'Can\'t read "{c}".{hint}', line)
        kind, text = m.lastgroup, m.group()
        if kind == "inserted" and not inserted:
            raise ScriptError(f'Can\'t read "{text}". $ is only used inside a formula or condition.', line)
        if kind == "op":
            depth = max(0, depth + (text in "([{") - (text in ")]}"))
        elif kind == "name" and text.lower() in KEYWORDS and text != text.lower():
            raise ScriptError(f'Write "{text.lower()}" in small letters.', line)
        if kind == "line":
            if out and not depth and out[-1][0] != "line" and not (
                    out[-1][0] in ("op", "name") and out[-1][1] in _CONTINUES):
                out.append(("line", "", line))
        elif kind != "space":
            out.append((kind, text, line))
        line += text.count("\n")
        at = m.end()
        if kind != "op":
            continue
        if text in "([{":
            calls.append([_settings_of(out[:-1]) if text == "(" else [], 0])
        elif text in ")]}" and calls:
            calls.pop()
        elif text == "," and calls:
            calls[-1][1] += 1
        if text in ("(", ",") and calls and calls[-1][0]:
            names, place = calls[-1]
            named = _NAMED.match(source, at)
            formula = named[1] if named else names[place] if place < len(names) else None
            if named:
                continue
        elif text != ":":
            formula = None
        if formula in FORMULA_SETTINGS:
            written, end = _formula_text(source, at, line)
            if written.strip():
                started = line + written[:len(written) - len(written.lstrip())].count("\n")
                out.append((formula, written.strip(), started))
            line += source.count("\n", at, end)
            at = end
        formula = None
    out.append(("line", "", line))
    out.append(("end", "", line))
    return out


def inside_formula(line):
    """Does this unfinished line stop inside a formula?"""
    try:
        _tokens(line)
    except ScriptError as e:
        return getattr(e, "in_formula", False)
    return False


class _Parser(fx._Parser):
    """Adds statements, lists and commands to the formula grammar."""

    def __init__(self, source, inserted=False):
        self.tokens, self.at = _tokens(source, inserted), 0

    def peek(self):
        kind, text, _ = self.tokens[self.at]
        return text if kind == "op" or kind == "name" and text in KEYWORDS else None

    @property
    def line(self):
        return self.tokens[self.at][2]

    def fail(self, what):
        kind, text, line = self.tokens[self.at]
        finished = kind == "end" or kind == "line" and self.tokens[self.at + 1][0] == "end"
        if finished:
            raise Incomplete(f"{what}, but the script ends here.", line)
        raise ScriptError(f"{what}, not {'the end of the line' if kind == 'line' else repr(text)}.", line)

    def end_line(self):
        if self.tokens[self.at][0] != "line":
            self.fail("Expected the end of the line")
        self.at += 1

    def name(self, what):
        kind, text, _ = self.tokens[self.at]
        if kind != "name":
            self.fail(f"Expected {what}")
        if text in KEYWORDS:
            self.fail(f"Expected {what}")
        self.at += 1
        return text

    def script(self):
        out = []
        while self.tokens[self.at][0] != "end":
            if self.tokens[self.at][0] == "line":
                self.at += 1
            else:
                out.append(self.statement())
        return out

    def block(self, *closers):
        out = []
        while self.peek() not in closers:
            if self.tokens[self.at][0] == "end":
                self.fail(f'Expected "{closers[-1]}"')
            out.append(self.statement())
        return out

    def statement(self):
        line, word = self.line, self.peek()
        reader = getattr(self, f"read_{word}", None) if word and word.isalpha() else None
        if reader:
            self.at += 1
            return (word, line, *reader())
        if word in KEYWORDS and word not in ("not", "missing", "true", "false"):
            self.fail("Expected a new step")
        kind, name, _ = self.tokens[self.at]
        if kind == "name" and word is None and self.tokens[self.at + 1][:2] == ("op", "="):
            self.at += 2
            value = self.whole()
            self.end_line()
            return ("assign", line, name, value)
        value = self.whole(target=True)
        if self.accept("="):
            if value[0] != "index" or value[1][0] != "variable":
                raise ScriptError("The left of = must be a name, such as: limit = 10", line)
            new = self.whole()
            self.end_line()
            return ("assign_item", line, value[1][1], value[2], new)
        self.end_line()
        return ("expression", line, value)

    def whole(self, target=False):
        """An expression. At the start of a line, = gives a value to an item instead of comparing."""
        self.no_equals = target
        try:
            return self.either()
        finally:
            self.no_equals = False

    def read_if(self):
        condition = self.whole()
        self.end_line()
        yes, no = self.block("else", "end"), []
        if self.accept("else"):
            if self.peek() == "if":
                line = self.line
                self.at += 1
                return condition, yes, [("if", line, *self.read_if())]
            self.end_line()
            no = self.block("end")
        self.expect("end")
        self.end_line()
        return condition, yes, no

    def read_for(self):
        name = self.name("a name for each item")
        self.expect("in")
        items = self.whole()
        self.end_line()
        return name, items, self.closed()

    def read_while(self):
        condition = self.whole()
        self.end_line()
        return condition, self.closed()

    def closed(self):
        body = self.block("end")
        self.expect("end")
        self.end_line()
        return body

    def read_function(self):
        name = self.name("a name for the function")
        self.expect("(")
        settings = []
        while not self.accept(")"):
            if settings:
                self.expect(",")
            key = self.name("a name for the setting")
            if key in [k for k, _ in settings]:
                self.fail(f'"{key}" is already a setting; expected another name')
            settings.append((key, self.either() if self.accept(":") else None))
        self.end_line()
        return name, settings, self.closed()

    def read_return(self):
        value = None if self.tokens[self.at][0] == "line" else self.whole()
        self.end_line()
        return (value,)

    def read_try(self):
        self.end_line()
        body = self.block("catch")
        self.expect("catch")
        name = None if self.tokens[self.at][0] == "line" else self.name("a name for the message")
        self.end_line()
        return body, name, self.closed()

    def compared(self):
        if getattr(self, "no_equals", False):
            self.no_equals = False
            left = self.added()
            if self.peek() == "=":
                return left
            self.at, self.no_equals = self.at, False
            return self.compare_from(left)
        return self.compare_from(self.added())

    def compare_from(self, left):
        signs = ("=", "==", "!=", "<>", "<", "<=", ">", ">=")
        if op := self.accept(*signs):
            right = self.added()
            if self.peek() in signs:
                self.fail('Compare two things at a time, joined with "and"')
            return ("compare", {"==": "=", "<>": "!="}.get(op, op), left, right)
        turn = self.peek() == "not" and self.tokens[self.at + 1][:2] == ("name", "in")
        if turn:
            self.at += 1
        if self.accept("in"):
            options = self.arguments() if self.peek() == "(" else [self.added()]  # ( ) as in older formulas
            return ("not", ("in", left, options)) if turn else ("in", left, options)
        return left

    def added(self):
        left = super().added()
        return ("to", left, super().added()) if self.accept("to") else left

    def single(self):
        at_equals, self.no_equals = getattr(self, "no_equals", False), False
        try:
            return self.followed(self.first())
        finally:
            self.no_equals = at_equals

    def first(self):
        kind, text, line = self.tokens[self.at]
        if kind == "name" and (text not in KEYWORDS or text == "if") and self.tokens[self.at + 1][:2] == ("op", "("):
            self.at += 1
            return ("run", text, *self.settings(), line)
        if self.accept("("):
            inside = self.either()
            self.expect(")")
            return inside
        if self.accept("{"):
            return self.braced()
        if self.peek() == "[":
            raise ScriptError('Lists go in { }, such as {"a", "b"}. Square brackets pick an item, as in x[1].', line)
        if self.accept("missing"):
            return ("missing",)
        if word := self.accept("true", "false"):
            return ("literal", word == "true")
        if kind == "number":
            self.at += 1
            return ("literal", float(text))
        if kind == "text":
            self.at += 1
            return ("literal", text[1:-1].replace(text[0] * 2, text[0]))
        if kind in FORMULA_SETTINGS:
            self.at += 1
            return (kind, text)
        if kind == "inserted":
            self.at += 1
            return ("variable", text[1:])
        if kind == "name" and text not in KEYWORDS:
            self.at += 1
            return ("variable", text)
        self.fail("Expected a value")

    def followed(self, value):
        while True:
            if self.accept("."):
                line = self.line
                name = self.name("a command")
                value = ("command", value, name, *self.settings(), line) if self.peek() == "(" else ("fact", value, name)
            elif self.accept("["):
                value = ("index", value, self.either())
                self.expect("]")
            else:
                return value

    def settings(self):
        self.expect("(")
        plain, named = [], {}
        while not self.accept(")"):
            if plain or named:
                self.expect(",")
            if self.tokens[self.at][0] == "name" and self.tokens[self.at + 1][:2] == ("op", ":"):
                name = self.tokens[self.at][1]
                self.at += 2
                if name in named:
                    self.fail(f'"{name}" is given twice; expected another setting')
                named[name] = self.either()
            elif named:
                self.fail("Expected a named setting, such as name: value, after the first named one")
            else:
                plain.append(self.either())
        return plain, named

    def braced(self):
        if self.accept(":"):
            self.expect("}")
            return ("map", [])
        items, pairs = [], []
        while not self.accept("}"):
            if items or pairs:
                self.expect(",")
            item = self.either()
            if not items and self.accept(":"):
                pairs.append((item, self.either()))
            elif pairs:
                self.fail('Expected ":" and a value')
            else:
                items.append(item)
        return ("map", pairs) if pairs else ("list", items)


def parse(source):
    try:
        return _Parser(source).script()
    except RecursionError:
        raise ScriptError("The script has too many levels of brackets.", 1) from None


def row_value(text):
    """Read what says which rows as a value: a number, words in quotes, a list, a range or something from
    the script. None means that it is a condition on the columns."""
    if text.startswith("("):
        return None
    try:
        reader = _Parser(text, inserted=True)
        node = reader.added()
        if reader.tokens[reader.at][0] != "line" or any(
                kind == "name" and word not in KEYWORDS and reader.tokens[i - 1][1] != "."
                for i, (kind, word, _) in enumerate(reader.tokens)):
            return None
    except (StatError, RecursionError):
        return None

    def is_value(node):
        kind = node[0]
        if kind == "negative":
            return is_value(node[1])
        return kind in ("variable", "fact", "index", "command", "to") or kind == "literal" and not isinstance(node[1], bool)
    return node if is_value(node) or node[0] == "list" and all(map(is_value, node[1])) else None


def read_alone(text, setting):
    """Would a script read this formula as something else? Then it needs ( ) around it."""
    if setting == "formula":
        return _TEXT.fullmatch(text) is not None
    return row_value(text) is not None


# ---------------------------------------------------------------- values

def show(value):
    """Write a script value the way print does."""
    if isinstance(value, Table):
        return value.show()
    if isinstance(value, (Graph, Report)):
        return repr(value)
    if value is None:
        return "missing"
    if isinstance(value, Formula):
        return repr(value)
    if isinstance(value, dict):
        return "{" + (", ".join(f"{_inner(k)}: {_inner(x)}" for k, x in value.items()) or ":") + "}"
    if isinstance(value, (list, tuple)):
        return "{" + ", ".join(map(_inner, value)) + "}"
    return v.show(value)


def _inner(value):
    if isinstance(value, str) and not isinstance(value, Formula):
        return fx.quote_text(value)
    return value.variable if isinstance(value, Table) else show(value)


def kind_of(value):
    for type, name in ((Table, "a table"), (Graph, "a graph"), (Report, "a report"), (Formula, "a formula"),
                       (dict, "a map"), ((list, tuple), "a list"), (str, "text"), (dt.date, "a date"), ((int, float), "a number")):
        if isinstance(value, type):
            return name
    return "missing" if value is None else "something else"


def _vec(value, n):
    """A script value as a column of n values for the formula code."""
    if isinstance(value, (Table, Graph, Report, Formula, dict)):
        raise StatError(f"Can't calculate with {kind_of(value)}.")
    if isinstance(value, (list, tuple)):
        if not all(x is None or isinstance(x, (int, float, str, dt.date)) for x in value):
            raise StatError("Can only calculate with a list of numbers, text or dates.")
        if all(x is None for x in value):
            return fx.Vec(None, v.empty("number", n))
        type = _guess_type(value)
        if type == "text" and not all(x is None or isinstance(x, str) for x in value):
            raise StatError("This list mixes text with other values, so it can't be used in a calculation.")
        return fx.Vec(type, v.to_array(value, type))
    if value is None:
        return fx.Vec(None, v.empty("number", n))
    type = _guess_type([value])
    if isinstance(value, bool):
        value = float(value)
    return fx.Vec(type, np.full(n, v.to_stored(value, type) if value != "" else "", dtype=v.empty(type, 0).dtype), value)


def _calculate(work, *values):
    """Run formula code on script values: lists item by item, single values as themselves."""
    sizes = {len(x) for x in values if isinstance(x, (list, tuple))}
    if len(sizes) > 1:
        raise StatError(f"These lists have different sizes: {' and '.join(map(str, sorted(sizes)))}.")
    n = sizes.pop() if sizes else 1
    with np.errstate(all="ignore"):
        out = work(n, *[_vec(x, n) for x in values])
    data = out.data
    if out.type == "number":
        data = np.where(np.isfinite(data), data, np.nan)
    result = [v.to_python(x) for x in data]
    return result if any(isinstance(x, (list, tuple)) for x in values) else result[0]


# ---------------------------------------------------------------- built-in functions

BUILTINS = {}


def _builtin(group):
    def mark(function):
        name = function.__name__.strip("_")
        info = Command(function, group, "function")
        info.name = name
        BUILTINS[name] = (function, info)
        return function
    return mark


@_builtin("Tables")
def _open(run, path, name=None, header=True, missing=v.MISSING_WORDS, decimal_mark="auto"):
    """Open a file as a table.

    path: The file: .flytable, .csv, .tsv or .txt.
    name: What to call the table. Left out, it is named after the file.
    header: Whether the first line of a text file holds the column names.
    missing: The words that stand for a missing value in a text file.
    decimal_mark: How decimals are written in a text file: "." for 1.5, "," for 1,5, or "auto" to decide from the values.
    """
    settings = path, name, header, missing, decimal_mark
    opened = run.workspace.add(_with_origin(open_file(*settings), _open_code(*settings)))
    run.workspace.last_opened = os.path.abspath(os.path.expanduser(path))
    return opened


def open_file(path, name=None, header=True, missing=v.MISSING_WORDS, decimal_mark="auto"):
    from . import files
    return files.open_table(path, name, header, missing, decimal_mark)


def _open_code(path, name, header, missing, decimal_mark="auto"):
    from .commands import code
    extra = "".join(f", {k}: {code(x)}" for k, x, usual in
                    (("name", name, None), ("header", bool(header), True), ("missing", missing, v.MISSING_WORDS),
                     ("decimal_mark", decimal_mark, "auto")) if x != usual)
    return f"open({code(str(path))}{extra})"


def _with_origin(table, origin):
    table.origin = origin
    return table


@_builtin("Tables")
def _table(run, name, columns=None):
    """Make a new table.

    name: What to call the table.
    columns: The columns, such as {"age": {34, 51}, "sex": {"F", "M"}}. Left out, the table is empty.
    """
    return run.workspace.add(make_table(name, columns))


def make_table(name, columns=None):
    from .commands import code
    columns = {} if columns is None else columns
    if not isinstance(columns, dict):
        raise StatError('Give the columns with their names, such as {"age": {34, 51}, "sex": {"F", "M"}}.')
    made = []
    for key, values in columns.items():
        if not isinstance(values, (list, tuple, np.ndarray, range)):
            raise StatError(f'Give the values of "{key}" as a list.')
        type = _guess_type(values)
        made.append(Column(Table._check_name(key, "column"), type, v.to_array(values, type)))
    out = Table(name, made)
    return _with_origin(out, f"table({code(out.name)}, {code(columns)})" if columns else f"table({code(out.name)})")


@_builtin("Tables")
def _list_tables(run):
    """A list of the open tables."""
    return list(run.workspace.tables)


@_builtin("Reports")
def _report(run, title):
    """Make an empty report, to which text, graphs, tables and analyses can be added.

    Give it a name, such as r = report("Penguins"). Then r.add(...) adds to it, and r.save("penguins.md") saves it.

    title: The title of the report.
    """
    from .commands import code
    made, space = Report(title), run.workspace
    made.log, name, space.naming = space.log, space.naming, None
    made.variable = name or space.free_report_name()
    space.log.append(f"{made.variable} = report({code(made.title)})")
    return made


@_builtin("Formulas")
def _formula(run, formula):
    """Keep a formula or a condition, to use in several commands.

    Give the result a name, then write $ before that name where the formula is needed: table.select_rows($heavy).

    formula: The formula or condition, such as body_mass_g > 4500.
    """
    return formula


@_builtin("Lists")
def _size(run, value):
    """How many items are in a list or map, or how many rows are in a table.

    value: The list, map or table.
    """
    if isinstance(value, (list, tuple, dict, Table)):
        return float(len(value))
    raise StatError(f"size needs a list, a map or a table, but was given {kind_of(value)}.")


@_builtin("Lists")
def _join_lists(run, first, second):
    """Join two lists, or a list and one more item, into one list.

    first: A list or a single item.
    second: A list or a single item, to go after the first.
    """
    return [x for part in (first, second) for x in (part if isinstance(part, (list, tuple)) else [part])]


@_builtin("Lists")
def _map_names(run, map):
    """The names in a map, as a list.

    map: The map.
    """
    if not isinstance(map, dict):
        raise StatError(f"map_names needs a map, but was given {kind_of(map)}.")
    return list(map)


@_builtin("Files")
def _list_files(run, pattern):
    """The files that match a pattern, as a list in alphabetical order.

    pattern: A file name in which * stands for anything, such as "data/*.csv".
    """
    return sorted(glob.glob(str(Path(_text(pattern, "list_files")).expanduser())))


@_builtin("Files")
def _file_exists(run, path):
    """1 if there is a file with this name, otherwise 0.

    path: The file.
    """
    return Path(_text(path, "file_exists")).expanduser().is_file()


@_builtin("Files")
def _run_script(run, path):
    """Run another script, as if its lines were here.

    path: The script file.
    """
    return run.file(_text(path, "run_script"))


@_builtin("Files")
def _save_script(run, path):
    """Save the script that repeats everything done to the open tables so far.

    path: Where to save it. The name should end in .fly.
    """
    path = Path(_text(path, "save_script")).expanduser()
    try:
        path.write_text(run.workspace.script, encoding="utf-8")
    except OSError as e:
        raise StatError(f'Can\'t save "{path}": {e.strerror}.') from None


@_builtin("LLM")
def _ask_llm(run, request, without_asking=False):
    """Tell an LLM, such as Claude, what to do. Gives back its answer as text.

    The LLM works by running steps in the Fly language on the open tables. It remembers what was said earlier in the
    conversation. Steps that save a file, run a script file, or close or replace a table need your agreement. The window and
    the terminal ask for it. In a script that nobody is watching they are refused, unless without_asking is true.

    request: What you want done, in plain words.
    without_asking: Whether to run every step without asking anyone.
    """
    if not isinstance(without_asking, bool | float | int):
        raise StatError("without_asking must be true or false.")
    agree = (lambda step: True) if without_asking else run.approve
    return run.llm.ask(_text(request, "ask_llm"), agree, run.tell, run.write, run.tell_value, inside=True)


@_builtin("LLM")
def _set_llm(run, provider=None, model=None, connect_with=None, share=None, ask_first=None, remember=False):
    """Choose the LLM, what it can see, and when it asks first. Anything left out stays as it is.

    Changing the provider, the model, how to connect or what is shared starts a new conversation.

    provider: The company's LLM to use. "claude" is Claude from Anthropic. "company_claude" is Claude from your company's own service.
    model: The model, such as "claude-opus-5-6". Left out, a new provider's usual one.
    connect_with: "key" uses the key from set_llm_key. "sign_in" uses the sign-in from sign_in_llm.
    share: "names" sends the names and settings of tables and columns, and numbers of rows. "results" also sends everything
        that the LLM's steps show, which can include your data.
    ask_first: "saving" asks before a step that saves a file, runs a script file, or closes or replaces a table.
        "every_step" asks before every step.
    remember: Whether to use these choices the next time Fly starts too.
    """
    run.llm.set(provider=provider, model=model, connect_with=connect_with, share=share, ask_first=ask_first, remember=bool(remember))


@_builtin("LLM")
def _set_llm_key(run, provider="claude"):
    """Type in the key for an LLM provider. It works only in the terminal, so that keys are never written in scripts.

    The key is kept in the computer's password store, and used from then on. An empty key removes the one that was kept.

    provider: The provider that the key is for.
    """
    from . import llm, llm_keys
    chosen = llm.provider_called(provider)
    if run.llm.is_running_a_step:
        raise StatError("An LLM can't change keys.")
    if run.read_secret is None:
        raise StatError("Keys are never written in scripts. Use set_llm_key in the terminal, or the LLM panel in the window. "
                        f"A script can also use the environment variable {chosen.key_variable}.")
    key = run.read_secret(f"Key for {chosen.title} (it will not be shown): ")
    if not key.strip():
        llm_keys.remove_key(chosen)
        run.write("There is no saved key now.")
        return
    where = run.llm.save_key(chosen, key)
    run.write("Saved in this computer's password store." if where == "password store" else
              "This computer has no password store that Fly can use, so the key will be forgotten when Fly quits.")


@_builtin("LLM")
def _set_llm_service(run, address=None, key_header=None, token_script=None, script_variables=None, models=None):
    """Say where your company's own Claude service is and how to reach it. Anything left out stays as it is.

    It works in the terminal, and asks you to agree, because your key is sent to this address. The settings are kept on this
    computer. Choose the service with set_llm("company_claude"), and save its key with set_llm_key("company_claude").

    address: Where the service is, starting with https://.
    key_header: The name of the header that carries your key. "" sends the key as Anthropic's own service takes it.
    token_script: A Python script on this computer that prints a token, for a service that needs one with each request. "" for none.
    script_variables: Environment variables for that script, as text: "NAME=value, OTHER=value".
    models: The names of the service's models, as text with commas between them. The first is the usual one.
    """
    from . import llm
    if run.llm.is_running_a_step:
        raise StatError("An LLM can't change where it is.")
    if run.approve is None:
        raise StatError("A person must agree to this. Use set_llm_service in the terminal, or the LLM panel in the window.")
    given = {k: x for k, x in (("address", address), ("key_header", key_header), ("token_script", token_script),
                               ("script_variables", script_variables), ("models", models)) if x is not None}
    shown = ", ".join(f"{k}: {show(x)}" for k, x in given.items())
    if not given or not run.approve({"reasons": [f"Your key will be sent to this service, and any token script will be run. {shown}."]}):
        raise StatError("The service's settings were not changed.")
    run.llm.set_service(llm.provider_called("company_claude"), **given)


@_builtin("LLM")
def _llm_service(run):
    """The settings of your company's own Claude service, as a map."""
    from . import llm
    return llm.provider_called("company_claude").service.settings


@_builtin("LLM")
def _sign_in_llm(run, provider="claude"):
    """Sign in to an LLM provider in the browser, in place of using a key. It works only in the terminal, as a person must do it.

    For Claude, sign in to the Claude Console organization that is to pay. A Claude subscription can't be used. The
    sign-in is used from then on.

    provider: The provider to sign in to.
    """
    from . import llm
    chosen = llm.provider_called(provider)
    if run.llm.is_running_a_step:
        raise StatError("An LLM can't sign in.")
    if run.read_secret is None:
        raise StatError("A person must sign in. Use sign_in_llm in the terminal, or the LLM panel in the window.")
    run.llm.sign_in(chosen, wait=True)
    run.write(f"Signed in {chosen.sign_in.who()}".rstrip() + ".")


@_builtin("LLM")
def _sign_out_llm(run, provider="claude"):
    """End a sign-in that was made with sign_in_llm or in the window.

    provider: The provider to sign out of.
    """
    from . import llm
    chosen = llm.provider_called(provider)
    if run.llm.is_running_a_step:
        raise StatError("An LLM can't sign out.")
    run.llm.sign_out(chosen)


@_builtin("LLM")
def _start_llm_conversation(run):
    """Start a new conversation, so that the LLM forgets what was said before."""
    run.llm.start_again()


@_builtin("LLM")
def _llm_settings(run):
    """The provider, the model, how it is connected to, what is shared and when the LLM asks first, as a map."""
    return dict(run.llm.settings)


@_builtin("LLM")
def _llm_sent(run):
    """Everything that has been sent to the LLM's provider in this conversation, as text."""
    return run.llm.sent_text


@_builtin("Messages")
def _stop(run, message):
    """Stop the script with an error message.

    message: What to say.
    """
    raise StatError(show(message))


@_builtin("Messages")
def _help(run, about=None):
    """Explain a command or function, or list them all.

    about: The name of a command or function, in quotes.
    """
    run.write(help_text(about))


def _text(value, who):
    if not isinstance(value, str):
        raise StatError(f"{who} needs text in quotes, but was given {kind_of(value)}.")
    return value


def help_text(about=None):
    if about is None:
        lines = ['Write help("name") to read about one of these.', "", "Table commands, written table.command(...)"]
        lines += [f"  {n:<18}{c.summary}" for n, c in COMMANDS.items()]
        lines += ["", "Graph commands, written graph.command(...)"]
        lines += [f"  {n:<18}{c.summary}" for n, c in GRAPH_COMMANDS.items()]
        lines += ["", "Report commands, written report.command(...)"]
        lines += [f"  {n:<18}{c.summary}" for n, c in REPORT_COMMANDS.items()]
        lines += ["", "Functions", "  print             Show values on one line."]
        lines += [f"  {n:<18}{c.summary}" for n, (_, c) in BUILTINS.items()]
        lines += ["", "Functions for scripts and formulas"]
        lines += [f"  {f.signature:<30}{f.description}" for f in fx.FUNCTIONS.values()]
        return "\n".join(lines)
    info = COMMANDS.get(about) or (BUILTINS[about][1] if about in BUILTINS else REPORT_COMMANDS.get(about))
    if info:
        head = ("table." if about in COMMANDS else "" if about in BUILTINS else "report.") + about
        shown = ", ".join(p["name"] if p["required"] else f"{p['name']}: {default_text(p['default'])}" for p in info.parameters)
        parts = [f"{head}({shown})", "", info.summary, *info.details]
        if info.parameters:
            parts += [""] + [f"  {p['name']:<13}{p['description']}" for p in info.parameters]
        return "\n".join(parts)
    if about in fx.FUNCTIONS:
        return f"{fx.FUNCTIONS[about].signature}\n\n{fx.FUNCTIONS[about].description}"
    if about == "print":
        return "print(value, value, ...)\n\nShow values on one line."
    raise StatError(f'There is no help for "{about}".{suggest(about, [*COMMANDS, *BUILTINS, *REPORT_COMMANDS, *fx.FUNCTIONS])}')


def default_text(value):
    from .commands import code
    return code(value)


# ---------------------------------------------------------------- running

class _Return(Exception):
    def __init__(self, value):
        self.value = value


class Function:
    def __init__(self, name, settings, body, source):
        self.name, self.settings, self.body, self.source = name, settings, body, source


FACTS = ("name", "column_names", "row_count", "selected_rows", "excluded_rows")


class Interpreter:
    """Runs scripts against a workspace. Variables last from one script to the next."""

    def __init__(self, workspace=None, write=print, arguments=()):
        self.workspace = workspace or Workspace()
        self.write = write
        self.variables = {"arguments": list(arguments)}
        self.functions = {}
        self.scopes = []
        self.cancelled = False
        self._files = []
        self._llm = None
        # Whoever is at the terminal, for ask_llm: agree to a step, hear of one, see a value, type a key.
        self.approve = self.tell = self.tell_value = self.read_secret = None

    @property
    def llm(self):
        """The conversation with an LLM, made when it is first needed."""
        if self._llm is None:
            from .llm import Conversation
            self._llm = Conversation(self)
        return self._llm

    # ---- entry points

    def run(self, source, echo=None, source_name=None):
        """Run a script. echo is called with the value of each line that has one."""
        try:
            self._steps(parse(source), echo)
        except _Return:
            raise ScriptError("return can only be used inside a function.", 1, source_name) from None
        except ScriptError as e:
            if source_name and not getattr(e, "placed", False):
                placed = ScriptError(e.message, e.line, source_name)
                placed.placed = True
                raise placed from None
            raise
        except RecursionError:
            raise ScriptError("The script goes too deep.", 1, source_name) from None
        finally:
            self.workspace.naming = None
            if not self._files:
                self.scopes.clear()

    def file(self, path):
        path = Path(path).expanduser()
        try:
            source = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            reason = "it doesn't exist" if isinstance(e, FileNotFoundError) else "it can't be read as a script"
            raise StatError(f'Can\'t run "{path}": {reason}.') from None
        if path.resolve() in self._files:
            raise StatError(f'"{path.name}" is running already, so it can\'t run itself.')
        self._files.append(path.resolve())
        scopes, self.scopes = self.scopes, []
        try:
            self.run(source, source_name=path.name)
        finally:
            self._files.pop()
            self.scopes = scopes

    # ---- steps

    def _steps(self, steps, echo=None):
        for step in steps:
            if self.cancelled:
                raise Stopped()
            try:
                value = getattr(self, "_do_" + step[0])(*step[2:])
            except ScriptError:
                raise
            except StatError as e:
                raise ScriptError(str(e), step[1]) from None
            except MemoryError:
                raise ScriptError("There is not enough memory for this.", step[1]) from None
            if echo and step[0] == "expression" and value is not None:
                echo(value)

    def _do_expression(self, node):
        return self.value(node)

    def _do_assign(self, name, node):
        value = self.value(node, name if not self.scopes else None)
        self._assign(name, value)

    def _assign(self, name, value):
        if self.scopes:
            self.scopes[-1][name] = value
            return
        if isinstance(value, Table) and value.workspace is None:
            self.workspace.naming = name
            self.workspace.add(value)
        self.variables[name] = value
        old = self.workspace.variable(name)
        if old is not None and old is not value:  # the name now means something else
            old.close()

    def _do_assign_item(self, name, at, node):
        whole = self._variable(name)
        at, value = self.value(at), self.value(node)
        if isinstance(whole, dict):
            whole = {**whole, _key(at): value}
        elif isinstance(whole, (list, tuple)):
            whole = list(whole)
            whole[_position(at, len(whole))] = value
        else:
            raise StatError(f'"{name}" is {kind_of(whole)}, so its items can\'t be changed this way.'
                            + (" Use set_cells or fill_cells." if isinstance(whole, Table) else ""))
        self._assign(name, whole)

    def _do_if(self, condition, yes, no):
        self._steps(yes if self._decide(condition) else no)

    def _do_while(self, condition, body):
        while self._decide(condition):
            self._steps(body)
            if self.cancelled:
                raise Stopped()

    def _do_for(self, name, items, body):
        items = self.value(items)
        if not isinstance(items, (list, tuple)):
            raise StatError(f"for needs a list, but was given {kind_of(items)}."
                            + (" Write 1 to 10 to count." if isinstance(items, float) else ""))
        for item in items:
            self._assign(name, item)
            self._steps(body)

    def _do_function(self, name, settings, body):
        if name in BUILTINS or name in fx.FUNCTIONS or name == "print":
            raise StatError(f'There is already a function called "{name}". Choose another name.')
        needed = [(k, d is None, None if d is None else self.value(d)) for k, d in settings]
        self.functions[name] = Function(name, needed, body, None)

    def _do_return(self, node):
        if not self.scopes:
            raise StatError("return can only be used inside a function.")
        raise _Return(None if node is None else self.value(node))

    def _do_try(self, body, name, otherwise):
        try:
            self._steps(body)
        except StatError as e:
            if name:
                self._assign(name, getattr(e, "message", str(e)))
            self._steps(otherwise)

    def _decide(self, node):
        value = self.value(node)
        if value is None:
            raise StatError("This condition is missing, so it is neither true nor false. Test with is_missing first.")
        if not isinstance(value, (bool, int, float)):
            raise StatError(f"A condition must be true or false, not {kind_of(value)}.")
        return value != 0

    # ---- values

    def _variable(self, name):
        for scope in ([self.scopes[-1]] if self.scopes else []) + [self.variables]:
            if name in scope:
                return scope[name]
        table = self.workspace.variable(name)
        if table is not None:
            return table
        known = [*(self.scopes[-1] if self.scopes else ()), *self.variables, *(t.variable for t in self.workspace.tables)]
        raise StatError(f'Nothing is called "{name}" yet.{suggest(name, known) or " Text needs quotes."}')

    def value(self, node, naming=None):
        return getattr(self, "_get_" + node[0])(node, naming)

    def _get_literal(self, node, _):
        return node[1]

    def _get_missing(self, node, _):
        return None

    def _get_variable(self, node, _):
        return self._variable(node[1])

    def _get_rows(self, node, _):
        value = row_value(node[1])
        if value is None:
            return self._get_formula(node, _)
        out = self.value(value)
        if isinstance(out, str) and not isinstance(out, Formula) and fx.is_condition(out):
            raise StatError(f"Write a condition without quotes: {out}")
        return out

    def _get_formula(self, node, _):
        if _TEXT.fullmatch(node[1]):
            raise StatError(f"Write the formula without quotes: {node[1][1:-1]}")
        text = fx.insert(node[1], self._variable)
        fx.parse(text)
        return Formula(text)

    def _get_list(self, node, _):
        return [self.value(x) for x in node[1]]

    def _get_map(self, node, _):
        return {_key(self.value(k)): self.value(x) for k, x in node[1]}

    def _get_to(self, node, _):
        first, last = self.value(node[1]), self.value(node[2])
        for x in (first, last):
            if not isinstance(x, (int, float)) or x != int(x):
                raise StatError("Both sides of to must be whole numbers, such as 1 to 10.")
        if last - first > 10_000_000:
            raise StatError("That is too many numbers.")
        return [float(x) for x in range(int(first), int(last) + 1)]

    def _get_index(self, node, _):
        whole, at = self.value(node[1]), self.value(node[2])
        if isinstance(whole, dict):
            key = _key(at)
            if key not in whole:
                raise StatError(f'The map has nothing called "{show(key)}".{suggest(show(key), map(show, whole))}')
            return whole[key]
        if isinstance(whole, (list, tuple)):
            if isinstance(at, (list, tuple)):
                return [whole[_position(x, len(whole))] for x in at]
            return whole[_position(at, len(whole))]
        if isinstance(whole, Table):
            raise StatError('To read a column, write table.column_values("column").')
        raise StatError(f"Can't take an item from {kind_of(whole)}.")

    def _get_negative(self, node, _):
        x = self.value(node[1])
        if isinstance(x, float):
            return -x
        return _calculate(lambda n, a: fx.Vec("number", -fx._need(a, "number", '"-"').data), x)

    def _get_math(self, node, _):
        op, a, b = node[1], self.value(node[2]), self.value(node[3])
        if type(a) is float and type(b) is float and op != "^":
            if op == "/":
                out = a / b if b else None
            else:
                out = a + b if op == "+" else a - b if op == "-" else a * b
            return out if out is None or math.isfinite(out) else None
        return _calculate(lambda n, x, y: fx._math(op, x, y), a, b)

    def _get_compare(self, node, _):
        if ("missing",) in node[2:]:
            raise StatError("Nothing equals missing. Use is_missing(value) to find missing values.")
        op, a, b = node[1], self.value(node[2]), self.value(node[3])
        if type(a) is float and type(b) is float:
            return float({"=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op])
        return _calculate(lambda n, x, y: fx._compare(op, x, y), a, b)

    def _get_in(self, node, _):
        x, options = self.value(node[1]), []
        for option in node[2]:
            option = self.value(option)
            options += option if isinstance(option, (list, tuple)) else [option]
        if isinstance(x, (list, tuple)):
            return [self._is_in(one, options) for one in x]
        return self._is_in(x, options)

    @staticmethod
    def _is_in(x, options):
        if x is None:
            return None
        found = [_calculate(lambda n, a, b: fx._compare("=", a, b), x, o) for o in options if o is not None]
        return float(any(found))

    def _get_not(self, node, _):
        def work(n, x):
            data = fx._truth(x, "not").data
            return fx.Vec("number", np.where(np.isnan(data), np.nan, data == 0))
        return _calculate(work, self.value(node[1]))

    def _get_and(self, node, _):
        return self._joined(node, 0.0)

    def _get_or(self, node, _):
        return self._joined(node, 1.0)

    def _joined(self, node, settles):
        a = self.value(node[1])
        if isinstance(a, (bool, int, float)) and float(a != 0) == settles:
            return settles  # the second part can't change the answer
        b = self.value(node[2])

        def work(n, x, y):
            x, y = fx._truth(x, node[0]).data, fx._truth(y, node[0]).data
            sure = (~np.isnan(x) & ((x != 0) == settles)) | (~np.isnan(y) & ((y != 0) == settles))
            return fx.Vec("number", np.where(sure, settles, np.where(np.isnan(x) | np.isnan(y), np.nan, 1 - settles)))
        return _calculate(work, a, b)

    # ---- facts, commands and functions

    def _get_fact(self, node, _):
        table, name = self.value(node[1]), node[2]
        if not isinstance(table, Table):
            raise StatError(f'"{name}" can only be asked of a table, not {kind_of(table)}.')
        if name in FACTS:
            value = getattr(table, name)
            return float(value) if isinstance(value, int) else [float(x) if isinstance(x, int) else x for x in value] \
                if isinstance(value, list) else value
        if name in COMMANDS:
            raise StatError(f"{name} is a command, so it needs brackets: {name}(...).")
        raise StatError(f'A table has no "{name}".{suggest(name, [*FACTS, *COMMANDS])}')

    def _get_command(self, node, naming):
        _, target, name, plain, named, _line = node
        table = self.value(target)
        if isinstance(table, Graph):
            return self._other_command(table, GRAPH_COMMANDS, name, plain, named)
        if isinstance(table, Report):
            return self._other_command(table, REPORT_COMMANDS, name, plain, named)
        if not isinstance(table, Table):
            raise StatError(f"{name}(...) needs a table before the dot, not {kind_of(table)}.")
        if name not in COMMANDS:
            hint = " It is written without brackets." if name in FACTS else suggest(name, COMMANDS)
            raise StatError(f'There is no command called "{name}".{hint}')
        args, kwargs = [self.value(x) for x in plain], {k: self.value(x) for k, x in named.items()}
        settings = bind(COMMANDS[name].function, name, (table, *args), kwargs).arguments
        for key, x in settings.items():
            if isinstance(x, Formula) and key not in FORMULA_SETTINGS:
                raise StatError(f"{key} can't be a formula. Text goes in quotes.")
        self.workspace.naming = naming
        args = [str(x) if isinstance(x, Formula) else x for x in args]
        kwargs = {k: str(x) if isinstance(x, Formula) else x for k, x in kwargs.items()}
        try:
            return _plain(getattr(table, name)(*args, **kwargs))
        finally:
            self.workspace.naming = None

    def _other_command(self, target, commands, name, plain, named):
        """A command of a graph or a report. Questions give an answer, and the rest give nothing."""
        if name not in commands:
            raise StatError(f'There is no command called "{name}" for {kind_of(target)}.{suggest(name, commands)} '
                            f"{kind_of(target).capitalize()} has: {', '.join(commands)}.")
        bound = bind(commands[name].function, name, (target, *[self.value(x) for x in plain]),
                     {k: self.value(x) for k, x in named.items()})
        answer = getattr(target, name)(*bound.args[1:], **bound.kwargs)
        return answer if commands[name].kind == "query" else None

    def _get_run(self, node, naming):
        _, name, plain, named, _line = node
        args, kwargs = [self.value(x) for x in plain], {k: self.value(x) for k, x in named.items()}
        if name in self.functions:
            return self._call(self.functions[name], args, kwargs)
        if name == "print":
            if kwargs:
                raise StatError("print has no named settings.")
            self.write(" ".join(map(show, args)))
            return None
        if name in BUILTINS:
            function = BUILTINS[name][0]
            bound = bind(function, name, (self, *args), kwargs)
            self.workspace.naming = naming
            try:
                return _plain(function(*bound.args, **bound.kwargs))
            finally:
                self.workspace.naming = None
        if name in fx.FUNCTIONS:
            return self._formula_function(fx.FUNCTIONS[name], args, kwargs)
        if name in COMMANDS:
            raise StatError(f"{name} is a table command. Write the table first: table.{name}(...).")
        raise StatError(f'There is no function called "{name}".{suggest(name, [*self.functions, "print", *BUILTINS, *fx.FUNCTIONS])}')

    @staticmethod
    def _formula_function(f, args, kwargs):
        if kwargs:
            raise StatError(f"{f.name} has no named settings. It is written {f.signature}.")
        low, high = f.arity
        if f.name == "row":
            raise StatError("row() only works inside a formula.")
        if not low <= len(args) <= high:
            raise StatError(f"{f.name} is written {f.signature}, but was given {len(args)} value{'' if len(args) == 1 else 's'}.")
        if f.group == "Whole column":
            args = [[None] if isinstance(x, (list, tuple)) and not x else x for x in args]
            result = _calculate(f.run, *args)
            return result[0] if isinstance(result, list) and len(args) == 1 else result
        return _calculate(f.run, *args)

    def _call(self, function, args, kwargs):
        names = [k for k, _, _ in function.settings]
        if len(args) > len(names):
            raise StatError(f"{function.name} takes {len(names)} settings, but was given {len(args)}.")
        given = dict(zip(names, args))
        for k, x in kwargs.items():
            if k not in names:
                raise StatError(f'{function.name} has no setting called "{k}".{suggest(k, names)}')
            if k in given:
                raise StatError(f'"{k}" is given twice.')
            given[k] = x
        for k, required, default in function.settings:
            if k not in given:
                if required:
                    raise StatError(f'{function.name} needs a value for "{k}".')
                given[k] = default
        if len(self.scopes) >= MAX_DEPTH:
            raise StatError(f"{function.name} calls itself too many times.")
        self.scopes.append(given)
        try:
            self._steps(function.body)
        except _Return as r:
            return r.value
        finally:
            self.scopes.pop()
        return None


def _plain(value):
    """Whole numbers from commands become ordinary script numbers."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return float(value)
    if isinstance(value, dict):
        return {k: _plain(x) for k, x in value.items()}
    return value


def _key(value):
    if value is not None and not isinstance(value, (str, int, float, dt.date)):
        raise StatError(f"A name in a map can't be {kind_of(value)}.")
    return value


def _position(at, size):
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at != int(at):
        raise StatError("An item's position must be a whole number, starting at 1.")
    if not 1 <= at <= size:
        raise StatError(f"There is no item {int(at)}. The list has {size}.")
    return int(at) - 1
