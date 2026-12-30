import datetime as dt

import pytest
from conftest import contents

import fly
from fly import StatError


def read(tmp_path, text, name="data.csv", **settings):
    path = tmp_path / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return fly.open(path, **settings)


def test_types_are_decided_from_the_values(tmp_path):
    t = read(tmp_path, "n,t,d,big,zip,id,none\n1.5,a,2026-01-31,\"1,234\",02134,12345678901234567,\n-2e3,NA,,5,10001,1,\n")
    assert [t.column_settings(c)["type"] for c in t.column_names] == ["number", "text", "date", "number", "text", "text", "number"]
    assert t.column_values("n") == [1.5, -2000]
    assert t.column_values("t") == ["a", None]
    assert t.column_values("d") == [dt.datetime(2026, 1, 31), None]
    assert t.column_values("big") == [1234, 5]
    assert t.column_values("zip") == ["02134", "10001"]
    assert t.column_values("id")[0] == "12345678901234567"
    assert t.column_values("none") == [None, None]
    assert any("zip" in n for n in t.notes) and any("id" in n for n in t.notes)


@pytest.mark.parametrize("cells, first, noted", [
    (["01/02/2026", "03/04/2026"], dt.datetime(2026, 1, 2), True),
    (["01/02/2026", "13/04/2026"], dt.datetime(2026, 2, 1), True),
    (["01/02/2026", "04/13/2026"], dt.datetime(2026, 1, 2), True),
    (["05/05/2026"], dt.datetime(2026, 5, 5), False),
    (["2026-01-02 13:45"], dt.datetime(2026, 1, 2, 13, 45), False)])
def test_dates(tmp_path, cells, first, noted):
    t = read(tmp_path, "d\n" + "\n".join(cells))
    assert t.column_settings("d")["type"] == "date"
    assert t.column_values("d")[0] == first
    assert bool(t.notes) == noted


@pytest.mark.parametrize("text", ["a;b\n1;2\n", "a\tb\n1\t2\n", "a|b\n1|2\n", "\ufeffa,b\r\n1,2\r\n", "a,b\n\n1,2\n\n"])
def test_separators_and_line_ends(tmp_path, text):
    t = read(tmp_path, text)
    assert (t.column_names, t.column_values("a"), t.column_values("b")) == (["a", "b"], [1], [2])


def test_quotes_encodings_and_names(tmp_path):
    t = read(tmp_path, 'x,x,\n"a,b","say ""hi""",1\n')
    assert t.column_names == ["x", "x 2", "Column 3"]
    assert t.column_values("x") == ["a,b"] and t.column_values("x 2") == ['say "hi"']
    assert len(t.notes) == 2
    assert read(tmp_path, "n\ncafé\n".encode("cp1252")).column_values("n") == ["café"]
    assert read(tmp_path, "n\ncafé\n".encode("utf-16")).column_values("n") == ["café"]


def test_one_column_keeps_blank_lines_as_missing(tmp_path):
    assert read(tmp_path, "x\n1\n\n3\n").column_values("x") == [1, None, 3]


def test_header_and_missing_settings(tmp_path):
    t = read(tmp_path, "1,NA\n2,-99\n", header=False, missing=["-99"])
    assert t.column_names == ["Column 1", "Column 2"]
    assert t.column_values("Column 2") == ["NA", None]


@pytest.mark.parametrize("text, name, message", [
    ("a,b\n1,2,3\n", "x.csv", "Line 2"), ("", "x.csv", "empty"), ("a", "x.xlsx", "Fly opens"), ("{}", "x.flytable", "damaged"),
    ('{"fly_table": 99}', "x.flytable", "newer version")])
def test_bad_files_are_explained(tmp_path, text, name, message):
    with pytest.raises(StatError, match=message):
        read(tmp_path, text, name)


def test_missing_file():
    with pytest.raises(StatError, match="doesn't exist"):
        fly.open("no-such-file.csv")


def full_table():
    t = fly.table("Full, table", {"a b": [0.1, None, 1e300, 5e-324], "t": ["x", None, 'q"uo,te\nline', "é"],
                                  "d": [dt.date(2026, 1, 31), None, dt.datetime(1899, 12, 31, 23, 59, 59), dt.date(9999, 1, 1)]})
    t.add_column("twice", formula="[a b] * 2")
    t.set_column("a b", units="mm", description="A note", decimals=2)
    t.set_column("t", measure="ordinal", order=["é", "x"])
    t.exclude_rows("2, 4")
    return t


def test_native_file_keeps_everything(tmp_path):
    t = full_table()
    assert t.unsaved
    t.save(tmp_path / "x.flytable")
    assert not t.unsaved
    assert contents(fly.open(tmp_path / "x.flytable")) == contents(t)
    t.add_rows()
    assert t.unsaved


@pytest.mark.parametrize("kind", ["csv", "tsv"])
def test_text_file_keeps_every_value(tmp_path, kind):
    t = full_table()
    t.save(tmp_path / f"x.{kind}")
    again = fly.open(tmp_path / f"x.{kind}")
    assert [again.column_values(c) for c in again.column_names] == [t.column_values(c) for c in t.column_names]


def test_one_text_column_with_missing_survives(tmp_path):
    t = fly.table("x", {"x": ["a", None, 'b"c']})
    t.save(tmp_path / "x.csv")
    assert fly.open(tmp_path / "x.csv").column_values("x") == ["a", None, 'b"c']


def test_empty_tables_survive(tmp_path):
    for t in (fly.table("none"), fly.table("no rows", {"a": []}), fly.table("no columns").add_rows(3)):
        t.save(tmp_path / "e.flytable")
        assert contents(fly.open(tmp_path / "e.flytable")) == contents(t)


def test_save_problems(tmp_path, people):
    with pytest.raises(StatError, match="End the name"):
        people.save(tmp_path / "x.doc")
    with pytest.raises(StatError, match="Can't save"):
        people.save(tmp_path / "nowhere" / "x.csv")
    assert list(tmp_path.iterdir()) == []


def test_unsaved_means_something_would_be_lost(tmp_path, penguins):
    assert not penguins.unsaved
    assert not penguins.select_rows("1").unsaved
    assert penguins.exclude_rows("1").unsaved
    penguins.save(tmp_path / "p.csv")
    assert penguins.unsaved  # a .csv file can't hold the exclusion
    assert not penguins.undo().unsaved


@pytest.mark.parametrize("text, expected", [
    ("a;b\n1,5;2,25\n-3,0;4\n", [[1.5, -3], [2.25, 4]]),
    ("a;b\n1,234;1,5\n", [[1.234], [1.5]]),                 # b settles a
    ("a;b\n1.234;1,5\n", [[1234], [1.5]]),
    ("a;b\n1.234,5;1.234.567\n", [[1234.5], [1234567]]),
    ('a,b\n"1,5",2\n', [[1.5], [2]]),
    ("a\tb\n0,125\t3\n", [[0.125], [3]]),                   # thousands never start with 0
    ("x\n1,5\n2,5\n", [[1.5, 2.5]])])                      # one column
def test_decimal_commas(tmp_path, text, expected):
    t = read(tmp_path, text)
    assert [t.column_values(c) for c in t.column_names] == expected
    assert any("decimal comma" in n for n in t.notes)


def test_decimal_commas_without_a_header(tmp_path):
    t = read(tmp_path, "1,5;2,5;3,5\n4,5;5,5;6,5\n", header=False)
    assert [t.column_values(c) for c in t.column_names] == [[1.5, 4.5], [2.5, 5.5], [3.5, 6.5]]
    assert read(tmp_path, "1,5\n2,5\n", header=False, decimal_mark=",").column_values("Column 1") == [1.5, 2.5]


def test_numbers_that_could_be_read_two_ways_stay_text(tmp_path):
    t = read(tmp_path, 'n,m\n"1,234",5\n,6\n')
    assert t.column_values("n") == ["1,234", None] and t.column_values("m") == [5, 6]
    assert t.notes == ['"n" was kept as text, because 1,234 could be 1234 or 1.234. To read it as numbers, '
                       'open the file again and choose a point or a comma as the decimal mark.']
    for text, value in (("a;b\n1,234;x\n", "1,234"), ("a;b\n1.234;x\n", "1.234"), ('a,b,c\n"1,234","1,5",1.5\n', "1,234")):
        t = read(tmp_path, text)
        assert t.column_values("a") == [value] and any("kept as text, because 1" in n for n in t.notes)
    for mark, value in ((".", 1234), (",", 1.234)):
        t = read(tmp_path, "a;b\n1,234;x\n", decimal_mark=mark)
        assert t.column_values("a") == [value] and t.notes == []
    for settled in ('n,m\n"1,234",5.5\n', 'n,m\n"1,234,567",5\n', "n,m\n1.234,5\n", "n,m\n1,2\n3,4\n"):
        assert read(tmp_path, settled).notes == []


def test_choosing_the_decimal_mark(tmp_path):
    text = 'n,m\n"1,234",5.5\n'
    t = read(tmp_path, text, decimal_mark=",")
    assert t.column_values("n") == [1.234] and t.column_values("m") == ["5.5"]
    assert len(t.notes) == 1 and '"m" was kept as text' in t.notes[0]
    assert read(tmp_path, "a;b\n1,234;2\n", decimal_mark=".").column_values("a") == [1234]
    with pytest.raises(StatError, match="decimal mark"):
        read(tmp_path, text, decimal_mark="comma")


def test_text_with_commas_stays_text(tmp_path):
    t = read(tmp_path, 'a;b\nSmith, J;1,5\nLee, K;1,2 and 3\n')
    assert t.column_values("a") == ["Smith, J", "Lee, K"] and t.column_values("b") == ["1,5", "1,2 and 3"]
