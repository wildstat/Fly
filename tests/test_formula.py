import datetime as dt
import math

import pytest

import fly
from fly import StatError
from fly import formula as fx

D = dt.datetime


@pytest.fixture(scope="module")
def t():
    return fly.table("t", {
        "x": [1, 2, None, 4], "y": [2, 0, 3, 4], "g": ["a", "b", "a", None], "s": [" Ab ", "b", "12", None],
        "d": [dt.date(2026, 1, 31), dt.date(2024, 2, 29), None, dt.date(1969, 12, 28)], "body mass": [1, 1, 1, 1], "odd]name": [5, 5, 5, 5]})


CASES = {
    "1 + 2 * 3": 7, "(1 + 2) * 3": 9, "-2 ^ 2": -4, "2 ^ 3 ^ 2": 512, "2 ^ -1": .5, "10 - 4 - 3": 3, "8 / 4 / 2": 1, "2 ** 3": 8, "- -3": 3,
    "x + y": [3, 2, None, 8], "x / y": [.5, None, None, 1], "0 / 0": None, "[body mass] + 1": 2, "[odd]]name]": 5,
    "x > 1": [0, 1, None, 1], "x == 2": [0, 1, None, 0], "x <> 2": [1, 0, None, 1], 'g = "a"': [1, 0, 1, None], "g < 'b'": [1, 0, 1, None],
    'g in ("a", "z")': [1, 0, 1, None], "x not in (1, 2)": [0, 0, None, 1], 'g in {"a", "z"}': [1, 0, 1, None], "x not in {1, 2}": [0, 0, None, 1],
    "x > 1 and y > 1": [0, 0, None, 1], "x > 1 or y > 1": [1, 1, 1, 1], "not x > 1": [1, 0, None, 0], "true or missing": 1, "false and missing": 0,
    "true and missing": None, "not missing": None,
    'if(x > 1, "big", "small")': ["small", "big", None, "big"], "if(x > 3, 3, x > 1, 2, 1)": [1, 2, None, 3], "if(x > 1, x)": [None, 2, None, 4],
    "is_missing(x)": [0, 0, 1, 0], "if_missing(x, 0)": [1, 2, 0, 4], 'if_missing(g, "none")': ["a", "b", "a", "none"],
    "abs(-2)": 2, "sqrt(9)": 3, "sqrt(-1)": None, "exp(0)": 1, "log(0)": None, "log10(1000)": 3, "log2(8)": 3, "floor(-1.5)": -2, "ceiling(-1.5)": -1,
    "sin(0)": 0, "cos(0)": 1, "tan(0)": 0, "round(2.5)": 3, "round(-2.5)": -3, "round(3.14159, 2)": 3.14, "round(1234, -2)": 1200, "bin(7, 5)": 5, "bin(-1, 5)": -5,
    "mean(x)": 7 / 3, "count(x)": 3, "sum(x)": 7, "min(x)": 1, "max(x)": 4, "median(y)": 2.5, "q1(y)": 1.5, "q3(y)": 3.25,
    "sd(y)": math.sqrt(8.75 / 3), "sum(y, g)": [5, 0, 5, None], "count(x, g)": [1, 1, 1, None], "sd(x, g)": None, "max(d)": D(2026, 1, 31), "count(g)": 3,
    "row_mean(x, y)": [1.5, 1, 3, 4], "row_sum(x, y)": [3, 2, 3, 8], "row_min(x, y)": [1, 0, 3, 4], "row_max(x, y)": [2, 2, 3, 4], "row_sum(missing)": None,
    "row()": [1, 2, 3, 4], "lag(x)": [None, 1, 2, None], "lag(x, -1)": [2, None, 4, None], "lag(x, 9)": None, "rank(y)": [2, 1, 3, 4], "rank([body mass])": 2.5,
    "upper(s)": [" AB ", "B", "12", None], "lower(s)": [" ab ", "b", "12", None], "trim(s)": ["Ab", "b", "12", None], "length(s)": [4, 1, 2, None],
    'contains(s, "b")': [1, 1, 0, None], 'starts_with(s, "1")': [0, 0, 1, None], 'ends_with(s, "2")': [0, 0, 1, None],
    'replace(s, "b", "c")': [" Ac ", "c", "12", None], "substring(s, 2, 2)": ["Ab", None, "2", None], 'join_text(g, "-", y)': ["a-2", "b-0", "a-3", None],
    "number(s)": [None, None, 12, None], 'number("1,5")': 1.5, 'number("1,234.5")': 1234.5, 'number("1,234")': None, 'number("1.234")': 1.234,
    'number("1,234", ".")': 1234, 'number("1,234", ",")': 1.234, 'number("1.5", ",")': None, 'number(x, ",")': [1, 2, None, 4], "text(y)": ["2", "0", "3", "4"], 'date("2026-02-30")': None, 'date("2026-01-31")': D(2026, 1, 31),
    "year(d)": [2026, 2024, None, 1969], "month(d)": [1, 2, None, 12], "day(d)": [31, 29, None, 28], "weekday(d)": [6, 4, None, 7],
    "d + 1": [D(2026, 2, 1), D(2024, 3, 1), None, D(1969, 12, 29)], "d - 0.5": [D(2026, 1, 30, 12), D(2024, 2, 28, 12), None, D(1969, 12, 27, 12)],
    'd - "2026-01-01"': [30, -672, None, -20458], "d > '2025-01-01'": [1, 0, None, 0], "1 + d": [D(2026, 2, 1), D(2024, 3, 1), None, D(1969, 12, 29)],
    '"it""s"': 'it"s', "10 ^ 400": None, "missing": None,
}


@pytest.mark.parametrize("formula", CASES)
def test_result(t, formula):
    expected = CASES[formula] if isinstance(CASES[formula], list) else [CASES[formula]] * 4
    u = t.subset("all")
    u.add_column("new", formula=formula)
    found = u.column_values("new")
    if any(isinstance(x, float) for x in expected if x is not None):
        assert found == [None if x is None else pytest.approx(x) for x in expected]
    else:
        assert found == expected


def test_every_function_is_tested():
    text = " ".join(CASES)
    assert [f for f in fx.FUNCTIONS if f + "(" not in text] == []


@pytest.mark.parametrize("formula, message", [
    ("", "empty"), ("1 +", "at the end"), ("(1", 'Expected "\\)"'), ("1 2", "Did not expect"), ('"abc', "quote is not closed"), ("[abc", "\\[ is not closed"),
    ("x & y", 'Write "and"'), ("speling", 'no column called "speling"'), ("bodymass", 'Did you mean "body mass"'), ("meen(x)", 'Did you mean "mean"'),
    ("sqrt()", "given 0 values"), ("x = missing", "is_missing"), ("1 < x < 3", "two things at a time"), ("x + g", "adds numbers"), ("x * g", "needs a number"), ('"a" + "b"', "join_text"),
    ("x = g", "Can't compare"), ('d > "soon"', "not a date"), ("mean(g)", "needs a number"), ("lag(x, y)", "whole number"), ("number(s, 2)", "decimal mark"), ("number(s, g)", "decimal mark"), ("bin(x, 0)", "above 0"),
    ('if(x > 1, 1, "a")', "same type"), ("g and x", "joins conditions"), ("$x", "Expected a value"), ("(" * 5000 + "1" + ")" * 5000, "too many")])
def test_mistakes_are_explained(t, formula, message):
    with pytest.raises(StatError, match=message):
        t.subset("all").add_column("new", formula=formula)


def test_long_formula_does_not_crash(t):
    u = t.subset("all")
    try:
        u.add_column("new", formula="+".join(["1"] * 20000))
    except StatError as e:
        assert "too many" in str(e)


def test_rename_in_formula():
    assert fx.rename_in('a + [a] + ab + "a" + lag(a) + mean(b)', "a", "new name") == '[new name] + [new name] + ab + "a" + lag([new name]) + mean(b)'
    assert fx.rename_in("mean(mean)", "mean", "m") == "mean(m)"


@pytest.mark.parametrize("name", ["a", "a.b", "é", "and", "a b", "a]b", "1a", "$x", "Missing", "x\"y"])
def test_any_column_name_can_be_used(name):
    t = fly.table("t", {name: [1, 2]})
    t.add_column("new one", formula=fx.quote_name(name) + " + 1")
    assert t.column_values("new one") == [2, 3]


def test_numbers_that_could_be_read_two_ways_are_missing_with_a_note():
    t = fly.table("t", {"c": ["1,234", "2,5", "5,678", "x"]}).add_column("n", formula="number(c)")
    assert t.column_values("n") == [None, 2.5, None, None]
    assert t.notes == ['In the formula for "n", 2 values could be read two ways, so number makes them missing. For example, 1,234 could be '
                       '1234 or 1.234. Write number(x, ".") or number(x, ",") to say which mark is the decimal mark.']
    t.set_cells(2, "c", "3,5").sort_rows("c").select_rows("n > 1")  # as many as before, so nothing new to say
    assert len(t.notes) == 1
    t.set_cells(1, "c", "3").set_cells(1, "c", "9,876")  # one fewer, then one more
    assert len(t.notes) == 2
    t.undo().redo().undo().set_cells(1, "c", "9,876")
    assert len(t.notes) == 3
    with pytest.raises(StatError):
        t.add_column("bad", formula='number(c) + "a"')
    assert len(t.notes) == 3
    t.set_formula("n", 'number(c, ",")')
    assert 9.876 in t.column_values("n") and len(t.notes) == 3
    t.select_rows("number(c) > 5")
    assert t.notes[3].startswith("In the condition for the rows, ") and len(t.notes) == 4


def test_note_about_unclear_numbers_comes_back_with_a_saved_table(tmp_path):
    t = fly.table("t", {"c": ["1,234"]}).add_column("n", formula="number(c)")
    t.save(str(tmp_path / "t.flytable"))
    assert fly.open(tmp_path / "t.flytable").notes == t.notes and len(t.notes) == 1


def test_no_rows():
    t = fly.table("t", {"x": [], "g": []})
    for f in ("mean(x)", "x + 1", "rank(x)", "lag(x)", "row()", "mean(x, g)", "upper(text(x))"):
        t.add_column(f, formula=f)
        assert t.column_values(f) == []
