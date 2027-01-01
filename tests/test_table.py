import datetime as dt
import random
import statistics

import numpy as np
import pytest
from conftest import contents

import fly
from fly import StatError
from fly.language import Interpreter
from fly.workspace import Workspace


def rows(t):
    return [list(r) for r in zip(*[t.column_values(c) for c in t.column_names])]


# ---------------------------------------------------------------- rows

def test_ways_to_name_rows(people):
    for spec, found in [("age > 30", [1, 2]), ("1-2, 4", [1, 2, 4]), (3, [3]), ([1, 4], [1, 4]), (range(2, 4), [2, 3]), ("all", [1, 2, 3, 4]),
                        ("none", []), ("is_missing(name)", [4]), (np.array([True, False, False, True]), [1, 4]), (2.0 * np.ones(1), [2])]:
        assert people.select_rows(spec).selected_rows == found
    people.select_rows("1").exclude_rows("4")
    assert people.select_rows("excluded").selected_rows == [4]
    assert people.select_rows("included").selected_rows == [1, 2, 3]


def test_selection_modes(people):
    people.select_rows("1-2")
    assert people.select_rows("3", mode="add").selected_rows == [1, 2, 3]
    assert people.select_rows("age > 40", mode="narrow").selected_rows == [2]
    people.select_rows("all")
    assert people.select_rows("2", mode="remove").selected_rows == [1, 3, 4]
    assert people.invert_selection().selected_rows == [2]


@pytest.mark.parametrize("spec, message", [("5", "no row 5"), ("0", "no row 0"), ("3-1", "backwards"), ("name", "not a condition"), ("", "Say which rows"),
                                           ("agee > 3", 'Did you mean "age"'), ([0], "from 1 to 4"), (None, "Say which rows"), ({"a": 1}, "Say which rows")])
def test_bad_rows(people, spec, message):
    with pytest.raises(StatError, match=message):
        people.select_rows(spec)


def test_exclude_changes_statistics_not_data(people):
    people.select_rows("age > 40").exclude_rows()
    assert people.excluded_rows == [2] and people.row_count == 4
    assert people.column_statistics("age").column_values("mean") == [31]
    assert people.include_rows("all").excluded_rows == []


def test_add_and_delete_rows(people):
    people.select_rows("2").exclude_rows("1")
    people.add_rows(2, position=2)
    assert people.column_values("name") == ["Ana", None, None, "Ben", "Cy", None]
    assert (people.selected_rows, people.excluded_rows) == ([4], [1])
    assert people.delete_rows("2-3").column_values("name") == ["Ana", "Ben", "Cy", None]
    assert people.delete_rows().column_values("name") == ["Ana", "Cy", None]
    with pytest.raises(StatError, match="Select some rows"):
        people.delete_rows()


def test_sort(people):
    assert people.sort_rows("age").column_values("age") == [28, 34, 51, None]
    assert people.sort_rows("age", descending=True).column_values("age") == [51, 34, 28, None]
    assert people.sort_rows(["sex", "age"], descending=["age"]).column_values("name") == ["Ana", None, "Ben", "Cy"]
    people.set_column("sex", order=["M", "F"])
    assert people.sort_rows("sex").column_values("sex") == ["M", "M", "F", "F"]


def test_sort_keeps_ties_in_place():
    t = fly.table("t", {"k": [1, 1, 0, 1], "i": [1, 2, 3, 4]})
    assert t.sort_rows("k", descending=True).column_values("i") == [1, 2, 4, 3]


# ---------------------------------------------------------------- cells

def test_set_cells(people):
    people.set_cells(1, "age", "35")
    people.set_cells(2, "name", [["Bea", 52], ["Cyd", None]])
    assert rows(people)[:3] == [["Ana", 35, "F"], ["Bea", 52, "M"], ["Cyd", None, "M"]]
    people.set_cells(5, "sex", [["F", 1], ["M", 2]])
    assert people.row_count == 6 and people.column_names[-1] == "Column 4"
    assert people.column_values("Column 4") == [None] * 4 + [1, 2]


@pytest.mark.parametrize("values, expected", [
    ("1,5", [1.5]), (" -0,125 ", [-0.125]), ("1.234", [1.234]), ("1,234.5", [1234.5]), ("1.234,5", [1234.5]),
    ("1,234,567", [1234567]), (["1,5", "NA", "1,234"], [1.5, None, 1.234]), (["1,234", "2.5", 7], [1234, 2.5, 7])])
@pytest.mark.parametrize("before", [[9, 9, 9], [None, None, None]])
def test_decimal_commas_in_cells(values, expected, before):
    t = fly.table("t", {"a": before})
    t.set_cells(1, "a", values)
    if all(x is None or isinstance(x, str) for x in values) or before[0]:  # an empty column given text and numbers becomes text
        assert t.column_values("a") == expected + before[len(expected):]
    assert t.notes == (['"a" was read with a decimal comma, so 1,234 is 1.234.'] if 1.234 in expected and len(expected) > 1 else [])


def test_cells_that_could_be_read_two_ways():
    t = fly.table("t", {"a": [1, 2], "b": [None, None], "c": [None, None]})
    with pytest.raises(StatError, match='"1,234" could be 1234 or 1.234. Choose a point or a comma') as e:
        t.set_cells(1, "a", "1,234")
    assert e.value.unclear == {"text": "1,234", "readings": {".": "1234", ",": "1.234"}}
    assert t.column_values("a") == [1, 2] and t.notes == [] and not t.can_undo
    t.set_cells(1, "b", ["1,234", "5"])
    assert t.column_values("b") == ["1,234", "5"] and "could be 1234 or 1.234" in t.notes[0] and t.unclear["text"] == "1,234"
    for mark, value in ((".", 1234), (",", 1.234)):
        t.set_cells(1, "a", "1,234", decimal_mark=mark)
        assert t.column_values("a") == [value, 2] and t.unclear is None
        t.undo().undo().set_cells(1, "b", [["1,234", "x"]], decimal_mark=mark)
        assert t.column_values("b") == [value, None] and t.column_values("c") == ["x", None]
        t.undo().set_cells(1, "b", "1,234")
    t.set_cells(1, "a", [["1,234", "y", "1,5"]])  # another column settles it
    assert t.column_values("a") == [1.234, 2] and t.column_values("c") == [1.5, None]


def test_cells_with_the_wrong_decimal_mark():
    t = fly.table("t", {"a": [1, 2], "b": [None, None]})
    for values, mark, message in ((["1,5", "2.5"], "auto", '"1,5" is not a number with "." as the decimal mark. "a" holds'),
                                  (["1,5", "x"], "auto", '"x" is not a number. "a" holds'),
                                  ("1.5", ",", '"1.5" is not a number with ","'), ("1", "comma", "not a valid decimal mark")):
        with pytest.raises(StatError, match=message):
            t.set_cells(1, "a", values, decimal_mark=mark)
    t.set_cells(1, "b", "1.5", decimal_mark=",")
    assert t.column_values("b") == ["1.5", None] and "not numbers with" in t.notes[0]


def read_by(how, values, **settings):
    """What a command makes of these texts as numbers."""
    t = fly.table("t", {"a": list(range(len(values)))})
    if how == "replace_values":
        t.replace_values("a", dict(enumerate(values)), **settings)
    elif how == "add_column":
        t.delete_columns("a").add_column("a", values, type="number", **settings)
    else:
        t.delete_columns("a").add_column("a", values).set_column("a", type="number", **settings)
    return t


@pytest.mark.parametrize("how", ["replace_values", "add_column", "set_column"])
def test_other_commands_read_decimal_commas(how):
    for values, expected in ((["1,5", "2"], [1.5, 2]), (["1.234", "NA"], [1.234, None]), (["1,234", "5.5"], [1234, 5.5])):
        t = read_by(how, values)
        assert t.column_values("a") == expected and t.notes == []
    t = read_by(how, ["1,234", "2,5"])
    assert t.column_values("a") == [1.234, 2.5] and t.notes == ['"a" was read with a decimal comma, so 1,234 is 1.234.']
    with pytest.raises(StatError, match="1,234\" could be 1234 or 1.234") as e:
        read_by(how, ["1,234", "5"])
    assert e.value.unclear["text"] == "1,234"
    for mark, value in ((".", 1234), (",", 1.234)):
        t = read_by(how, ["1,234", "5"], decimal_mark=mark)
        assert t.column_values("a") == [value, 5] and t.notes == []
    with pytest.raises(StatError, match="1,5"):
        read_by(how, ["1,5", "2.5"])
    with pytest.raises(StatError, match="valid decimal mark"):
        read_by(how, ["1"], decimal_mark="comma")


def test_unclear_numbers_never_become_missing_or_guesses():
    for values in (["1,234", "x"], ["1,234", "1,5", "2.5"]):  # nothing settles it, and the others disagree
        t = fly.table("t", {"a": values})
        with pytest.raises(StatError, match="could be 1234 or 1.234"):
            t.set_column("a", type="number", invalid="missing")
        assert t.column_values("a") == values
    t.set_column("a", type="number", invalid="missing", decimal_mark=",")
    assert t.column_values("a") == [1.234, 1.5, None]
    t = fly.table("t", {"a": ["1,234", "1,5", "x"]}).set_column("a", type="number", invalid="missing")
    assert t.column_values("a") == [1.234, 1.5, None] and len(t.notes) == 1


def test_replacing_a_number_with_text_still_makes_text():
    t = fly.table("t", {"a": [1.5, 2, 3]}).replace_values("a", {"1.5": "1,234", 2: "high"})
    assert t.column_values("a") == ["1,234", "high", "3"]


def test_filling_with_a_decimal_comma(people):
    assert people.fill_cells("age", "1,5", "1").column_values("age")[0] == 1.5
    with pytest.raises(StatError, match="could be 1234 or 1.234"):
        people.fill_cells("age", "1,234", "1")
    assert people.fill_cells("age", "1,234", "1", decimal_mark=",").column_values("age")[0] == 1.234
    assert people.fill_cells("name", "1,234", "1").column_values("name")[0] == "1,234"


def test_empty_column_takes_the_type_of_what_is_pasted():
    t = fly.table("t", {"a": [], "b": [], "c": [], "z": []})
    t.set_cells(1, "a", [["1", "x", "2026-01-31", "NA"], ["", "7", "", ""]])
    assert [t.column_settings(c)["type"] for c in "abcz"] == ["number", "text", "date", "number"]
    assert rows(t) == [[1, "x", dt.datetime(2026, 1, 31), None], [None, "7", None, None]]


def test_bad_cells_change_nothing(people):
    before = contents(people)
    for settings, message in [((1, "age", "old"), "is not a number"), ((9, "age", 1), "from 1 to 5"), ((1, "agee", 1), "Did you mean"),
                              ((4, "age", [[1], [2], ["x"]]), "is not a number"), ((1, "age", []), "Give one value")]:
        with pytest.raises(StatError, match=message):
            people.set_cells(*settings)
        assert contents(people) == before
    assert not people.can_undo


def test_fill_and_replace(people):
    people.fill_cells("name", "Dee", rows="is_missing(name)")
    assert people.column_values("name")[3] == "Dee"
    people.replace_values("sex", {"F": "female", "M": "male"})
    assert people.column_values("sex") == ["female", "male", "male", "female"]
    people.replace_values("sex", {"female": 1, "male": None}, into="code")
    assert people.column_values("code") == ["1", None, None, "1"]
    assert people.column_names == ["name", "age", "sex", "code"]
    people.replace_values("age", {None: 0, 51: "50"})
    assert people.column_values("age") == [34, 50, 0, 28]
    people.replace_values("age", {0: "none"})
    assert people.column_values("age") == ["34", "50", "none", "28"]
    assert people.column_settings("age")["measure"] == "nominal"
    with pytest.raises(StatError, match='Did you mean "female"'):
        people.replace_values("sex", {"femal": "F"})


# ---------------------------------------------------------------- columns

def test_add_columns(people):
    people.add_column("a", values=[1, 2, 3, 4], position=1).add_column("b").add_column("c", type="date").add_column("d", ["1", "2", "3", "4"], type="number")
    assert people.column_names == ["a", "name", "age", "sex", "b", "c", "d"]
    assert people.column_values("d") == [1, 2, 3, 4]
    for settings, message in [({"name": "a"}, "already"), ({"name": " "}, "needs a name"), ({"name": "z", "values": [1]}, "has 1 values"),
                              ({"name": "z", "values": [1] * 4, "formula": "1"}, "not both"), ({"name": "z", "type": "int"}, "Choose one of"),
                              ({"name": "z", "values": ["x"] * 4, "type": "number"}, "Row 1")]:
        with pytest.raises(StatError, match=message):
            people.add_column(**settings)


def test_first_column_sets_the_row_count():
    t = fly.table("t").add_column("x", [1, 2, 3])
    assert t.row_count == 3 and t.select_rows("x > 1").selected_rows == [2, 3]


def test_columns_can_be_managed(people):
    people.rename_column("sex", "gender").move_column("gender", 1)
    assert people.column_names == ["gender", "name", "age"]
    assert people.delete_columns(["name", "age"]).column_names == ["gender"]


def test_set_column(people):
    people.set_column("age", measure="ordinal", units="years", decimals=1, description="At visit", order=[51, 34])
    s = people.column_settings("age")
    assert (s["measure"], s["units"], s["decimals"], s["description"], s["order"]) == ("ordinal", "years", 1, "At visit", [51, 34])
    assert people.value_counts("age").column_values("value") == [51, 34, 28]
    people.set_column("age", decimals="auto", units="", order=[])
    assert (people.column_settings("age")["decimals"], people.column_settings("age")["units"], people.column_settings("age")["order"]) == (None, "", [])
    with pytest.raises(StatError, match="can't be continuous"):
        people.set_column("sex", measure="continuous")


def test_change_type(people):
    people.set_column("age", type="text")
    assert people.column_values("age") == ["34", "51", None, "28"]
    assert people.column_settings("age")["measure"] == "nominal"
    people.set_column("age", type="number")
    assert people.column_values("age") == [34, 51, None, 28]
    assert people.column_settings("age")["measure"] == "continuous"
    with pytest.raises(StatError, match='3 values in "name" can\'t be read as a number, such as "Ana" in row 1'):
        people.set_column("name", type="number")
    assert people.set_column("name", type="number", invalid="missing").column_values("name") == [None] * 4


def test_formula_columns_stay_up_to_date(people):
    people.add_column("next", formula="age + 1").add_column("twice", formula="next * 2")
    people.set_cells(1, "age", 40)
    assert people.column_values("twice") == [82, 104, None, 58]
    people.rename_column("age", "Age now")
    assert people.column_settings("next")["formula"] == "[Age now] + 1"
    people.add_rows().set_cells(5, "Age now", 9)
    assert people.column_values("twice")[-1] == 20
    people.add_column("n", formula="row()").sort_rows("Age now")
    assert people.column_values("n") == [1, 2, 3, 4, 5]
    with pytest.raises(StatError, match="worked out by a formula"):
        people.set_cells(1, "twice", 1)
    people.remove_formula("twice").set_cells(1, "twice", 1)
    assert people.column_values("twice")[0] == 1


def test_formula_problems_change_nothing(people):
    people.add_column("a", formula="age").add_column("b", formula="a")
    before = contents(people)
    for work, message in [(lambda: people.set_formula("a", "b + 1"), "round in a circle"), (lambda: people.set_formula("a", "a"), "circle"),
                          (lambda: people.delete_columns("age"), "used in the formula"), (lambda: people.set_column("a", type="text"), "from its formula"),
                          (lambda: people.add_column("c", formula="a + sex"), "doesn't work")]:
        with pytest.raises(StatError, match=message):
            work()
        assert contents(people) == before
    people.delete_columns(["age", "a", "b"])


# ---------------------------------------------------------------- statistics

def test_statistics_match_published_r_output():
    # summary(mtcars$mpg) and sd(mtcars$mpg) in R
    mpg = [21, 21, 22.8, 21.4, 18.7, 18.1, 14.3, 24.4, 22.8, 19.2, 17.8, 16.4, 17.3, 15.2, 10.4, 10.4, 14.7, 32.4, 30.4, 33.9, 21.5, 15.5, 15.2,
           13.3, 19.2, 27.3, 26, 30.4, 15.8, 19.7, 15, 21.4]
    s = fly.table("mtcars", {"mpg": mpg}).column_statistics()
    found = {c: s.column_values(c)[0] for c in s.column_names}
    for name, value in {"count": 32, "mean": 20.090625, "sd": 6.026948, "min": 10.4, "q1": 15.425, "median": 19.2, "q3": 22.8, "max": 33.9}.items():
        assert found[name] == pytest.approx(value, abs=5e-7), name


def test_statistics_match_python(penguins):
    for name in ("bill_length_mm", "body_mass_g"):
        x = [v for v in penguins.column_values(name) if v is not None]
        s = penguins.column_statistics(name)
        q = statistics.quantiles(x, n=4, method="inclusive")
        want = {"count": len(x), "missing": 2, "mean": statistics.fmean(x), "sd": statistics.stdev(x), "q1": q[0], "median": q[1], "q3": q[2], "sum": sum(x)}
        for k, value in want.items():
            assert s.column_values(k)[0] == pytest.approx(value, rel=1e-12), k


def test_statistics_of_little_data():
    t = fly.table("t", {"one": [5, None], "none": [None, None], "same": [.1, .1], "d": [dt.date(2026, 1, 1), dt.date(2025, 1, 1)]})
    s = t.column_statistics()
    assert s.column_values("sd") == [None, None, 0, None]
    assert s.column_values("sum") == [5, None, .2, None]
    assert s.column_values("first") == [None, None, None, dt.datetime(2025, 1, 1)]


def test_value_counts(penguins):
    c = penguins.exclude_rows('species = "Gentoo"').value_counts("species")
    assert rows(c)[0][:2] == ["Adelie", 152] and len(rows(c)) == 2
    assert sum(c.column_values("percent")) == pytest.approx(100)


# ---------------------------------------------------------------- new tables

def test_subset(people):
    people.add_column("next", formula="age + 1").exclude_rows("2")
    s = people.subset("1-2", columns=["next", "name"], name="few")
    assert rows(s) == [[35, "Ana"], [52, "Ben"]]
    assert s.column_settings("next")["formula"] is None and s.excluded_rows == [2] and s.name == "few"


def test_summarize(penguins):
    s = penguins.summarize("body_mass_g", by=["species", "sex"], statistics=["mean", "count"])
    groups = {}
    for species, sex, mass in zip(*[penguins.column_values(c) for c in ("species", "sex", "body_mass_g")]):
        groups.setdefault((species, sex), []).append(mass)
    assert s.row_count == len(groups)
    for species, sex, n, mean, count in rows(s):
        mass = [m for m in groups[species, sex] if m is not None]
        assert (n, count, mean) == (len(groups[species, sex]), len(mass), pytest.approx(statistics.fmean(mass)))
    assert rows(s)[2][1] is None  # the group with missing sex comes last
    assert rows(penguins.summarize()) == [[344]]
    with pytest.raises(StatError, match="needs numbers"):
        penguins.summarize("species")


def test_stack_and_split_are_opposites():
    t = fly.table("t", {"id": [1, 2, 3], "before": [5, None, 7], "after": [6, 8, None]})
    long = t.stack(["before", "after"], label="when", value="score")
    assert rows(long)[:3] == [[1, "before", 5], [1, "after", 6], [2, "before", None]]
    assert rows(long.split("when", "score")) == rows(t)
    assert long.split("when", "score").column_names == t.column_names


def test_reshape_problems(people):
    with pytest.raises(StatError, match="same type"):
        people.stack(["name", "age"])
    with pytest.raises(StatError, match="Rows 2 and 3 belong in the same place"):
        people.subset("all", ["sex", "age"]).add_column("k", [1, 2, 2, 3]).split("sex", "age", by="k")


def test_join():
    a = fly.table("a", {"k": [1, 2, 2, None], "x": ["p", "q", "r", "s"]})
    b = fly.table("b", {"k": [2, 3, None, 2], "x": ["A", "B", "C", "D"]})
    both = a.join(b, by="k")
    assert both.column_names == ["k", "x", "x (b)"]
    assert rows(both) == [[2, "q", "A"], [2, "q", "D"], [2, "r", "A"], [2, "r", "D"]]
    assert len(rows(a.join(b, by="k", keep="first_table"))) == 6
    everything = rows(a.join(b, by="k", keep="both_tables"))
    assert everything[-2:] == [[3, None, "B"], [None, None, "C"]] and len(everything) == 8
    with pytest.raises(StatError, match="No rows match"):
        a.join(b.subset("k = 3"), by="k")
    with pytest.raises(StatError, match="Expected another table"):
        a.join("b", by="k")


def test_append(people):
    more = fly.table("more", {"age": [9], "town": ["Rome"]})
    t = people.append(more)
    assert t.column_names == ["name", "age", "sex", "town"]
    assert rows(t)[-1] == [None, 9, None, "Rome"]
    with pytest.raises(StatError, match="holds number values"):
        people.append(fly.table("bad", {"age": ["old"]}))


# ---------------------------------------------------------------- undo and the script

def test_undo_and_redo(people):
    start = contents(people)
    people.set_cells(1, "age", 1)
    middle = contents(people)
    people.delete_columns("sex")
    end = contents(people)
    assert contents(people.undo()) == middle and contents(people.undo()) == start and not people.can_undo
    assert contents(people.redo()) == middle and contents(people.redo()) == end
    people.undo().sort_rows("age")
    with pytest.raises(StatError, match="nothing to redo"):
        people.redo()


def test_undo_history_is_limited(people):
    for i in range(150):
        people.set_cells(1, "age", i)
    assert len(people._undo) == 100


def test_a_new_selection_replaces_the_last_one_in_the_script(people):
    n = len(people.log)
    people.select_rows("1").select_rows("2").select_rows("age > 30")
    assert people.log[n:] == ["people.select_rows(age > 30)"]
    people.exclude_rows().select_rows("1").select_rows("2", mode="add")
    assert len(people.log) == n + 4
    assert people.undo().selected_rows == [1]


def replay(workspace):
    again = Interpreter(write=lambda x: None)
    again.run(workspace.script)
    assert [contents(t) for t in again.workspace.tables] == [contents(t) for t in workspace.tables], workspace.script
    assert [t.variable for t in again.workspace.tables] == [t.variable for t in workspace.tables]


@pytest.mark.parametrize("seed", range(60))
def test_script_repeats_any_work_exactly(seed):
    """Do random things, some of which fail, then check that the recorded script gives the same tables."""
    r = random.Random(seed)
    w = Workspace()
    for name in ("One", "$two for", "if"):
        w.add(fly.table(name, {"id": [r.randint(1, 5) for _ in range(6)], "x y": [r.choice([None, 1.5, -2, 1e-7]) for _ in range(6)],
                               "$g": [r.choice(["a", 'b"q', "c\nd", None]) for _ in range(6)],
                               "d": [r.choice([None, dt.date(2026, 1, r.randint(1, 28))]) for _ in range(6)]}))

    def col(t):
        return r.choice(t.column_names)

    def row(t):
        return r.choice(["all", "selected", "excluded", "included", f"1-{max(1, t.row_count // 2)}", "id > 2", '[$g] = "a"', "is_missing([x y])", [1, 2]])
    acts = [
        lambda t: t.select_rows(row(t), mode=r.choice(["replace", "add", "narrow", "remove"])), lambda t: t.select_rows(row(t)), lambda t: t.invert_selection(),
        lambda t: t.exclude_rows(row(t)), lambda t: t.include_rows(), lambda t: t.add_rows(2, position=r.choice([None, 1])), lambda t: t.delete_rows(row(t)),
        lambda t: t.sort_rows([col(t)], descending=r.random() < .5), lambda t: t.set_cells(r.randint(1, t.row_count + 1), col(t), r.choice([3, "4", "z", None, [[1, "x"], [None, 2]]])),
        lambda t: t.fill_cells(col(t), r.choice([1, "w", None]), rows=row(t)), lambda t: t.replace_values("$g", {"a": r.choice(["new", None]), None: "gap"}, into=r.choice([None, "R"])),
        lambda t: t.add_column(f"c{r.randint(1, 9)}", formula=r.choice(["id * 2", "mean([x y], [$g])", "row()", "lag(id)", 'if(id > 2, "}", "{")'])),
        lambda t: t.add_column("v", values=[dt.date(2026, 1, 1)] * t.row_count), lambda t: t.delete_columns(col(t)), lambda t: t.rename_column(col(t), r.choice(["id", "new", "$g"])),
        lambda t: t.move_column(col(t), 1), lambda t: t.set_column(col(t), measure="ordinal", units="k\"g", type=r.choice([None, "text"])), lambda t: t.set_column("$g", order=["c\nd", "a"]),
        lambda t: t.set_formula(col(t), "id + 1"), lambda t: t.remove_formula(col(t)), lambda t: t.undo(), lambda t: t.undo(), lambda t: t.redo(),
        lambda t: t.subset(row(t)), lambda t: t.summarize("id", by=[col(t)]), lambda t: t.stack(["id", "x y"]), lambda t: t.split("$g", "id", by=["x y", "d"]),
        lambda t: t.join(r.choice(w.tables), by="id", keep="both_tables"), lambda t: t.append(r.choice(w.tables)), lambda t: t.rename_table(r.choice("AB")),
        lambda t: t.close() if len(w.tables) > 3 else None]
    worked = 0
    for _ in range(60):
        t = r.choice(w.tables)
        before = contents(t)
        try:
            r.choice(acts)(t)
            worked += 1
        except StatError:
            assert contents(t) == before
    assert worked > 15
    replay(w)


def test_large_table():
    n = 300_000
    t = fly.table("big", {"x": np.arange(n) * 1.0, "g": np.arange(n) % 7})
    t.add_column("z", formula="(x - mean(x)) / sd(x)").select_rows("g = 3 and x > 1000").exclude_rows()
    s = t.summarize("z", by="g")
    assert s.row_count == 7 and abs(sum(t.array("z"))) < 1e-6
    t.set_cells(5, "x", 9).sort_rows("g")
    assert t.column_values("x", rows=1) == [0]
