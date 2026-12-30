import re
import xml.etree.ElementTree as ET

import pytest

import fly
from fly.commands import code
from fly.language import Interpreter
from fly.report import OutputColumn, OutputTable, markdown_to_html, safe


@pytest.fixture
def run():
    shown = []
    interpreter = Interpreter(write=shown.append)
    interpreter.shown = shown
    interpreter.run(f"penguins = open({code(fly.sample())})")
    return interpreter


def test_output_tables():
    t = OutputTable("Results", (OutputColumn("name", "text"), OutputColumn("p_value", "p_value"), OutputColumn("lower", "number", "lower 95%")),
                    (("a|b", .00001, 1 / 3), ("c", None, float("nan")), ("d", .5, -1234567.0)))
    assert t.text() == "Results\nname  p value   lower 95%\na|b   <0.0001    0.333333\nc\nd      0.5000  -1,234,567"
    assert t.markdown().splitlines()[2:5] == ["| name | p value | lower 95% |", "| --- | ---: | ---: |", "| a\\|b | \\<0.0001 | 0.333333 |"]
    assert '<td class="n">&lt;0.0001</td>' in t.html() and t.describe()["rows"][1] == ["c", None, None]
    with pytest.raises(ValueError):
        OutputTable("", (OutputColumn("x"),), ((1, 2),))


@pytest.mark.parametrize("value, text", [(5165.998, "5166.00"), (4050.0, "4050"), (2.5, "2.5"), (0, "0"), (12345.678, "12,345.7"), (1e-7, "1e-07"), (999999.9, "1,000,000"),
                                         (-0.05, "-0.05"), (1e12, "1e+12")])
def test_numbers_say_when_they_are_rounded(value, text):
    assert OutputColumn("x").show(value) == text


@pytest.mark.parametrize("text, answer", [("body_mass_g", "body_mass_g"), ("_x_ *y*", "\\_x\\_ \\*y\\*"), ("- a", "\\- a"), ("1. a", "1\\. a"), ("-5", "-5"),
                                          ("a\nb", "a b"), ("[x](y)", "\\[x\\](y)")])
def test_markdown_shows_text_as_it_is(text, answer):
    assert safe(text) == answer


def test_markdown_that_people_write():
    made = markdown_to_html("## Aim\nFind **big** and *fast* `x<y`\nones.\n\n- one\n- two\n  more\n\n<script>1</script>")
    assert made == ("<h2>Aim</h2><p>Find <strong>big</strong> and <em>fast</em> <code>x&lt;y</code> ones.</p><ul><li>one</li><li>two more</li></ul>"
                    "<p>&lt;script&gt;1&lt;/script&gt;</p>")


def test_a_report_put_together(run, tmp_path):
    path = tmp_path / "my report.md"
    run.run(f'''r = report("Penguins")
r.add("Some **words**.")
r.add(penguins.two_variable_analysis("body_mass_g", x: "flipper_length_mm"))
r.add(penguins.graph("sex"))
r.add(penguins.summarize("body_mass_g", by: "species"))
r.save("{path.as_posix()}")
print(r)''')
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Penguins\n\nSome **words**.\n\n## Two variable analysis of penguins\n\n### body_mass_g by flipper_length_mm\n")
    pictures = re.findall(r"!\[.*?\]\(<(.*?)>\)", text)
    assert pictures == [f"my report_pictures/graph_{i}.svg" for i in (1, 2, 3)]
    for p in pictures:
        ET.parse(tmp_path / p)
    assert "| Gentoo | 124 | 123 |" in text
    assert "Estimates\nfit   term" in run.shown[-1]


def test_the_script_makes_the_report_again(run, tmp_path):
    first, again = tmp_path / "a.html", tmp_path / "b.html"
    run.run(f'''r = report("Penguins")
penguins.exclude_rows(sex = "male")
r.add(penguins.one_variable_analysis({{"body_mass_g", "sex"}}, test_mean: 4000))
r.add(penguins.summarize("body_mass_g", by: "species"))
r.save("{first.as_posix()}")''')
    script = run.workspace.script
    assert 'r = report("Penguins")\n' in script and "r.add(penguins.one_variable_analysis" in script
    Interpreter().run(script.replace("a.html", "b.html"))
    assert first.read_text(encoding="utf-8") == again.read_text(encoding="utf-8")


def test_a_report_keeps_what_it_held(penguins, tmp_path):
    a = penguins.two_variable_analysis("body_mass_g", "species")
    before = a.html()
    penguins.exclude_rows('species = "Gentoo"').delete_columns("sex")
    assert a.html() == before and penguins.two_variable_analysis("body_mass_g", "species").html() != before
    a.save(tmp_path / "a.md")
    assert penguins._log[-2].startswith('# "penguins" changed') and penguins._log[-1].endswith('a.md")')
    assert a.output_table("Means").origin is None  # running the analysis again would give another table


def test_results_for_further_work(run):
    run.run('''a = penguins.two_variable_analysis({"body_mass_g", "bill_length_mm"}, x: "sex")
found = a.output_table("Differences between means")
print(found.column_values("section"), found.column_values("p_value")[1] < 0.0001)''')
    assert run.shown == ['{"body_mass_g by sex", "bill_length_mm by sex"} 1']
    again = Interpreter()
    again.run(run.workspace.script)
    assert again.workspace.tables[-1].column_values("p_value") == run.workspace.tables[-1].column_values("p_value")


@pytest.mark.parametrize("script, message", [
    ('report("")', "needs a title"), ('report("a").add(5)', "can hold text"), ('report("a").add(" ")', "no text"), ('report("a").save("x.pdf")', "end in .md or .html"),
    ('report("a").output_table("x")', "has no tables"), ('penguins.one_variable_analysis("sex").output_table("Frequency")', 'Did you mean "Frequencies"'),
    ('report("a").svae("x")', 'no command called "svae" for a report. Did you mean "save"'),
    ('report("a") + 1', "Can't calculate with a report"), ('report("a").save("/no/such/place/x.md")', "Can't save")])
def test_mistakes(run, script, message):
    with pytest.raises(fly.StatError, match=re.escape(message)):
        run.run(script)


def test_python(penguins, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    r = fly.report("From Python")
    assert r.add("x").add(penguins.graph("sex")).show() is r and opened[0].endswith(".html")
    with pytest.raises(fly.StatError, match="added to itself"):
        r.add(r)
    big = fly.table("big", {"x": list(range(1001))})
    with pytest.raises(fly.StatError, match="1,001 rows"):
        r.add(big)
    assert [p["kind"] for p in r.describe()["parts"]] == ["text", "graph"]


def test_pictures_do_not_share_names(penguins):
    page = penguins.one_variable_analysis(["body_mass_g", "year"]).html()
    names = re.findall(r'<clipPath id="(.*?)"', page)
    assert len(names) == 4 == len(set(names)) and all(f"url(#{n})" in page for n in names)


def test_help(run):
    run.run('help("output_table")')
    assert run.shown[0].startswith("report.output_table(title)")
