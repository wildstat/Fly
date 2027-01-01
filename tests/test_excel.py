"""Opening Excel files. Most are written by openpyxl, so that Fly's reading is checked against another program's writing."""

import datetime as dt
import zipfile
from urllib.parse import quote

import openpyxl
import pytest

import fly
from fly import StatError, excel, language

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@pytest.fixture
def book(tmp_path):
    """Writes sheets, each a list of rows, and gives the file's path. change(workbook) can do more to them."""
    def write(change=None, **sheets):
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for name, rows in sheets.items():
            ws = wb.create_sheet(name)
            for row in rows:
                ws.append(row)
        if change:
            change(wb)
        wb.save(tmp_path / "study.xlsx")
        return tmp_path / "study.xlsx"
    return write


@pytest.fixture
def raw(tmp_path):
    """Writes a file from the XML of its one sheet, for what openpyxl can't or won't write."""
    def write(rows, strings=(), head="", after="", styles="", name="raw.xlsx", workbook="", **parts):
        kinds = [("sheet1", "worksheet", "worksheets/sheet1.xml"), ("strings", "sharedStrings", "sharedStrings.xml"), ("styles", "styles", "/xl/styles.xml")]
        files = {
            "_rels/.rels": f'<Relationships><Relationship Id="a" Type="{LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
            "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{LINKS}">{workbook}<sheets><sheet name="Data" sheetId="1" r:id="sheet1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": "<Relationships>" + "".join(f'<Relationship Id="{i}" Type="{LINKS}/{k}" Target="{t}"/>' for i, k, t in kinds) + "</Relationships>",
            "xl/worksheets/sheet1.xml": f'{head}<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData>{after}</worksheet>',
            "xl/sharedStrings.xml": f'<sst xmlns="{MAIN}">{"".join(f"<si>{s}</si>" for s in strings)}</sst>',
            "xl/styles.xml": f'<styleSheet xmlns="{MAIN}">{styles}</styleSheet>', **parts}
        with zipfile.ZipFile(tmp_path / name, "w", zipfile.ZIP_DEFLATED) as z:
            for part, words in files.items():
                if words is not None:
                    z.writestr(part, words)
        return tmp_path / name
    return write


def values(t):
    return {c: t.column_values(c) for c in t.column_names}


def types(t):
    return [t.column_settings(c)["type"] for c in t.column_names]


def test_types_come_from_the_cells(book):
    t = fly.open(book(Visits=[["id", "dose", "seen", "at", "sex", "none"],
                              [1, 0.1, dt.date(2026, 1, 31), dt.datetime(2026, 1, 31, 13, 45, 10), "F", None],
                              [2, None, None, None, None, None],
                              [3, -2e300, dt.date(1900, 1, 1), dt.datetime(1999, 12, 31, 23, 59, 59), " M", "NA"]]))
    assert (t.name, t.notes, t.unsaved) == ("study", [], False)
    assert types(t) == ["number", "number", "date", "date", "text", "number"]
    assert values(t) == {"id": [1, 2, 3], "dose": [0.1, None, -2e300], "seen": [dt.datetime(2026, 1, 31), None, dt.datetime(1900, 1, 1)],
                         "at": [dt.datetime(2026, 1, 31, 13, 45, 10), None, dt.datetime(1999, 12, 31, 23, 59, 59)], "sex": ["F", None, " M"], "none": [None] * 3}


def test_choosing_the_sheet(book):
    path = book(First=[["a"], [1]], **{"Week 2": [["b"], [2]]}, Notes=[])
    t = fly.open(path)
    assert (t.name, values(t)) == ("study First", {"a": [1]})
    assert t.notes == ['"study.xlsx" has 3 sheets, and "First" was opened. To open another, open the file again and choose its sheet: "Week 2", "Notes".']
    for name in ("Week 2", "week 2"):
        t = fly.open(path, sheet=name)
        assert (t.name, values(t), t.notes) == ("study Week 2", {"b": [2]}, [])
    assert fly.open(path, sheet="Week 2", name="w").name == "w"
    assert fly.list_sheets(path) == ["First", "Week 2", "Notes"]
    for wanted, message in (("Week2", 'no sheet called "Week2". Did you mean "Week 2"'), ("Notes", "is empty"), (2, "by its name")):
        with pytest.raises(StatError, match=message):
            fly.open(path, sheet=wanted)


def test_hidden_sheets_are_not_the_usual_one(book):
    def hide(wb):
        wb["Lists"].sheet_state = "hidden"
        wb.active = 1
    path = book(hide, Lists=[["x"], [0]], Data=[["a"], [1]])
    assert values(fly.open(path)) == {"a": [1]} and fly.list_sheets(path) == ["Lists", "Data"]
    assert values(fly.open(path, sheet="Lists")) == {"x": [0]}


def test_only_excel_files_have_sheets(people, tmp_path):
    people.save(tmp_path / "x.csv")
    for work in (lambda p: fly.open(p, sheet="a"), fly.list_sheets):
        with pytest.raises(StatError, match="Only Excel files"):
            work(tmp_path / "x.csv")


def test_titles_and_empty_rows_and_columns(book):
    rows = [[], [None, "Trial of a drug"], [None, "Made in May"], [], [None, "a", None, "b"], [None, 1, None, 2], [], [None, 3, None, 4]]
    path = book(Data=rows)
    t = fly.open(path)
    assert values(t) == {"a": [1, 3], "b": [2, 4]}
    assert t.notes == ["Rows 2 to 3 were left out, because the column names seem to be in row 5. If they are not, open the file again and choose the first row."]
    for first in (4, 5, 5.0):
        t = fly.open(path, first_row=first)
        assert (values(t), t.notes) == ({"a": [1, 3], "b": [2, 4]}, [])
    assert fly.open(path, first_row=6).column_names == ["1", "2"]
    assert fly.open(path, first_row=6, header=False).column_values("Column 1") == [1, 3]
    assert fly.open(path, header=False).column_values("Column 1")[:3] == ["Trial of a drug", "Made in May", "a"]
    with pytest.raises(StatError, match="empty from row 9 on"):
        fly.open(path, first_row=9)
    for wrong in (0, 1.5, "b", True):
        with pytest.raises(StatError, match="The first row must be"):
            fly.open(path, first_row=wrong)


def test_one_column_has_no_titles(book):
    t = fly.open(book(Data=[["a"], [1], [2]]))
    assert values(t) == {"a": [1, 2]} and t.notes == []


def test_first_row_of_a_text_file(tmp_path):
    (tmp_path / "x.csv").write_text("Made in May\n\na;b\n1;2\n3;4;5\n")
    with pytest.raises(StatError, match="Line 5"):
        fly.open(tmp_path / "x.csv", first_row=3)
    (tmp_path / "x.csv").write_text("Made, in, May\r\na;b\r\n1;2\r\n")
    assert values(fly.open(tmp_path / "x.csv", first_row=2)) == {"a": [1], "b": [2]}
    with pytest.raises(StatError, match="empty"):
        fly.open(tmp_path / "x.csv", first_row=9)


def test_names_are_made_different(book):
    t = fly.open(book(Data=[["x", "x", None, 2026, dt.date(2026, 1, 1), "a\n b"], [1, 2, 3, 4, 5, 6]]))
    assert t.column_names == ["x", "x 2", "Column 3", "2026", "2026-01-01", "a b"]
    assert len(t.notes) == 2


def test_merged_cells(book):
    def merge(wb):
        ws = wb["Data"]
        for cells in ("A1:C1", "A3:A4", "B3:C3", "A5:A99"):
            ws.merge_cells(cells)
    path = book(merge, Data=[["Title"], ["group", "x", "y"], ["a", 1, None], [None, 2, 3], ["b", 4, 5], [None, 6, 7]])
    t = fly.open(path)
    assert values(t) == {"group": ["a", "a", "b", "b"], "x": [1, 2, 4, 6], "y": [None, 3, 5, 7]}
    assert t.notes[1:] == ["The value of a cell merged over several rows was put in each of them. The first is A3."]


def test_names_merged_over_two_rows(book):
    def merge(wb):
        wb["Data"].merge_cells("A1:A2")
        wb["Data"].merge_cells("B1:C1")
    path = book(merge, Data=[["id", "Length"], [None, "before", "after"], [1, 2, 3]])
    assert values(fly.open(path, first_row=2)) == {"id": [1], "before": [2], "after": [3]}


def test_formulas_give_their_saved_results(raw, book):
    t = fly.open(raw('<row><c t="inlineStr"><is><t>a</t></is></c><c t="inlineStr"><is><t>b</t></is></c></row>'
                     '<row><c><f>1+1</f><v>2</v></c><c t="str"><f>"x"</f><v>x</v></c></row>'
                     '<row><c><f>2+1</f><v>3</v></c><c t="str"><f>""</f><v></v></c></row>'))
    assert values(t) == {"a": [2, 3], "b": ["x", None]} and t.notes == []
    t = fly.open(book(Data=[["a", "b"], [1, "=A2*2"], [2, "=A3*2"]]))
    assert values(t) == {"a": [1, 2], "b": [None, None]}
    assert t.notes == ["2 cells have formulas without a saved result, so they are missing. The first is B2."]


def test_errors_are_missing(book):
    t = fly.open(book(Data=[["a", "b"], [1, "#N/A"], [2, 3], [None, "#DIV/0!"]]))
    assert values(t) == {"a": [1, 2, None], "b": [None, 3, None]}
    assert t.notes == ["2 cells hold errors, such as #N/A, so they are missing. The first is B2."]


def test_true_and_false_are_text_as_in_a_csv_file(book):
    assert values(fly.open(book(Data=[["a", "b"], [True, 1], [False, 2]])))["a"] == ["TRUE", "FALSE"]


def test_mixed_columns_stay_text(book):
    t = fly.open(book(Data=[["a", "b", "c"], [1, "<5", 1], [dt.date(2026, 1, 2), 2.5, "NA"], [None, None, "."]]))
    assert values(t) == {"a": ["1", "2026-01-02", None], "b": ["<5", "2.5", None], "c": [1, None, None]}
    assert t.notes == ['"a" was kept as text, because cell A2 holds a number and cell A3 holds a date.',
                       '"b" was kept as text, because cell B2 holds text and cell B3 holds a number.']
    assert fly.open(book(Data=[["a"], [1], [-99], ["x"]]), missing="x").column_values("a") == [1, -99, None]


def test_numbers_held_as_text_stay_text(book):
    t = fly.open(book(Data=[["n", "zip", "d"], ["10", "02134", "2026-01-02"], ["11", "10001", "2026-01-03"]]))
    assert types(t) == ["text"] * 3 and len(t.notes) == 3
    assert "Excel holds its numbers as text" in t.notes[0] and "start with 0" in t.notes[1] and "dates as text" in t.notes[2]
    t.set_column("n", type="number").set_column("d", type="date")
    assert t.column_values("n") == [10, 11] and t.column_values("d")[0] == dt.datetime(2026, 1, 2)


def styled(**formats):
    """Gives each column's values a number format."""
    def change(wb):
        ws = wb["Data"]
        for column, form in formats.items():
            for cell in ws[column][1:]:
                cell.number_format = form
    return change


def test_numbers_shown_with_zeros_in_front(book):
    t = fly.open(book(styled(A="00000", B="00000", C="0.00"), Data=[["zip", "big", "n"], [2134, 10001, 1], [10001, 20002, 2]]))
    assert values(t) == {"zip": ["02134", "10001"], "big": [10001, 20002], "n": [1, 2]}
    assert t.notes == ['"zip" was kept as text because some values start with 0, like a code.']


def test_times_are_hours(book):
    t = fly.open(book(styled(B="[h]:mm"), Data=[["start", "length", "mixed"], [dt.time(13, 30), 1.25, dt.time(8, 0, 5)], [dt.time(0, 6), 0.5, "late"]]))
    assert values(t) == {"start": [13.5, 0.1], "length": [30, 12], "mixed": ["8:00:05", "late"]}
    assert t.column_settings("start")["units"] == "hours"
    assert t.notes[:2] == ['"start" was read in hours, so 13:30 is 13.5.', '"length" was read in hours, so 30:00 is 30.']


@pytest.mark.parametrize("number, code, kind", [
    (14, None, excel.DATE), (22, None, excel.DATE), (20, None, excel.HOURS), (46, None, excel.HOURS), (2, None, excel.NUMBER), (44, None, excel.NUMBER),
    (170, "yyyy\\-mm\\-dd", excel.DATE), (170, "[$-409]d-mmm-yy;@", excel.DATE), (170, "mmmm", excel.DATE), (170, "mm:ss.0", excel.HOURS),
    (170, "[$-F400]h:mm:ss\\ AM/PM", excel.HOURS), (170, "[mm]:ss", excel.HOURS), (170, "General", excel.NUMBER), (170, '0.0" days"', excel.NUMBER),
    (170, '[Red]0.00;[Blue]-0.00', excel.NUMBER), (170, "0.00E+00", excel.NUMBER), (170, '_("$"* #,##0.00_)', excel.NUMBER), (170, "0\\d", excel.NUMBER),
    (170, "000", excel.CODE), (170, "", excel.NUMBER), (14, "0.0", excel.NUMBER)])
def test_formats(number, code, kind):
    assert excel._kind_of_format(number, code)[0] == kind


def dated(rows):
    return {"rows": '<row r="1"><c r="A1" t="inlineStr"><is><t>d</t></is></c></row>' + "".join(f'<row><c s="1"><v>{x}</v></c></row>' for x in rows),
            "styles": '<cellStyleXfs><xf numFmtId="0"/></cellStyleXfs><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs>'}


def test_the_days_that_excel_counts(raw):
    t = fly.open(raw(**dated([1, 59, 61, 44927.999999999, 2958465])))
    assert t.column_values("d") == [dt.datetime(1900, 1, 1), dt.datetime(1900, 2, 28), dt.datetime(1900, 3, 1), dt.datetime(2023, 1, 2), dt.datetime(9999, 12, 31)]
    t = fly.open(raw(**dated([0, -3, 2958466, 1e300, 1])))
    assert t.column_values("d") == [None] * 4 + [dt.datetime(1900, 1, 1)]
    assert t.notes == ["4 cells have dates before 1900 or after 9999, so they are missing. The first is A2."]
    t = fly.open(raw(**dated([0, 1]), workbook='<workbookPr date1904="1"/>'))
    assert t.column_values("d") == [dt.datetime(1904, 1, 1), dt.datetime(1904, 1, 2)]


def test_hidden_rows_are_read_and_mentioned(book):
    def hide(wb):
        wb["Data"].row_dimensions[3].hidden = True
    t = fly.open(book(hide, Data=[["a"], [1], [2], [3]]))
    assert t.column_values("a") == [1, 2, 3]
    assert t.notes == ["The sheet has 1 row that is hidden in Excel. Hidden rows were read too."]


def test_pieces_of_text(raw):
    strings = ["<t>a</t>", "<r><t>two </t></r><r><rPr/><t>parts</t></r><rPh><t>spoken</t></rPh>", "<t>x &amp; y_x000D_&#10;_x0041_</t>"]
    t = fly.open(raw('<row><c t="s"><v>0</v></c></row><row><c t="s"><v>1</v></c></row><row><c t="s"><v>2</v></c></row>', strings))
    assert values(t) == {"a": ["two parts", "x & y\nA"]}


def test_a_date_written_out(raw):
    t = fly.open(raw('<row><c t="str"><v>a</v></c></row><row><c t="d"><v>2026-01-31T10:00:00</v></c></row>'))
    assert t.column_values("a") == [dt.datetime(2026, 1, 31, 10)]


def test_macro_files_open_without_their_macros(raw):
    assert values(fly.open(raw('<row><c><v>1</v></c></row>', name="x.xlsm", **{"xl/vbaProject.bin": "anything"}), header=False)) == {"Column 1": [1]}


@pytest.mark.parametrize("name, data, message", [
    ("x.xlsx", b"", "damaged"), ("x.xlsx", b"PK\x03\x04 not a zip", "damaged"), ("x.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 and more", "password"),
    ("x.xls", b"\xd0\xcf\x11\xe0", "save it as an Excel Workbook"), ("x.xlsb", b"PK", "save it as an Excel Workbook")])
def test_files_that_cannot_be_read(tmp_path, name, data, message):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(StatError, match=message):
        fly.open(tmp_path / name)


def test_a_file_that_is_not_there(tmp_path):
    for work in (fly.open, fly.list_sheets):
        with pytest.raises(StatError, match="doesn't exist"):
            work(tmp_path / "x.xlsx")


@pytest.mark.parametrize("settings", [
    {"rows": '<row r="0"><c><v>1</v></c></row>'}, {"rows": '<row r="1048577"><c><v>1</v></c></row>'}, {"rows": '<row><c r="ZZZ1"><v>1</v></c></row>'},
    {"rows": '<row><c r="?1"><v>1</v></c></row>'}, {"rows": '<row><c t="s"><v>5</v></c></row>'}, {"rows": '<row><c t="s"><v>-1</v></c></row>', "strings": ["<t>a</t>"]},
    {"rows": "<row><c><v>one</v></c></row>"}, {"rows": "<row><c><v>1</v></c>"}, {"rows": "", "after": '<mergeCells><mergeCell ref="A0:B9"/></mergeCells>'},
    {"rows": "", "xl/workbook.xml": None}, {"rows": "", "xl/worksheets/sheet1.xml": None}, {"rows": "", "xl/workbook.xml": "<workbook/>"}])
def test_damaged_parts(raw, settings):
    with pytest.raises(StatError, match="damaged"):
        fly.open(raw(**settings))


def test_entities_are_refused(raw):
    """XML can define names that stand for more names, and so grow without end, or stand for another file on the computer."""
    for entity in ('<!ENTITY a "aaaa">', '<!ENTITY a SYSTEM "file:///etc/passwd">'):
        with pytest.raises(StatError, match="damaged"):
            fly.open(raw('<row><c t="str"><v>&a;</v></c></row>', head=f"<!DOCTYPE worksheet [{entity}]>"))


def test_files_that_unpack_to_too_much(raw, monkeypatch):
    path = raw("<row><c><v>1</v></c></row>" + " " * 300_000)
    assert path.stat().st_size < 10_000
    monkeypatch.setattr(excel, "MOST_BYTES", 200_000)
    with pytest.raises(StatError, match="too large"):
        fly.open(path)


def test_a_few_cells_far_apart(raw, monkeypatch):
    rows = "".join(f'<row r="{r}"><c r="{c}{r}"><v>1</v></c></row>' for r, c in ((1, "A"), (2, "B"), (1048576, "XFD")))
    assert fly.open(raw(rows), header=False).row_count == 3  # what is empty takes no room
    monkeypatch.setattr(excel, "MOST_CELLS", 8)
    with pytest.raises(StatError, match="spread over 3 rows and 3 columns"):
        fly.open(raw(rows), header=False)


def test_a_merged_cell_over_the_whole_sheet(raw):
    merged = '<mergeCells><mergeCell ref="A1:XFD1048576"/></mergeCells>'
    assert fly.open(raw("<row><c><v>1</v></c></row><row/><row><c r='B3'><v>1</v></c></row>", after=merged), header=False).row_count == 3


def test_damaged_bytes_are_explained(book):
    """Whatever byte of a file is wrong, it is read or it is explained."""
    path = book(Data=[["a", "b"], [1, "x"], [dt.date(2026, 1, 1), 2]])
    good = path.read_bytes()
    for i in range(0, len(good), 7):
        path.write_bytes(good[:i] + bytes([good[i] ^ 0xFF]) + good[i + 1:])
        try:
            fly.open(path)
        except StatError:
            pass


def test_from_a_script(book, capsys):
    path = book(First=[["a"], [1]], Second=[["Title", None], ["b", "c"], [2, 3]])
    code = f'for name in list_sheets("{path.as_posix()}")\n  t = open("{path.as_posix()}", sheet: name)\n  print(t.name, t.column_names)\nend'
    fly.run(code)
    assert capsys.readouterr().out.splitlines() == ['study First {"a"}', 'study Second {"b", "c"}']
    run = language.Interpreter()
    run.run(f'open("{path.as_posix()}", sheet: "Second", first_row: 2)')
    assert run.workspace.script == f'study_second = open("{path.as_posix()}", sheet: "Second", first_row: 2)\n'


def test_from_the_web_api(api, book, tmp_path):
    path = str(book(First=[["a"], [1]], Second=[["b"], [2]]))
    (tmp_path / "~$study.xlsx").write_bytes(b"x")
    assert [f["name"] for f in api("files?folder=" + quote(str(tmp_path)))["files"]] == ["study.xlsx"]
    assert api("sheets?path=" + quote(path)) == {"sheets": ["First", "Second"], "first": "First"}
    assert api("open", {"path": path, "sheet": "Second"})["columns"][0]["name"] == "b"
    assert "Only Excel" in api("sheets?path=x.csv", expect=400)["error"]
    api("sheets", expect=400)
