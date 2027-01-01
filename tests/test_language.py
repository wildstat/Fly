import pytest

import fly
from fly import StatError, language
from fly.language import FACTS, Incomplete, Interpreter, ScriptError, parse


def run(script, **variables):
    out = []
    i = Interpreter(write=out.append)
    i.variables.update(variables)
    i.run(script)
    return "\n".join(out)


def shown(expression, **variables):
    return run(f"print({expression})", **variables)


@pytest.mark.parametrize("expression, result", [
    ("1 + 2 * 3 ^ 2", "19"), ("-2 ^ 2", "-4"), ("7 / 2", "3.5"), ("1 / 0", "missing"), ("0.1 + 0.2", "0.30000000000000004"), ("1e300 * 1e300", "missing"),
    ("missing + 1", "missing"), ('"a" = "a"', "1"), ("3 > 2 and 2 > 3", "0"), ("not true", "0"), ("true", "1"),
    ("{1, 2, 3} * 2", "{2, 4, 6}"), ("{1, 2} + {10, 20}", "{11, 22}"), ("{1, missing} > 1", "{0, missing}"), ("-{1, 2}", "{-1, -2}"),
    ("1 to 4", "{1, 2, 3, 4}"), ("3 to 1", "{}"), ("sum(1 to 100)", "5050"), ("mean({})", "missing"), ("count({})", "0"), ("mean({1, missing, 3})", "2"),
    ("median(5)", "5"), ("sum({1, 2, 3}, {\"a\", \"b\", \"a\"})", "{4, 2, 4}"), ("round(3.14159, 2)", "3.14"), ("sqrt({4, 9})", "{2, 3}"), ("rank({3, 1})", "{2, 1}"),
    ('join_text("a", 1, "b")', "a1b"), ('upper("x")', "X"), ("if(1 > 2, 3, 4)", "4"), ("if_missing(missing, 5)", "5"), ("is_missing({1, missing})", "{0, 1}"),
    ("3 in {1, 3}", "1"), ("3 in (1, 2)", "0"), ("3 not in {1, 2}", "1"), ("{1, 5} in {5}", "{0, 1}"), ("missing in {1}", "missing"),
    ("{1, 2, 3}[2]", "2"), ("{1, 2, 3}[{3, 1}]", "{3, 1}"), ('{"a": 1, "b": 2}["b"]', "2"), ('{"a": 1}', '{"a": 1}'), ("{:}", "{:}"), ("{}", "{}"),
    ("size({1, 2})", "2"), ('map_names({"a": 1})', '{"a"}'), ("join_lists({1}, 2)", "{1, 2}"), ('date("2026-01-31") + 1', "2026-02-01"),
    ('"He said ""hi"""', 'He said "hi"'), ("'it''s'", "it's"), ('"C:\\new"', "C:\\new"), ("formula(a > 1)", "formula(a > 1)"), ("formula(if([a, b)] = \"x)\", 1, 2))", "formula(if([a, b)] = \"x)\", 1, 2))"), ("false and stop(1)", "0"), ("true or stop(1)", "1"),
    ('size("a, b")' if False else "length(\"a, b\")", "4"), ("1, 2, \"x\"", "1 2 x"), ("(1 +\n 2)", "3")])
def test_expressions(expression, result):
    assert shown(expression) == result


def test_formula_functions_agree_with_columns():
    x = [3, 1, None, 7]
    t = fly.table("t", {"x": x})
    for f in ("mean(x)", "rank(x)", "x ^ 2 / 3", "round(x / 3, 2)", "x > 2", "if(x > 2, 1, 0)", "lag(x)", "sd(x)"):
        t.add_column("f", formula=f)
        column = t.column_values("f")
        script = fly.run(f"y = {f}", {"x": x})["y"]
        assert script == (column if isinstance(script, list) else column[0]), f
        t.undo()


def test_steps():
    assert run("""
        # a comment
        total = 0
        for i in 1 to 5     # another
          if i = 2
            total = total + 100
          else if i = 3
            total = total + 1000
          else
            total = total + i
          end
        end
        while total > 1000
          total = total - 7
        end
        print(total)
        x = {1, 2}
        x[1] = 9
        m = {"a": 1}
        m["b"] = x
        y = x
        y[2] = 0
        print(x, m, y)
        """) == '998 {9, 2} {"a": 1, "b": {9, 2}} {9, 0}'.replace("998 ", "998\n")


def test_functions():
    assert run("""
        scale = 10
        function scaled(x, by: scale)
          y = x * by
          return y
        end
        function factorial(n)
          if n <= 1
            return 1
          end
          return n * factorial(n - 1)
        end
        function nothing()
        end
        scale = 99
        print(scaled(2), scaled(2, by: 3), factorial(10), nothing())
        """) == "20 6 3628800 missing"
    with pytest.raises(ScriptError, match='Nothing is called "y"'):
        run("function f(x)\ny = x\nend\nf(1)\nprint(y)")


def test_try():
    assert run('try\nstop("oh no")\ncatch why\nprint("caught:", why)\nend') == "caught: oh no"
    assert run("try\nprint(1)\ncatch\nprint(2)\nend") == "1"


def test_formulas_can_use_script_values():
    t = fly.table("t", {"x": [1, 2, 3], "g": ["a", "b", "c"], "$odd": [1, 1, 2]})
    assert run("""
        limit = 1
        wanted = {"a", "c"}
        name = "x"
        t.select_rows(x > $limit)
        print(t.selected_rows)
        t.select_rows(g in $wanted)
        print(t.selected_rows)
        t.select_rows([$name] = 2 or [$$odd] = 2)
        print(t.selected_rows)
        t.add_column("less", formula: x - $limit)
        print(t.column_settings("less")["formula"])
        limit = -1
        print(formula(x - $limit))
        """, t=t).splitlines() == ["{2, 3}", "{1, 3}", "{2, 3}", "x - 1", "formula(x - (-1))"]


@pytest.mark.parametrize("rows, selected", [
    ("x > 1", [2, 3, 4]), ("2", [2]), ("{1, 3}", [1, 3]), ('"1-2, 4"', [1, 2, 4]), ('"all"', [1, 2, 3, 4]), ("2 to 3", [2, 3]), ("{}", []), ("{1, $n}", [1, 2]),
    ("$n to 4", [2, 3, 4]), ("$picked", [1, 4]), ("$picked[2]", [4]), ("$other.selected_rows", [2]), ("$n to $other.row_count", [2, 3]), ("$word", [1, 2, 3, 4]),
    ("$big", [3, 4]), ("$big or x = 1", [1, 3, 4]), ("x < 4 and $big", [3]), ("2 < x", [3, 4]), ('"b" = g', [2, 4]), ("x = $n", [2]), ("$n = x", [2]), ("row() > $n", [3, 4]),
    ('g in {"b", "c"}', [2, 3, 4]), ('g not in {"b"}', [1, 3]), ('g in ("b")', [2, 4]), ("[a, b)] = 1", [1]), ('g = "a"', [1]), ("true", [1, 2, 3, 4]),
    ("x > 1 # not the first\n and x < 4", [2, 3]), ("  # a note, with a comma\n x > 3", [4]), ("rows: x = 4", [4]), ('x = 4, mode: "replace"', [4])])
def test_ways_to_choose_rows(rows, selected):
    t = fly.table("t", {"x": [1, 2, 3, 4], "g": ["a", "b", "c", "b"], "a, b)": [1, 2, 3, 4]})
    other = fly.table("other", {"x": [1, 2, 3]}).select_rows([2])
    i = Interpreter()
    i.variables.update(t=t, other=other, n=2.0, picked=[1.0, 4.0], word="all")
    i.run(f"big = formula(x > 2)\nt.select_rows({rows})")
    assert t.selected_rows == selected
    again = fly.table("t", {"x": [1, 2, 3, 4], "g": ["a", "b", "c", "b"], "a, b)": [1, 2, 3, 4]})
    fly.run(t.log[-1], {"t": again})  # what is recorded needs nothing from the script
    assert again.selected_rows == selected


@pytest.mark.parametrize("settings", [{"formula": '"a, b"'}, {"formula": "'it''s'"}, {"formula": "[$n] + 1"}, {"formula": "x\n+ 1"}, {"formula": '"("'}, {"formula": "-5"}])
def test_any_formula_is_recorded_so_that_it_can_run_again(settings):
    tables = [fly.table("t", {"x": [1, 2], "$n": [5, 6]}) for _ in range(2)]
    tables[0].add_column("new", **settings)
    fly.run(tables[0].log[-1], {"t": tables[1]})
    assert tables[0].column_values("new") == tables[1].column_values("new")


def test_a_kept_formula():
    t = fly.table("t", {"x": [1, 2, 3]})
    assert run("""
        function pick(table, which)
          table.select_rows($which)
          return table.selected_rows
        end
        half = formula(x / 2)
        t.add_column("half", formula: $half)
        t.add_column("more", formula: $half * 10)
        print(t.column_settings("half")["formula"], t.column_settings("more")["formula"], pick(t, formula(half >= 1)))
        """, t=t) == "x / 2 (x / 2) * 10 {2, 3}"


def test_tables_in_scripts(tmp_path):
    out = run(f"""
        p = open("{fly.sample().replace(chr(92), "/")}")
        s = p.summarize("body_mass_g", by: "species", statistics: "mean")
        for row in 1 to s.row_count
          print(s.column_values("species")[row], round(s.column_values("body_mass_g_mean")[row], 1))
        end
        print(p.name, size(p), size(list_tables()))
        s.save("{(tmp_path / "s.csv").as_posix()}")
        print(file_exists("{(tmp_path / "s.csv").as_posix()}"), size(list_files("{tmp_path.as_posix()}/*.csv")))
        """)
    assert out.splitlines() == ["Adelie 3700.7", "Chinstrap 3733.1", "Gentoo 5076", "penguins 344 2", "1 1"]


def test_facts():
    t = fly.table("t", {"x": [1, 2]})
    assert run("\n".join(f"print(t.{f})" for f in FACTS), t=t).splitlines() == ["t", '{"x"}', "2", "{}", "{}"]


def test_reusing_a_name_drops_the_old_table():
    i = Interpreter()
    i.run('t = table("one", {"x": {1, 2}})\nt = t.subset(x > 1)\nu = t\nu.sort_rows("x")')
    assert [(t.variable, t.name, t.row_count) for t in i.workspace.tables] == [("t", "one subset", 1)]
    assert i.workspace.log == ['t = table("one", {"x": {1, 2}})', "t = t.subset(x > 1)", 't.sort_rows("x")']
    i.run("t = 5")
    assert i.workspace.tables == [] and i.workspace.log[-1] == "t.close()"


def test_a_question_can_become_a_table_in_the_script():
    i = Interpreter()
    i.run('t = table("t", {"x": {1, 2}})\nd = t.column_statistics()\nd.sort_rows("mean")')
    assert i.workspace.log[1:] == ["d = t.column_statistics()", 'd.sort_rows("mean")']


@pytest.mark.parametrize("script, line, message", [
    ("x = 1\nprint(y)", 2, 'Nothing is called "y"'), ("lenght = 1\nprint(lenghth)", 2, 'Did you mean "lenght"'), ("x = = 1", 1, "Expected a value"),
    ("if 1\nprint(1)\nend end", 3, "end of the line"), ("end", 1, "new step"), ("If 1", 1, "small letters"), ("x = 1; y = 2", 1, "own line"),
    ('t.select_rows("x > 1")', 1, "without quotes: x > 1"), ('t.add_column("z", formula: "x")', 1, "without quotes: x"), ('t.sort_rows(formula(x))', 1, "can't be a formula"),
    ("t.select_rows({x > 1})", 1, "written without { }"), ("\nt.set_formula('x', {x / 2})", 2, "written without { }"), ("t.select_rows({[x] > 1})", 1, "written without { }"),
    ("x = [1, 2]", 1, "Lists go in { }"), ('t.sort_rows(["x"])', 1, "Lists go in { }"), ("limit = 1\nt.select_rows(x > limit)", 2, 'no column called "limit"'),
    ("t.select_rows(\n\n  x > )", 1, "at the end of the formula"), ("function formula(x)\nend", 1, "already a function"), ("}", 1, "Expected a value"),
    ("t.sort_rows", 1, "needs brackets"), ("t.srot_rows()", 1, 'Did you mean "sort_rows"'), ('t.sort_rows("x", down: true)', 1, "no setting called"),
    ("t.row_count()", 1, "without brackets"), ("sort_rows()", 1, "table command"), ("sqroot(2)", 1, "no function called"), ("x = 5\nx.sort_rows()", 2, "needs a table"),
    ("t.sort_rows()", 1, "missing a required"), ("t[1]", 1, "column_values"), ("{1, 2}[0]", 1, "no item 0"), ("{1, 2}[1.5]", 1, "whole number"),
    ('{"a": 1}["b"]', 1, "nothing called"), ("if missing\nend", 1, "neither true nor false"), ("for i in 5\nend", 1, "1 to 5" if False else "for needs a list"),
    ("{1, 2} + {1, 2, 3}", 1, "different sizes"), ('{1, "a"} * 2', 1, "mixes text"), ('"a" + "b"', 1, "join_text"), ("x = missing\nx = x = missing", 2, "Nothing equals missing"),
    ("function mean(x)\nend", 1, "already a function"), ("function f(x)\nreturn x\nend\nf()", 4, 'needs a value for "x"'), ("function f()\nreturn f()\nend\nf()", 2, "too many times"),
    ("return 1", 1, "inside a function"), ("t.fill_cells(\"x\", 1)", 1, "Select some rows"), ("print(1) print(2)", 1, "end of the line"), ("5 = x", 1, "must be a name"),
    ("$x = 1", 1, "only used inside"), ("row()", 1, "inside a formula"), ("round(1, 2, 3)", 1, "given 3 values"), ("t.sort_rows(by: \"x\", \"y\")", 1, "named setting")])
def test_mistakes_give_the_line_and_the_reason(script, line, message):
    t = fly.table("t", {"x": [1, 2]})
    with pytest.raises(ScriptError, match=message) as e:
        run(script, t=t)
    assert e.value.line == line


@pytest.mark.parametrize("script", ["if 1", "for i in {1}\nprint(i)", "x = {1,\n2", 'x = "abc', "t.select_rows(x >", "t.select_rows(", 't.add_column("y", formula: if(x > 1,\n2', "f = formula(x", "x =", "function f(", "try\nx = 1", "x = 1 +"])
def test_unfinished_scripts_are_recognised(script):
    with pytest.raises(Incomplete):
        parse(script)


def test_a_failed_command_in_a_script_changes_nothing():
    t = fly.table("t", {"x": [1, 2]})
    with pytest.raises(StatError):
        run('t.set_cells(1, "x", {{5}, {"bad"}})', t=t)
    assert t.column_values("x") == [1, 2]


def test_run_script(tmp_path):
    (tmp_path / "a.fly").write_text('x = 5\nprint("in a")')
    (tmp_path / "b.fly").write_text("\nz = nope")
    (tmp_path / "c.fly").write_text(f'run_script("{(tmp_path / "c.fly").as_posix()}")')
    assert run(f'run_script("{(tmp_path / "a.fly").as_posix()}")\nprint(x)') == "in a\n5"
    with pytest.raises(StatError, match="b.fly, line 2: Nothing"):
        run(f'run_script("{(tmp_path / "b.fly").as_posix()}")')
    with pytest.raises(StatError, match="running already"):
        run(f'run_script("{(tmp_path / "c.fly").as_posix()}")')


def test_save_script(tmp_path):
    path = (tmp_path / "s.fly").as_posix()
    run(f't = table("t", {{"x": {{1, 2}}}})\nt.sort_rows("x")\nsave_script("{path}")')
    assert open(path).read() == 't = table("t", {"x": {1, 2}})\nt.sort_rows("x")\n'


def test_help():
    assert "sort_rows" in run("help()") and "descending" in run('help("sort_rows")') and "Square root" in run('help("sqrt")')
    assert "missing" in run('help("open")') and "one line" in run('help("print")')
    with pytest.raises(StatError, match='Did you mean "sort_rows"'):
        run('help("sort_row")')


def test_empty_text_is_text():
    shown = []
    language.Interpreter(write=shown.append).run('print(join_text("", "a"))\nprint(join_text({"", "b"}, "a"))\nprint("" = "")')
    assert shown == ["a", '{"a", "ba"}', "1"]


def test_a_mistake_in_fly_stops_the_script_with_its_line(monkeypatch):
    def broken(*args):
        raise ValueError("oh")
    monkeypatch.setattr(language, "_calculate", broken)
    with pytest.raises(StatError, match=r"Line 2: Something went wrong inside Fly \(ValueError\)"):
        language.Interpreter().run("x = 1\nsqrt(4)")
