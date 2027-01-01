"""Drives the real window in a real browser."""

import os
import re
import shutil
import sys
from urllib.parse import parse_qs, urlparse

import pytest

import fly
from fly import llm_keys
from fly.commands import COMMANDS

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect
COMMAND = "Meta" if sys.platform == "darwin" else "Control"


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        path = os.environ.get("FLY_TEST_BROWSER") or shutil.which("google-chrome")
        try:
            b = p.chromium.launch(executable_path=path)
        except playwright.Error as e:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"No browser: {e}")
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["clipboard-read", "clipboard-write"])
    page = context.new_page()
    page.set_default_timeout(5000)
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.goto(f"http://127.0.0.1:{server.server_address[1]}/#test-token")
    expect(page.locator("#toolbar button").first).to_be_visible()
    yield page
    context.close()
    assert problems == []


@pytest.fixture
def penguins(page, server):
    page.get_by_text("Open the sample data").click()
    expect(cell(page, 1, 0)).to_have_text("Adelie")
    return server.session.workspace.tables[0]


def pick(page, name):
    """The line for a folder or file in the tree of the Open panel."""
    return page.locator(".tree").get_by_role("treeitem", name=name, exact=True).locator("> .item")


def cell(page, row, col):
    return page.locator(f'.cell[data-row="{row}"][data-col="{col}"]')


def press(page, name, inside="body"):
    page.locator(inside).get_by_role("button", name=name, exact=True).click()


def head(page, name):
    return page.locator(".head", has=page.get_by_text(name, exact=True))


def logged(page, line):
    expect(page.locator("#script")).to_contain_text(line)


def test_every_command_can_be_reached():
    gui = os.path.join(os.path.dirname(fly.__file__), "gui")
    source = "".join(open(os.path.join(gui, name), encoding="utf-8").read() for name in ("app.js", "analysis.js", "model.js"))
    # The table itself shows column_values, and the panel shows column_settings.
    missing = [c for c in COMMANDS if not re.search(rf'["\']{c}["\']', source)]
    assert missing == ["column_values", "column_settings"]


def test_no_menus_or_dropdowns(page, penguins):
    for name in ("Open", "Save", "Rename", "Add rows", "Sort", "Add column", "Subset", "Summarize", "Stack", "Split"):
        press(page, name, "#toolbar" if name in ("Open", "Save") else "#operations")
        expect(page.locator("#panel h2").first).to_be_visible()
        assert page.locator("select, menu, details, [role=menu], [aria-haspopup]").count() == 0
    for button in page.locator("#toolbar button, #operations button").all():
        assert button.is_visible()


# What each view shows, and the height that may go to the buttons above it in a window of 1440 by 900
VIEWS = {"Data table": (["#operations", "#chooser", "#grid", "#panel"], 130), "GraphIt": (["#chooser", "#graphit"], 75),
         "One variable": (["#analysis"], 40), "Two variables": (["#analysis"], 40),
         "Linear model": (["#analysis"], 40), "Design experiment": (["#design"], 40), "Evaluate design": (["#analysis"], 40)}


def test_each_view_shows_only_its_own_controls(page, penguins):
    parts = sorted({part for shown, _ in VIEWS.values() for part in shown})
    for view, (shown, height) in VIEWS.items():
        press(page, view, "#toolbar")
        assert [x for x in parts if page.locator(x).is_visible()] == sorted(shown), view
        assert page.locator("main").bounding_box()["y"] <= height, view
        names = page.locator("#toolbar button").evaluate_all("all => all.map(b => b.textContent)")
        assert names == ["Open", "Save", "Data table", "GraphIt", "One variable", "Two variables", "Linear model", "Design experiment", "Evaluate design", "LLM", "Undo", "Redo", "Quit"]
        for part in ("#toolbar", "#tables", "#counts", "#script", "#commands"):
            expect(page.locator(part)).to_be_visible()


def test_controls_can_be_reached_in_a_small_window(page, penguins):
    page.set_viewport_size({"width": 1024, "height": 640})
    for view, parts in (("Data table", "#toolbar, #operations, #chooser"), ("GraphIt", "#toolbar, #chooser, #graph-columns, #graph-settings, #graph-save"),
                        ("Two variables", "#toolbar, #analysis-columns, #analysis-settings, #report-save"),
                        ("Linear model", "#toolbar, #analysis-columns, #analysis-settings, #report-save"),
                        ("Design experiment", "#toolbar, #design-side, #design-save"),
                        ("Evaluate design", "#toolbar, #analysis-columns, #analysis-settings, #report-save")):
        press(page, view, "#toolbar")
        for button in page.locator(parts).locator("button").all():
            button.scroll_into_view_if_needed()
            box = button.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= 1024 and box["y"] >= 0 and box["y"] + box["height"] <= 640
        assert page.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]") == [1024, 640]


def test_short_labels_have_full_names(page, penguins):
    """Add and Delete are under both Rows and Columns, so each says which to a screen reader and when pointed at."""
    named = page.locator("#operations button").evaluate_all("all => all.filter(b => b.title).map(b => [b.textContent, b.title, b.getAttribute('aria-label')])")
    assert [x[:2] for x in named] == [["Add", "Add rows"], ["Delete", "Delete rows"], ["Add", "Add column"], ["Delete", "Delete column"], ["New", "New table"]]
    assert all(title == label for _, title, label in named)


def test_select_and_exclude(page, penguins):
    page.fill("#condition", "body_mass_g > 6000")
    page.keyboard.press("Enter")
    expect(page.locator("#counts")).to_have_text("344 rows, 2 selected, 0 excluded")
    press(page, "Exclude", "#operations")
    expect(page.locator("#counts")).to_have_text("344 rows, 2 selected, 2 excluded")
    press(page, "Undo", "#toolbar")
    press(page, "Select none")
    page.locator('.num[data-row="3"]').click()
    expect(cell(page, 3, 0)).to_have_class(re.compile("picked"))
    page.locator('.num[data-row="6"]').click(modifiers=["Shift"])
    expect(page.locator("#counts")).to_contain_text("4 selected")
    page.locator('.num[data-row="4"]').click(modifiers=[COMMAND])
    expect(page.locator("#counts")).to_contain_text("3 selected")
    press(page, "Invert")
    expect(page.locator("#counts")).to_contain_text("341 selected")
    page.fill("#condition", "body_mas > 1")
    press(page, "Select")
    expect(page.locator("#message")).to_contain_text('Did you mean "body_mass_g"')


def test_drag_over_row_numbers(page, penguins):
    page.locator('.num[data-row="2"]').hover()
    page.mouse.down()
    page.locator('.num[data-row="8"]').hover()
    page.mouse.up()
    expect(page.locator("#counts")).to_contain_text("7 selected")
    assert penguins.selected_rows == list(range(2, 9))


def test_typing_in_cells(page, penguins):
    cell(page, 1, 2).click()
    page.keyboard.type("40.5")
    page.keyboard.press("Enter")
    expect(cell(page, 1, 2)).to_have_text("40.5")
    expect(cell(page, 2, 2)).to_have_class(re.compile("here"))
    page.keyboard.type("abc")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_contain_text("is not a number")
    page.keyboard.press("Escape")
    expect(cell(page, 2, 2)).to_have_text("39.5")
    page.keyboard.press("Delete")
    expect(cell(page, 2, 2)).to_have_text("")
    page.keyboard.press(f"{COMMAND}+z")
    expect(cell(page, 2, 2)).to_have_text("39.5")
    cell(page, 1, 0).dblclick()
    page.locator(".edit").fill("Other")
    cell(page, 5, 1).click()
    expect(cell(page, 1, 0)).to_have_text("Other")
    assert penguins.column_values("bill_length_mm")[0] == 40.5


def test_copy_and_paste_make_a_table(page, server):
    press(page, "New table", "#operations")
    cell(page, 1, 0).click()
    page.evaluate("navigator.clipboard.writeText('Ana\\t34\\t2026-01-31\\nBen\\t\\t2026-02-01\\n')")
    page.keyboard.press(f"{COMMAND}+v")
    expect(cell(page, 2, 0)).to_have_text("Ben")
    t = server.session.workspace.tables[0]
    assert [t.column_settings(c)["type"] for c in t.column_names] == ["text", "number", "date"]
    cell(page, 1, 0).click()
    cell(page, 2, 1).click(modifiers=["Shift"])
    page.keyboard.press(f"{COMMAND}+c")
    page.wait_for_function("navigator.clipboard.readText().then(t => t === 'Ana\\t34\\nBen\\t')")
    cell(page, 3, 0).click()
    press(page, "Paste", "#operations")
    expect(cell(page, 4, 0)).to_have_text("Ben")
    assert t.row_count == 4


def test_column_settings(page, penguins):
    head(page, "year").click()
    press(page, "ordinal", "#panel")
    logged(page, 'penguins.set_column("year", measure: "ordinal")')
    press(page, "2008", "#panel")
    logged(page, "penguins.select_rows(year = 2008)")
    page.locator("#panel").get_by_label("Units").fill("CE")
    press(page, "Set units", "#panel")
    expect(head(page, "year")).to_contain_text("ordinal, CE")
    page.locator("#panel").get_by_label("Column name").fill("Study year")
    press(page, "Rename", "#panel")
    expect(page.locator("#panel h2")).to_have_text("Study year")
    page.locator("#panel").get_by_label("Move 2009 earlier").click()
    logged(page, "order: {2007, 2009, 2008}")
    head(page, "sex").click()
    page.locator("#panel").get_by_label("New value for female").fill("F")
    press(page, "Replace values", "#panel")
    expect(cell(page, 2, 6)).to_have_text("F")
    press(page, "number", "#panel")
    press(page, "Make those values missing")
    logged(page, 'invalid: "missing"')
    press(page, "Move left", "#operations")
    logged(page, "move_column(")
    press(page, "Delete column", "#operations")
    expect(head(page, "sex")).to_have_count(0)


def test_formula_column(page, penguins):
    press(page, "Add column", "#operations")
    page.locator("#panel").get_by_label("Column name").fill("kg")
    press(page, "formula", "#panel")
    press(page, "round()", "#panel")
    press(page, "body_mass_g", "#panel")
    page.keyboard.type(" / 1000, 1")
    page.locator("#panel .do").get_by_role("button", name="Add column").click()
    expect(cell(page, 1, 8)).to_have_text("3.8")
    logged(page, 'penguins.add_column("kg", formula: round(body_mass_g / 1000, 1))')
    cell(page, 1, 8).click()
    page.keyboard.type("5")
    expect(page.locator("#message")).to_contain_text("worked out by a formula")
    press(page, "Remove formula", "#panel")
    logged(page, "remove_formula")


def test_new_tables(page, penguins, server):
    head(page, "body_mass_g").click()
    press(page, "Summarize", "#operations")
    page.locator("#panel .chips").nth(1).get_by_role("button", name="species").click()
    press(page, "Make table", "#panel")
    expect(page.locator("#tables [aria-pressed=true]")).to_contain_text("penguins summary")
    expect(cell(page, 3, 0)).to_have_text("Gentoo")
    press(page, "Join", "#operations")
    page.locator("#panel .chips").nth(1).get_by_role("button", name="species").click()
    press(page, "Make table", "#panel")
    expect(page.locator("#counts")).to_contain_text("344 rows")
    press(page, "Append", "#operations")
    press(page, "Make table", "#panel")
    expect(page.locator("#counts")).to_contain_text("688 rows")
    head(page, "species").click()
    press(page, "Sort", "#operations")
    press(page, "Largest first", "#panel")
    page.locator("#panel .do").get_by_role("button", name="Sort").click()
    expect(cell(page, 1, 0)).to_have_text("Gentoo")
    press(page, "Close penguins")
    expect(page.locator("#tables").get_by_role("button", name="Close penguins", exact=True)).to_have_count(0)
    assert len(server.session.workspace.tables) == 3


def test_fill_rename_and_add_rows(page, penguins):
    page.locator('.num[data-row="1"]').click()
    head(page, "island").click()
    press(page, "Fill", "#operations")
    page.locator("#panel").get_by_label("Value").fill("Nowhere")
    page.locator("#panel .do").get_by_role("button", name="Fill").click()
    expect(cell(page, 1, 1)).to_have_text("Nowhere")
    press(page, "Rename", "#operations")
    page.locator("#panel").get_by_label("Table name").fill("Birds")
    page.locator("#panel .do").get_by_role("button", name="Rename").click()
    expect(page.locator("#tables")).to_contain_text("Birds")
    press(page, "Add rows", "#operations")
    page.locator("#panel").get_by_label("How many").fill("6")
    page.locator("#panel .do").get_by_role("button", name="Add rows").click()
    expect(page.locator("#counts")).to_contain_text("350 rows")


def test_save_open_and_replace(page, penguins, tmp_path):
    for i in range(2):
        press(page, "Save", "#toolbar")
        page.locator("#panel").get_by_label("Folder", exact=True).fill(str(tmp_path))
        page.locator("#panel .do").get_by_role("button", name="Save").click()
        if i:
            expect(page.locator("#message")).to_contain_text("already a file")
            press(page, "Replace it")
        expect(page.locator("#message")).to_contain_text("Saved as")
    assert fly.open(tmp_path / "penguins.flytable").row_count == 344
    press(page, "Open", "#toolbar")
    page.locator("#panel").get_by_label("Folder", exact=True).fill(str(tmp_path))
    press(page, "Go", "#panel")
    pick(page, "penguins.flytable").dblclick()
    expect(page.locator("#tables")).to_contain_text("penguins 2")


def test_commands_and_window_share_the_tables(page, penguins):
    page.fill("#commands", "small = penguins.subset(body_mass_g < 3000)\nprint(small.row_count)")
    press(page, "Run")
    expect(page.locator("#output")).to_have_text("9")
    expect(page.locator("#tables")).to_contain_text("penguins subset")
    page.fill("#commands", "x = 1\nnope")
    press(page, "Run")
    expect(page.locator("#output")).to_contain_text("Line 2: Nothing is called")
    page.fill("#commands", "while true\nend")
    press(page, "Run")
    press(page, "Stop")
    expect(page.locator("#output")).to_contain_text("Stopped.")


def test_changes_from_other_programs_appear(page, penguins, api):
    api("tables/penguins/set_cells", {"row": 1, "column": "species", "values": "From outside"})
    expect(cell(page, 1, 0)).to_have_text("From outside")


def test_data_is_never_run_as_code(page, api):
    nasty = '<img src=x onerror="window.hacked=1">'
    api("tables", {"name": nasty, "columns": {nasty: [nasty]}})
    expect(cell(page, 1, 0)).to_have_text(nasty)
    head(page, nasty).click()
    expect(page.locator("#panel h2")).to_have_text(nasty)
    assert page.evaluate("window.hacked") is None


def test_long_tables_scroll_to_the_end(page, api):
    api("run", {"script": 'big = table("big", {"n": 1 to 1000000})'})
    expect(cell(page, 1, 0)).to_have_text("1")
    page.locator("#grid").evaluate("g => g.scrollTop = g.scrollHeight")
    expect(cell(page, 1_000_000, 0)).to_have_text("1000000")
    page.locator("#grid").evaluate("g => g.scrollTop = 0")
    expect(cell(page, 1, 0)).to_have_text("1")


def test_closing_warns_about_unsaved_changes(page, penguins):
    press(page, "Select all")
    press(page, "Exclude", "#operations")
    press(page, "Close penguins")
    expect(page.locator("#message")).to_contain_text("not saved")
    press(page, "Close without saving")
    expect(page.locator("#tables button")).to_have_count(0)


def test_bouncing_past_the_top_asks_for_nothing(page, penguins):
    refused = []
    page.on("response", lambda r: refused.append(r.url) if r.status >= 400 else None)
    # Safari gives a negative position while it bounces. Chrome never does, so pretend.
    page.locator("#grid").evaluate("""g => { Object.defineProperty(g, "scrollTop", { configurable: true, get: () => -300, set() {} });
        g.dispatchEvent(new Event("scroll")); }""")
    page.wait_for_timeout(300)
    expect(cell(page, 1, 0)).to_have_text("Adelie")
    expect(page.locator("#message")).to_be_hidden()
    assert refused == [] and page.locator('.num[data-row="0"]').count() == 0


def test_numbers_and_dates_are_never_cut_off(page, api):
    api("run", {"script": """t = table("t", {"d": {date("2026-12-28")}, "time": {date("2026-12-28 23:58:58")}, "n": {-1234567.123456789}})
t.add_column("later", formula: d)"""})
    expect(cell(page, 1, 3)).to_have_text("2026-12-28")
    for i in range(4):
        page.wait_for_function("e => e.scrollWidth <= e.clientWidth", arg=cell(page, 1, i).element_handle())
    api("tables/t/set_cells", {"row": 1, "column": "d", "values": "2026-12-28 23:58:58"})
    expect(cell(page, 1, 0)).to_have_text("2026-12-28 23:58:58")
    page.wait_for_function("""() => { const e = document.querySelector('.cell[data-row="1"][data-col="0"]'); return e.scrollWidth <= e.clientWidth; }""")


def test_choosing_the_decimal_mark(page, server, tmp_path):
    (tmp_path / "prices.csv").write_text('price,n\n"1,234",5\n')
    for i, (mark, shown) in enumerate([("Decide from the file", "1,234"), ("Comma: 1,5", "1.234")]):
        press(page, "Open", "#toolbar")
        page.locator("#panel").get_by_label("Folder", exact=True).fill(str(tmp_path))
        press(page, "Go", "#panel")
        press(page, mark, "#panel")
        pick(page, "prices.csv").dblclick()
        expect(page.locator("#tables")).to_contain_text(f"prices {i + 1}" if i else "prices")
        expect(cell(page, 1, 0)).to_have_text(shown)
        if mark.startswith("Decide"):
            expect(page.locator("#message")).to_contain_text("kept as text, because 1,234 could be 1234 or 1.234")
    logged(page, 'decimal_mark: ","')


def test_typing_a_number_that_could_be_read_two_ways(page, api, server):
    api("tables", {"name": "t", "columns": {"a": [1, 2], "b": [None, None]}})
    t = server.session.workspace.tables[0]
    cell(page, 1, 0).click()
    page.keyboard.type("1,5")
    page.keyboard.press("Enter")
    expect(cell(page, 1, 0)).to_have_text("1.5")
    page.keyboard.type("1,234")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_contain_text("could be 1234 or 1.234")
    assert t.column_values("a") == [1.5, 2]
    press(page, "Comma: 1,234 is 1.234", "#message")
    expect(cell(page, 2, 0)).to_have_text("1.234")
    expect(page.locator("#message")).to_be_hidden()
    expect(page.locator("input.edit")).to_have_count(0)
    logged(page, 't.set_cells(2, column: "a", values: "1,234", decimal_mark: ",")')


def test_pasting_numbers_that_could_be_read_two_ways(page, api, server):
    api("tables", {"name": "t", "columns": {"a": [None, None]}})
    t = server.session.workspace.tables[0]
    cell(page, 1, 0).click()
    page.evaluate("navigator.clipboard.writeText('1,234\\n5,678\\n')")
    page.keyboard.press(f"{COMMAND}+v")
    expect(page.locator("#message")).to_contain_text("kept as text, because 1,234 could be")
    assert t.column_values("a") == ["1,234", "5,678"]
    press(page, "Point: 1,234 is 1234", "#message")
    expect(cell(page, 1, 0)).to_have_text("1234")
    assert t.column_values("a") == [1234, 5678]
    page.keyboard.press(f"{COMMAND}+v")  # the column now holds numbers, so nothing changes until a mark is chosen
    expect(page.locator("#message")).to_contain_text("Choose a point or a comma")
    api("tables/t/set_cells", {"row": 2, "column": "a", "values": 7})
    expect(cell(page, 2, 0)).to_have_text("7")
    press(page, "Comma: 1,234 is 1.234", "#message")
    expect(page.locator("#message")).to_contain_text("The table has changed since")
    assert t.column_values("a") == [1234, 7]


def test_filling_with_a_number_that_could_be_read_two_ways(page, api, server):
    api("tables", {"name": "t", "columns": {"a": [1, 2]}})
    api("tables/t/select_rows", {"rows": "all"})
    expect(page.locator("#counts")).to_contain_text("2 selected")
    press(page, "Fill", "#operations")
    page.locator("#panel").get_by_label("Value", exact=True).fill("1,234")
    press(page, "Fill", "#panel")
    press(page, "Point: 1,234 is 1234", "#message")
    expect(cell(page, 2, 0)).to_have_text("1234")
    assert server.session.workspace.tables[0].column_values("a") == [1234, 1234]


def test_changing_unclear_text_to_numbers(page, api, server):
    api("tables", {"name": "t", "columns": {"a": ["1,234", "x"]}})
    t = server.session.workspace.tables[0]
    cell(page, 1, 0).click()
    press(page, "number", "#panel")
    press(page, "Comma: 1,234 is 1.234", "#message")
    expect(page.locator("#message")).to_contain_text("1 value in")
    assert t.column_values("a") == ["1,234", "x"]
    press(page, "Make those values missing", "#message")
    expect(cell(page, 1, 0)).to_have_text("1.234")
    assert t.column_values("a") == [1.234, None]


def test_replacing_with_a_number_that_could_be_read_two_ways(page, api, server):
    api("tables", {"name": "t", "columns": {"a": [1.5, 2]}})
    api("tables/t/set_column", {"column": "a", "measure": "nominal"})
    cell(page, 1, 0).click()
    page.get_by_label("New value for 1.5", exact=True).fill("1,234")
    press(page, "Replace values", "#panel")
    press(page, "Point: 1,234 is 1234", "#message")
    expect(cell(page, 1, 0)).to_have_text("1234")
    assert server.session.workspace.tables[0].column_values("a") == [1234, 2]


def test_notes_are_shown_for_files_opened_elsewhere(page, api, tmp_path):
    (tmp_path / "prices.csv").write_text("price;n\n1,5;5\n")
    api("open", {"path": str(tmp_path / "prices.csv")})
    expect(page.locator("#message")).to_contain_text("decimal comma")


def test_open_starts_in_the_last_folder(page, server, tmp_path):
    (tmp_path / "x.csv").write_text("a\n1\n")
    press(page, "Open", "#toolbar")
    page.locator("#panel").get_by_label("Folder", exact=True).fill(str(tmp_path))
    press(page, "Go", "#panel")
    pick(page, "x.csv").dblclick()
    expect(cell(page, 1, 0)).to_have_text("1")
    press(page, "Open", "#toolbar")
    expect(page.locator("#panel").get_by_label("Folder", exact=True)).to_have_value(str(tmp_path.resolve()))
    expect(page.locator("#panel").get_by_role("treeitem", name="x.csv")).to_be_visible()


@pytest.fixture
def folders(page, tmp_path):
    """The Open panel, showing a folder with folders in it."""
    top = tmp_path / "study"
    for name in ("trial one/week 1", "trial two", ".hidden"):
        (top / name).mkdir(parents=True)
    (top / "all.csv").write_text("a\n1\n")
    (top / "notes.pdf").write_text("")
    (top / "trial one/week 1/visits.csv").write_text("a\n7\n")
    (top / ".hidden/secret.csv").write_text("a\n3\n")
    press(page, "Open", "#toolbar")
    page.locator("#panel").get_by_label("Folder", exact=True).fill(str(top))
    press(page, "Go", "#panel")
    expect(pick(page, "study")).to_be_visible()
    return top.resolve()


def test_going_through_the_folder_tree(page, folders):
    where, button = page.locator("#panel").get_by_label("Folder", exact=True), page.locator("#panel .do .main")
    expect(where).to_have_value(str(folders))
    expect(pick(page, "all.csv")).to_be_visible()
    expect(page.locator(".tree")).not_to_contain_text("notes.pdf")
    expect(page.locator(".tree")).not_to_contain_text(".hidden")
    expect(button).to_be_disabled()
    pick(page, "trial one").click()
    expect(where).to_have_value(str(folders / "trial one"))
    pick(page, "week 1").click()
    pick(page, "visits.csv").click()
    expect(where).to_have_value(str(folders / "trial one" / "week 1"))
    expect(button).to_have_text("Open visits.csv")
    pick(page, "trial two").click()
    expect(page.locator(".tree")).to_contain_text("No folders, and no files that Fly can open.")
    expect(button).to_be_disabled()
    pick(page, "trial one").locator(".arrow").click()
    expect(pick(page, "week 1")).to_be_hidden()
    (folders / "trial one" / "new.csv").write_text("a\n9\n")
    pick(page, "trial one").locator(".arrow").click()
    pick(page, "new.csv").click()
    button.click()
    expect(cell(page, 1, 0)).to_have_text("9")


def test_the_folder_tree_on_the_keyboard(page, folders):
    pick(page, "study").click()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".tree :focus")).to_have_attribute("aria-label", "trial one")
    page.keyboard.press("ArrowRight")
    expect(pick(page, "week 1")).to_be_visible()
    page.keyboard.press("ArrowLeft")
    expect(pick(page, "week 1")).to_be_hidden()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    expect(page.locator("#panel .do .main")).to_have_text("Open all.csv")
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".tree :focus")).to_have_attribute("aria-label", "study")
    pick(page, "all.csv").click()
    page.keyboard.press("Enter")
    expect(cell(page, 1, 0)).to_have_text("1")


def test_the_folder_tree_shows_a_hidden_folder_asked_for(page, folders):
    page.locator("#panel").get_by_label("Folder", exact=True).fill(str(folders / ".hidden"))
    page.keyboard.press("Enter")
    expect(pick(page, "secret.csv")).to_be_visible()
    expect(pick(page, "trial one")).to_be_visible()


def test_a_folder_that_cannot_be_looked_in(page, folders):
    shutil.rmtree(folders / "trial two")
    pick(page, "trial two").click()
    expect(page.locator("#message")).to_contain_text("Can't look in")
    expect(pick(page, "all.csv")).to_be_visible()


def test_the_folder_tree_when_the_way_there_is_private(page, tmp_path):
    (tmp_path / "x.csv").write_text("a\n1\n")
    parent = str(tmp_path.resolve().parent)

    def refuse(route):
        asked = parse_qs(urlparse(route.request.url).query).get("folder", [""])[0]
        route.fulfill(status=400, json={"error": "Can't look in it."}) if asked == parent else route.continue_()
    page.route("**/api/files*", refuse)
    press(page, "Open", "#toolbar")
    page.locator("#panel").get_by_label("Folder", exact=True).fill(str(tmp_path))
    press(page, "Go", "#panel")
    expect(pick(page, "x.csv")).to_be_visible()
    expect(page.locator("#message")).to_be_hidden()


def test_a_folder_written_before_the_tree_has_loaded_is_kept(page, tmp_path):
    (tmp_path / "x.csv").write_text("a\n1\n")
    waiting = []
    page.route("**/api/files", waiting.append)
    press(page, "Open", "#toolbar")
    where = page.locator("#panel").get_by_label("Folder", exact=True)
    where.fill(str(tmp_path))
    page.wait_for_timeout(100)
    waiting[0].continue_()
    expect(page.locator(".tree [aria-selected=true]")).to_be_visible()
    expect(where).to_have_value(str(tmp_path))
    press(page, "Go", "#panel")
    expect(pick(page, "x.csv")).to_be_visible()
    expect(where).to_have_value(str(tmp_path.resolve()))


def test_saving_with_the_folder_tree(page, folders, penguins):
    def save():
        page.locator("#panel .do").get_by_role("button", name="Save").click()
    name, where = page.locator("#panel").get_by_label("File name"), page.locator("#panel").get_by_label("Folder", exact=True)
    press(page, "Save", "#toolbar")
    where.fill(str(folders))
    press(page, "Go", "#panel")
    pick(page, "trial two").click()
    expect(where).to_have_value(str(folders / "trial two"))
    expect(name).to_have_value("penguins")
    save()
    expect(page.locator("#message")).to_contain_text("Saved as")
    assert fly.open(folders / "trial two" / "penguins.flytable").row_count == 344
    press(page, "Save", "#toolbar")
    expect(pick(page, "penguins.flytable")).to_be_visible()  # starts where it last saved
    pick(page, "all.csv").click()
    expect(name).to_have_value("all")
    expect(page.locator("#panel").get_by_role("button", name=".csv", exact=True)).to_have_attribute("aria-pressed", "true")
    save()
    expect(page.locator("#message")).to_contain_text('already a file called "all.csv"')
    assert fly.open(folders / "all.csv").row_count == 1
    press(page, "Replace it")
    expect(page.locator("#message")).to_contain_text("Saved as")
    assert fly.open(folders / "all.csv").row_count == 344


def test_changes_from_other_programs_leave_the_save_panel_alone(page, penguins, api):
    press(page, "Save", "#toolbar")
    page.locator("#panel").get_by_label("File name").fill("mine")
    api("tables/penguins/select_rows", {"rows": "1-3"})
    expect(page.locator("#counts")).to_contain_text("3 selected")
    expect(page.locator("#panel").get_by_label("File name")).to_have_value("mine")


def test_the_folder_box_is_left_alone_while_it_is_in_use(page):
    waiting = []
    page.route("**/api/files", waiting.append)
    press(page, "Open", "#toolbar")
    where = page.locator("#panel").get_by_label("Folder", exact=True)
    where.click()
    page.wait_for_timeout(100)
    waiting[0].continue_()
    expect(page.locator(".tree [aria-selected=true]")).to_be_visible()
    expect(where).to_have_value("")
    where.blur()  # nothing was written, so it shows where the tree is
    expect(where).to_have_value(os.path.realpath(os.getcwd()))


# ---------------------------------------------------------------- GraphIt

@pytest.fixture
def graphit(page, penguins):
    press(page, "GraphIt", "#toolbar")
    expect(page.locator("#graph-picture .start")).to_be_visible()
    return penguins


def put(page, place, name):
    page.locator("#graph-columns").get_by_role("button", name=f"{place}: {name}", exact=True).click()


def code(page, text):
    expect(page.locator("#graph-code")).to_have_value(text)


def until(page, condition):
    """Wait for something in the page. (Playwright's own way needs eval, which the window doesn't allow.)"""
    for _ in range(100):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"This never came true: {condition}")


def in_panel(page, across, down):
    """A place in the first panel, as shares of its width and height, on the screen."""
    f, box = page.evaluate("shown.frames[0]"), page.locator("#graph-area").bounding_box()
    return box["x"] + f["left"] + across * f["width"], box["y"] + f["top"] + down * f["height"]


def test_making_a_graph(page, graphit):
    put(page, "X", "bill_length_mm")
    code(page, 'penguins.graph("bill_length_mm")')
    put(page, "Y", "body_mass_g")
    put(page, "Color", "species")
    code(page, 'penguins.graph("bill_length_mm", y: "body_mass_g", color: "species")')
    expect(page.locator("#graph-facts")).to_contain_text("2 rows are left out")
    press(page, "Line of fit", "#graph-settings")
    expect(page.locator("#graph-facts")).to_contain_text("different colors")  # one line, through points of every color
    put(page, "Color", "species")  # pressing again takes the column off
    put(page, "Overlay", "species")
    expect(page.locator("#graph-facts")).to_contain_text("Adelie: body_mass_g = ")
    put(page, "Panels across", "island")
    until(page, "shown?.frames.length === 3")
    page.locator("#graph-title").fill("Mass")
    page.keyboard.press("Enter")
    expect(page.locator("#graph-picture")).to_contain_text("Mass")
    press(page, "Swap X and Y", "#graph-settings")
    code(page, 'penguins.graph("body_mass_g", y: "bill_length_mm", overlay: "species", panels_across: "island", graph_type: "line_of_fit", title: "Mass")')
    put(page, "Y", "body_mass_g")  # a column moves from one axis to the other
    code(page, 'penguins.graph(y: {"bill_length_mm", "body_mass_g"}, overlay: "species", panels_across: "island", title: "Mass")')
    press(page, "Start over", "#graph-settings")
    expect(page.locator("#graph-picture .start")).to_be_visible()
    assert graphit.log == [graphit.log[0]]  # looking at graphs is not recorded


def test_several_columns(page, graphit):
    put(page, "X", "body_mass_g")
    put(page, "Y", "bill_length_mm")
    put(page, "Y", "bill_depth_mm")
    code(page, 'penguins.graph("body_mass_g", y: {"bill_length_mm", "bill_depth_mm"})')
    expect(page.locator('#graph-columns [data-place="y"][aria-pressed=true]')).to_have_count(2)
    until(page, "shown.frames.length === 1 && shown.spots.row.length === 684")
    # a box low on the graph holds only points of bill_depth_mm, and selects their rows
    page.mouse.move(*in_panel(page, -.004, .6))
    page.mouse.move(*in_panel(page, .01, .6))
    page.mouse.down()
    page.mouse.move(*in_panel(page, .3, .99), steps=3)
    page.mouse.up()
    logged(page, "bill_depth_mm >= ")
    low, high = page.evaluate("(({low, high}) => [low, high])(shown.frames[0].pairs[0].x)")
    masses = graphit.column_values("body_mass_g", graphit.selected_rows)
    assert masses and max(masses) <= low + .31 * (high - low)
    put(page, "Y", "species")  # groups can't share an axis with amounts, so it goes back
    expect(page.locator("#message")).to_contain_text("can't share the y axis")
    code(page, 'penguins.graph("body_mass_g", y: {"bill_length_mm", "bill_depth_mm"})')
    press(page, "A graph for each", "#graph-settings")
    until(page, "shown.frames.length === 2")
    put(page, "Y", "species")
    until(page, "shown.frames.length === 3")
    code(page, 'penguins.graph("body_mass_g", y: {"bill_length_mm", "bill_depth_mm", "species"}, separate: true)')
    put(page, "Y", "bill_length_mm")
    until(page, "shown.frames.length === 2")
    put(page, "Y", "nothing")
    code(page, 'penguins.graph("body_mass_g", separate: true)')
    put(page, "X", "bill_depth_mm")
    press(page, "Wider", "#graph-settings")
    expect(page.locator("#message")).to_contain_text("a bar width of its own")


def test_a_setting_waits_for_a_graph_that_is_drawn_again(page, graphit):
    """A change of size while a graph is being made starts another. A button pressed then must wait for that one."""
    page.evaluate("""() => { const send = window.fetch; let wait = 500;
      window.fetch = async (to, ...rest) => { if (to.includes("draw_graph")) await new Promise(done => setTimeout(done, wait += 200)); return send(to, ...rest); }; }""")
    put(page, "X", "species")
    page.set_viewport_size({"width": 1300, "height": 850})
    press(page, "Stacked", "#graph-settings")
    code(page, 'penguins.graph("species", stacked: true)')


def test_settings_of_graphs(page, graphit):
    put(page, "X", "species")
    press(page, "Stacked", "#graph-settings")
    code(page, 'penguins.graph("species", stacked: true)')
    put(page, "Y", "body_mass_g")  # a box plot can't be stacked
    code(page, 'penguins.graph("species", y: "body_mass_g")')
    press(page, "Bars", "#graph-settings")
    press(page, "median", "#graph-settings")
    code(page, 'penguins.graph("species", y: "body_mass_g", graph_type: "bars", statistic: "median")')
    press(page, "Histogram", "#graph-settings")
    expect(page.locator("#message")).to_contain_text("A histogram needs")
    press(page, "Start over", "#graph-settings")
    put(page, "X", "body_mass_g")
    code(page, 'penguins.graph("body_mass_g")')
    press(page, "Narrower", "#graph-settings")
    code(page, 'penguins.graph("body_mass_g", bin_width: 200)')
    put(page, "Panels down", "bill_length_mm")  # too many panels, so it goes back
    expect(page.locator("#message")).to_contain_text("there can be 12 panels")
    code(page, 'penguins.graph("body_mass_g", bin_width: 200)')
    expect(page.locator('[data-place="panels_down"][data-name=""]')).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Treat body_mass_g as nominal").click()
    logged(page, 'penguins.set_column("body_mass_g", measure: "nominal")')
    until(page, "shown?.graph_type === 'bars'")


def test_selecting_in_a_graph(page, graphit):
    put(page, "X", "bill_length_mm")
    put(page, "Y", "body_mass_g")
    code(page, 'penguins.graph("bill_length_mm", y: "body_mass_g")')
    page.mouse.move(*in_panel(page, .5, -.004))
    page.mouse.move(*in_panel(page, .5, .01))
    page.mouse.down()
    page.mouse.move(*in_panel(page, .7, .4), steps=3)
    expect(page.locator("#graph-box")).to_be_visible()
    page.mouse.up()
    logged(page, "penguins.select_rows(bill_length_mm >= ")
    chosen = graphit.selected_rows
    assert chosen and all(graphit.column_values("body_mass_g", chosen))
    x, y, row = page.evaluate("[shown.spots.x[4], shown.spots.y[4], shown.spots.row[4]]")
    box = page.locator("#graph-area").bounding_box()
    page.mouse.move(box["x"] + x, box["y"] + y)
    expect(page.locator("#graph-tip")).to_contain_text("body_mass_g: ")
    page.mouse.down()
    page.mouse.up()
    expect(page.locator("#counts")).to_contain_text("1 selected")
    assert graphit.selected_rows == [row]
    page.mouse.move(*in_panel(page, .02, .02))
    page.mouse.down()
    page.mouse.up()
    expect(page.locator("#counts")).to_contain_text("0 selected")


def test_selecting_across_groups_uses_a_list(page, graphit):
    put(page, "X", "species")
    put(page, "Y", "body_mass_g")
    code(page, 'penguins.graph("species", y: "body_mass_g")')
    page.mouse.move(*in_panel(page, .02, .02))
    page.mouse.down()
    page.mouse.move(*in_panel(page, .6, .98), steps=3)
    page.mouse.up()
    logged(page, 'penguins.select_rows(species in {"Adelie", "Chinstrap"}')
    assert set(graphit.column_values("species", "selected")) == {"Adelie", "Chinstrap"}


def test_selecting_bars_and_the_legend(page, graphit):
    put(page, "X", "species")
    code(page, 'penguins.graph("species")')
    page.locator('#graph-picture rect[data-rows*="Gentoo"]').click()
    expect(page.locator("#counts")).to_contain_text("124 selected")
    page.locator('#graph-picture rect[data-rows*="Adelie"]').first.click(modifiers=["Shift"])
    expect(page.locator("#counts")).to_contain_text("276 selected")
    put(page, "Color", "sex")
    page.locator('#graph-picture rect[data-tip*="Click to select"]').first.click()
    expect(page.locator("#counts")).to_contain_text("165 selected")
    press(page, "Data table", "#toolbar")
    expect(cell(page, 1, 0)).to_be_visible()
    press(page, "Exclude", "#operations")
    expect(page.locator("#counts")).to_contain_text("165 excluded")


def test_saving_a_graph(page, graphit, tmp_path):
    path = tmp_path / "mass.svg"
    put(page, "Y", "body_mass_g")
    code(page, 'penguins.graph(y: "body_mass_g")')
    page.locator("#graph-path").fill(str(path)[:-4])
    press(page, "Save picture")
    expect(page.locator("#message")).to_contain_text("Saved as")
    assert path.read_text(encoding="utf-8").startswith("<svg")
    logged(page, 'penguins.graph(y: "body_mass_g", width: ')
    path.write_text("old")
    press(page, "Save picture")
    expect(page.locator("#message")).to_contain_text("already a file")
    assert path.read_text() == "old"
    press(page, "Replace it")
    expect(page.locator("#message")).to_contain_text("Saved as")
    assert path.read_text(encoding="utf-8").startswith("<svg")


def test_a_graph_from_a_command_opens_in_graphit(page, penguins):
    page.fill("#commands", 'penguins.graph({"year", "species"}, color: "sex", separate: true)')
    press(page, "Run")
    code(page, 'penguins.graph({"year", "species"}, color: "sex", separate: true)')
    expect(page.locator("#output")).to_contain_text("Graph of penguins: histogram, bars")
    press(page, "Save", "#toolbar")  # a button with settings goes back to the table
    expect(page.locator("#panel")).to_be_visible()


CONTROLS = """[...document.querySelectorAll("#graph-columns button, #graph-settings button, #graph-settings input")]
    .map(b => [b.getAttribute("aria-label") || b.textContent, b.disabled, b.offsetParent !== null].join())"""


def test_the_controls_never_change(page, graphit):
    before = page.evaluate(CONTROLS)
    assert len(before) > 60 and all(b.endswith("false,true") for b in before)
    for place, name in [("X", "species"), ("Y", "body_mass_g"), ("Overlay", "sex"), ("Color", "sex"), ("Panels across", "island"), ("Panels down", "year"), ("X", "nothing"),
                        ("Y", "nothing"), ("X", "flipper_length_mm"), ("Y", "body_mass_g"), ("Color", "nothing"), ("Panels down", "nothing"),
                        ("Y", "bill_length_mm"), ("Overlay", "species"), ("Y", "body_mass_g"), ("Overlay", "nothing")]:
        put(page, place, name)
        until(page, "shownKey && !busy")
        assert page.evaluate(CONTROLS) == before
    inside = page.evaluate("[...document.querySelectorAll('[data-place]')].filter(b => b.closest('#graph-area')).length")
    assert inside == 0


def test_a_graph_changes_only_when_a_button_is_pressed(page, graphit):
    put(page, "X", "bill_length_mm")
    put(page, "Y", "body_mass_g")
    code(page, 'penguins.graph("bill_length_mm", y: "body_mass_g")')
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "draw_graph" in r.url else None)
    picture = page.locator("#graph-picture").inner_html()
    for button in page.locator("#graph-columns button, #graph-settings button").all():
        button.hover()
        button.focus()
    page.wait_for_timeout(200)
    assert page.locator("#graph-picture").inner_html() == picture and asked == []


def test_columns_can_not_be_dragged(page, graphit):
    put(page, "X", "bill_length_mm")
    code(page, 'penguins.graph("bill_length_mm")')
    settings = page.evaluate("JSON.stringify(graph())")
    for start in (page.locator("#graph-columns th[scope=row]", has_text="species"), page.get_by_role("button", name="Color: species", exact=True)):
        start.hover()
        page.mouse.down()
        for spot in ((.5, .5), (.01, .5), (.5, .99)):
            page.mouse.move(*in_panel(page, *spot), steps=2)
        page.mouse.up()
    assert page.evaluate("JSON.stringify(graph())") == settings
    gui = os.path.join(os.path.dirname(fly.__file__), "gui")
    for name in os.listdir(gui):
        text = open(os.path.join(gui, name), encoding="utf-8").read()
        assert not re.search(r"draggable|dragstart|dragover|dragenter|dataTransfer|[\"']drop[\"']", text), name


def test_quit_closes_the_page(page, penguins, server):
    penguins.sort_rows("year")
    # A new tab with nothing before it, which is how Fly opens. A script may not close other tabs
    blank = page.context.new_page()
    with page.context.expect_page(timeout=5000) as opened:
        blank.evaluate("address => { window.open(address, '_blank', 'noopener') }", f"http://127.0.0.1:{server.server_address[1]}/#test-token")
    page = opened.value
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    expect(cell(page, 1, 0)).to_be_visible()
    press(page, "Quit", "#toolbar")
    expect(page.locator("#message")).to_contain_text("not saved: penguins")
    with page.expect_event("close"):
        page.get_by_role("button", name="Quit without saving").click()
    assert problems == []


def test_quit_says_so_when_the_browser_keeps_the_page(page, server):
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    page.goto(address + "style.css")
    page.goto(address)
    press(page, "Quit", "#toolbar")
    expect(page.locator("#has-quit")).to_contain_text("You can close this page.")
    expect(page.locator("#toolbar")).to_be_hidden()
    page.keyboard.press(f"{COMMAND}+z")
    expect(page.locator("#message")).to_be_hidden()


# ---------------------------------------------------------------- the LLM panel

@pytest.fixture
def llm(page, penguins, fake_llm, server):
    server.session.llm.set(provider="fake", remember=False)
    press(page, "LLM", "#toolbar")
    expect(page.locator("#llm-about")).to_have_text("Fake, model Large, sees names only.")
    return fake_llm


def request(page, text):
    press(page, "Conversation", "#llm")
    page.fill("#llm-request", text)
    press(page, "Ask", "#llm")


def test_llm_panel_does_what_is_asked(page, llm, server):
    llm.answers = [["penguins.select_rows(body_mass_g > 6000)"], ['heavy = penguins.subset(name: "Heavy")\nprint("Biscoe")'], "Made a table of 2 penguins."]
    request(page, "make a table of the heavy ones")
    expect(page.locator("#llm-log .reply")).to_contain_text("Made a table of 2 penguins.")
    expect(page.locator("#llm-log .step")).to_have_count(2)
    expect(page.locator("#llm-log .shown")).to_have_text("Biscoe")
    expect(page.locator("#counts")).to_contain_text("2 rows")  # the new table is on show
    logged(page, "penguins.select_rows(body_mass_g > 6000)")
    expect(page.locator("#llm-request")).to_have_value("")
    press(page, "Everything sent", "#llm")
    expect(page.locator("#llm-log")).to_contain_text("is not shared with you")
    sent = page.locator("#llm-log").inner_text()
    assert "make a table of the heavy ones" in sent and "Biscoe" not in sent
    press(page, "New conversation", "#llm")
    expect(page.locator("#llm-log")).to_contain_text("Nothing has been sent")


def test_llm_panel_asks_before_saving(page, llm, tmp_path):
    path = tmp_path / "x.csv"
    script = f'penguins.save("{path.as_posix()}")'
    llm.answers = [[script], "I did not save it.", [script], "Saved."]
    request(page, "save it")
    expect(page.locator("#llm-log .question")).to_contain_text("It saves a file.")
    press(page, "LLM settings", "#llm")
    expect(page.locator("#llm-settings button").first).to_be_disabled()
    expect(page.locator("#llm-state")).to_have_text("Waiting for you")
    press(page, "Conversation", "#llm")
    press(page, "Don't run it", "#llm")
    expect(page.locator("#llm-log")).to_contain_text("I did not save it.")
    assert not path.exists()
    request(page, "save it, really")
    press(page, "Run this step", "#llm")
    expect(page.locator("#llm-log")).to_contain_text("Saved.")
    assert path.exists()


def test_llm_panel_opens_graphs(page, llm):
    llm.answers = [['penguins.graph("species", y: "body_mass_g")'], "Here it is."]
    request(page, "graph mass by species")
    expect(page.locator("#graph-code")).to_have_value(re.compile("body_mass_g"))
    expect(page.locator("#graph-picture svg")).to_be_visible()
    expect(page.locator("#llm")).to_be_visible()


def test_llm_settings_have_a_place_of_their_own(page, llm):
    talking, setting = ["#llm-about", "#llm-log", "#llm-request"], ["#llm-settings", "#llm-key", "#llm-model"]
    for button, shown, hidden in (("Conversation", talking, setting), ("LLM settings", setting, talking), ("Everything sent", talking, setting)):
        press(page, button, "#llm")
        for part in shown:
            expect(page.locator(part)).to_be_visible()
        for part in hidden:
            expect(page.locator(part)).to_be_hidden()
        on = page.locator("#llm-views [aria-pressed=true]")
        expect(on).to_have_text(button)
    press(page, "LLM", "#toolbar")
    press(page, "LLM", "#toolbar")
    expect(page.locator("#llm-views [aria-pressed=true]")).to_have_text("Conversation")
    expect(page.locator("#llm-request")).to_be_focused()


def test_llm_panel_starts_with_the_settings_if_there_is_no_key(page, penguins):
    press(page, "LLM", "#toolbar")
    expect(page.locator("#llm-key")).to_be_focused()
    press(page, "Conversation", "#llm")
    expect(page.locator("#llm-about")).to_contain_text("Claude needs a key.")
    press(page, "Enter a key", "#llm")
    expect(page.locator("#llm-key")).to_be_focused()
    page.keyboard.type("secret-key")
    page.keyboard.press("Enter")
    expect(page.locator("#llm-key-state")).to_contain_text("Your API key is saved")
    press(page, "Conversation", "#llm")
    expect(page.locator("#llm-about")).to_contain_text("sees names only")


def test_llm_panel_choices(page, llm, server, password_store):
    press(page, "LLM settings", "#llm")
    for label in ("Small", "Names and results", "Before every step"):
        press(page, label, "#llm")
        expect(page.locator("#llm").get_by_role("button", name=label, exact=True)).to_have_attribute("aria-pressed", "true")
    assert server.session.llm.settings == {"provider": "fake", "model": "fake-small", "share": "results", "ask_first": "every_step"}
    page.fill("#llm-model", "fake-new")
    press(page, "Use", "#llm")
    expect(page.locator("#llm").get_by_role("button", name="fake-new")).to_be_visible()
    press(page, "Claude (Anthropic)", "#llm")
    expect(page.locator("#llm-key-state")).to_contain_text("Claude needs a key")
    request(page, "hello")
    expect(page.locator("#message")).to_contain_text("Claude needs a key from Anthropic")
    press(page, "LLM settings", "#llm")
    assert page.locator("#llm-key").get_attribute("type") == "password"
    page.fill("#llm-key", "secret-key")
    press(page, "Save key", "#llm")
    expect(page.locator("#llm-key-state")).to_contain_text(f"Your API key is saved in {llm_keys.PLACE}. You don't need to enter it again.")
    expect(page.locator("#llm-key")).to_have_value("")
    assert list(password_store.kept.values()) == ["secret-key"] and "secret-key" not in page.content()
    press(page, "Remove key", "#llm")
    expect(page.locator("#llm-key-state")).to_contain_text("Claude needs a key")
    assert page.locator("select, menu, details, [role=menu], [aria-haspopup]").count() == 0


def test_llm_text_is_never_read_as_a_page(page, llm):
    llm.answers = [['print("<img src=x onerror=alert(1)>")'], "<b>bold</b>"]
    request(page, "<i>hi</i>")
    expect(page.locator("#llm-log .reply")).to_contain_text("<b>bold</b>")
    assert page.locator("#llm-log img, #llm-log b, #llm-log i").count() == 0


def test_llm_panel_has_chatgpt_and_grok(page, llm, password_store):
    press(page, "LLM settings", "#llm")
    for title, company, model in (("ChatGPT", "OpenAI", "GPT-6.2 Sol"), ("Grok", "SpaceXSI", "Grok 4.7")):
        press(page, f"{title} ({company})", "#llm")
        expect(page.locator("#llm").get_by_role("button", name=model, exact=True)).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#llm-key-state")).to_contain_text(f"{title} needs a key, and {company} charges")
        page.fill("#llm-key", f"{title}-key")
        press(page, "Save key", "#llm")
        expect(page.locator("#llm-key-state")).to_contain_text(f"Your API key is saved in {llm_keys.PLACE}. You don't need to enter it again.")
        expect(page.locator("#llm-share")).to_contain_text(f"Sent to {company}")
    assert sorted(password_store.kept.values()) == ["ChatGPT-key", "Grok-key"]


def test_llm_panel_stop(page, llm):
    llm.answers = [["while true\nend"], "On we go."]
    request(page, "loop")
    expect(page.locator("#llm-log .running")).to_be_visible()
    press(page, "Stop", "#llm")
    expect(page.locator("#llm-log .problem")).to_contain_text("Stopped.")
    expect(page.locator("#llm").get_by_role("button", name="Ask", exact=True)).to_be_enabled()


def test_the_window_waits_for_all_of_its_parts(browser, server):
    context = browser.new_context()
    page = context.new_page()

    def slowly(route):
        page.wait_for_timeout(700)
        route.continue_()
    page.route("**/llm.js", slowly)
    page.goto(f"http://127.0.0.1:{server.server_address[1]}/#test-token")
    expect(page.locator("#toolbar button").first).to_be_visible()
    expect(page.locator("#message")).to_be_hidden()
    context.close()


# ---------------------------------------------------------------- one and two variable analysis

def use(page, place, name):
    page.locator("#analysis-columns").get_by_role("button", name=f"{place}: {name}", exact=True).click()


def analysis_code(page, text):
    expect(page.locator("#analysis-code")).to_have_value(text)


def test_one_variable(page, penguins):
    press(page, "One variable", "#toolbar")
    expect(page.locator("#report")).to_contain_text("Press Analyze beside a column")
    use(page, "Analyze", "body_mass_g")
    analysis_code(page, 'penguins.one_variable_analysis("body_mass_g")')
    expect(page.locator("#report svg")).to_have_count(2)
    page.fill("#test-mean", "4000")
    page.keyboard.press("Enter")
    analysis_code(page, 'penguins.one_variable_analysis("body_mass_g", test_mean: 4000)')
    expect(page.locator("#report")).to_contain_text("Test of the mean")
    use(page, "Analyze", "species")
    expect(page.locator("#report h2")).to_have_text(["body_mass_g", "species"])
    use(page, "Analyze", "body_mass_g")
    expect(page.locator("#report")).to_contain_text("Only a continuous column of numbers has a mean to test")
    press(page, "No test")
    analysis_code(page, 'penguins.one_variable_analysis("species")')
    page.fill("#test-mean", "abc")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_contain_text('"abc" is not a number')


def test_two_variables(page, penguins, tmp_path):
    press(page, "Two variables", "#toolbar")
    use(page, "Y", "body_mass_g")
    expect(page.locator("#report")).to_contain_text("Press Y beside")
    use(page, "X", "species")
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: "species")')
    expect(page.locator("#report")).to_contain_text("Games-Howell")
    press(page, "Are equal")
    expect(page.locator("#report")).to_contain_text("Tukey-Kramer")
    press(page, "Data table", "#toolbar")
    page.fill("#condition", 'species = "Gentoo"')
    page.keyboard.press("Enter")
    press(page, "Exclude", "#operations")
    press(page, "Two variables", "#toolbar")
    expect(page.locator("#report")).to_contain_text("The t test takes the groups to have equal variances")
    page.fill("#report-path", str(tmp_path / "mass.html"))
    press(page, "Save Markdown")
    expect(page.locator("#message")).to_contain_text("Saved as")
    assert (tmp_path / "mass.md").read_text(encoding="utf-8").startswith("# Two variable analysis of penguins")
    logged(page, 'penguins.two_variable_analysis("body_mass_g", x: "species", equal_variances: true).save(')
    press(page, "Save Markdown")
    expect(page.locator("#message")).to_contain_text("already a file")
    press(page, "Save web page")
    expect(page.locator("#message")).to_contain_text("mass.html")
    use(page, "X", "body_mass_g")  # a column can't be both
    expect(page.locator("#analysis-columns").get_by_role("button", name="Y: body_mass_g", exact=True)).to_have_attribute("aria-pressed", "false")


def test_fits_in_analyses(page, penguins):
    from fly import analysis, fitting
    choices = page.evaluate("[DISTRIBUTIONS, FITS]")
    assert choices == [[*([d.name, d.heading] for d in fitting.DISTRIBUTIONS.values()), ["smooth", analysis.SMOOTH]], [list(x) for x in analysis.FITS.items()]]
    press(page, "One variable", "#toolbar")
    use(page, "Analyze", "body_mass_g")
    press(page, "Gamma", "#analysis-settings")
    analysis_code(page, 'penguins.one_variable_analysis("body_mass_g", distributions: "gamma")')
    press(page, "Normal", "#analysis-settings")
    analysis_code(page, 'penguins.one_variable_analysis("body_mass_g", distributions: {"normal", "gamma"})')
    press(page, "All", "#analysis-settings")
    analysis_code(page, 'penguins.one_variable_analysis("body_mass_g", distributions: "all")')
    expect(page.locator("#report")).to_contain_text("Fitted distributions")
    press(page, "None", "#analysis-settings")
    analysis_code(page, 'penguins.one_variable_analysis("body_mass_g")')
    press(page, "Two variables", "#toolbar")
    use(page, "Y", "body_mass_g")
    use(page, "X", "bill_length_mm")
    press(page, "Cubic", "#analysis-settings")
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: "bill_length_mm", fits: {"line", "cubic"})')
    press(page, "Line", "#analysis-settings")
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: "bill_length_mm", fits: "cubic")')
    press(page, "Cubic", "#analysis-settings")
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: "bill_length_mm", fits: {})')


def test_overlay_in_analyses(page, penguins):
    press(page, "Two variables", "#toolbar")
    use(page, "Y", "body_mass_g")
    use(page, "X", "bill_length_mm")
    use(page, "Overlay", "species")
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: "bill_length_mm", overlay: "species")')
    expect(page.locator("#report")).to_contain_text("Gentoo: body_mass_g =")
    use(page, "Overlay", "sex")  # takes the place of species
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: "bill_length_mm", overlay: "sex")')
    use(page, "X", "sex")  # a column has one place at a time
    analysis_code(page, 'penguins.two_variable_analysis("body_mass_g", x: {"bill_length_mm", "sex"})')
    press(page, "One variable", "#toolbar")
    use(page, "Overlay", "sex")
    expect(page.locator("#report")).to_contain_text("Press Analyze beside")
    use(page, "Analyze", "year")
    analysis_code(page, 'penguins.one_variable_analysis("year", overlay: "sex")')
    use(page, "Overlay", "sex")
    analysis_code(page, 'penguins.one_variable_analysis("year")')


def test_a_graph_in_a_report_opens_in_graphit(page, penguins):
    press(page, "Two variables", "#toolbar")
    use(page, "Y", "body_mass_g")
    use(page, "X", "bill_length_mm")
    expect(page.locator("#report svg")).to_have_count(1)
    expect(page.get_by_role("button", name="Open in GraphIt")).to_have_count(1)
    press(page, "Open in GraphIt")
    code(page, 'penguins.graph("bill_length_mm", y: "body_mass_g", graph_type: "line_of_fit")')


def test_an_analysis_from_a_command_opens(page, penguins):
    page.fill("#commands", 'penguins.two_variable_analysis("species", x: {"sex", "island"})')
    press(page, "Run")
    analysis_code(page, 'penguins.two_variable_analysis("species", x: {"sex", "island"})')
    expect(page.locator("#output")).to_contain_text("Tests of independence")


def test_the_controls_of_analyses_never_change(page, penguins):
    controls = CONTROLS.replace("graph-", "analysis-")
    for view, places in (("One variable", ["Analyze", "Overlay"]), ("Two variables", ["Y", "X", "Overlay"]),
                         ("Linear model", ["Y", "X", "X²", "X × X"]), ("Evaluate design", ["Factor", "X²", "X × X", "Block", "Response"])):
        press(page, view, "#toolbar")
        before = page.evaluate(controls)
        assert len(before) > 25 and all(b.endswith("false,true") for b in before)
        for name in ("body_mass_g", "species", "nothing", "sex", "year"):
            for place in places:
                use(page, place, name)
                until(page, "(reportKey || reportWrong) && !busy")
                assert page.evaluate(controls) == before
        report, asked = page.locator("#report").inner_html(), []
        page.on("request", lambda r, asked=asked: asked.append(r.url) if "draw_report" in r.url else None)
        for setting in page.locator("#analysis-settings button").all():
            setting.click()
            until(page, "(reportKey || reportWrong) && !busy")
            assert page.evaluate(controls) == before
        report = page.locator("#report").inner_html()
        asked.clear()
        for button in page.locator("#analysis-columns button, #analysis-settings button").all():
            button.hover()
            button.focus()
        assert page.locator("#report").inner_html() == report and asked == []


def test_reports_never_run_data_as_code(page, api):
    api("tables", {"name": "t", "columns": {"<img src=x onerror=alert(1)>": ["<script>bad()</script>", "b"], "x": [1, 2]}})
    page.reload()
    press(page, "One variable", "#toolbar")
    page.locator("#analysis-columns [data-use]").nth(2).click()
    expect(page.locator("#report")).to_contain_text("<script>bad()</script>")
    assert page.locator("#report img, #report script").count() == 0


def predict_at(page, name, text):
    page.get_by_label(f"Predict at: {name}").fill(text)
    page.keyboard.press("Enter")


def test_linear_model(page, penguins):
    press(page, "Linear model", "#toolbar")
    expect(page.locator("#report")).to_contain_text("Press Y beside the column to explain")
    use(page, "Y", "body_mass_g")
    use(page, "X", "species")
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: "species")')
    use(page, "X²", "flipper_length_mm")  # puts it on X as well
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm"}, squares: "flipper_length_mm")')
    use(page, "X × X", "sex")
    expect(page.locator("#model-terms")).to_contain_text("Now press X × X beside the column that sex interacts with")
    use(page, "X × X", "species")
    expect(page.locator("#model-terms")).to_contain_text("Terms: species, flipper_length_mm, sex, flipper_length_mm², sex × species.")
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm", "sex"}, interactions: {"sex", "species"}, squares: "flipper_length_mm")')
    expect(page.locator("#report svg")).to_have_count(3)
    expect(page.locator("#report")).to_contain_text("Test of each term")
    use(page, "X × X", "species")
    use(page, "X × X", "sex")  # the same pair again, the other way round
    press(page, "No squares")
    press(page, "First group")
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm", "sex"}, compare_groups_with: "first")')
    expect(page.locator("#report")).to_contain_text("Adelie for species, female for sex")
    press(page, "Every interaction")
    press(page, "Every square")
    expect(page.locator("#model-terms")).to_contain_text("species × flipper_length_mm, species × sex, flipper_length_mm × sex.")
    use(page, "X", "species")  # takes its interactions off too
    expect(page.locator("#model-terms")).to_contain_text("Terms: flipper_length_mm, sex, flipper_length_mm², flipper_length_mm × sex.")
    use(page, "X²", "sex")
    expect(page.locator("#message")).to_contain_text("treated as groups, which have no square")
    use(page, "Y", "flipper_length_mm")  # a column can't be both
    analysis_code(page, 'penguins.linear_model("flipper_length_mm", x: "sex", compare_groups_with: "first")')


def test_predictions_of_a_linear_model(page, penguins):
    press(page, "Linear model", "#toolbar")
    use(page, "Y", "body_mass_g")
    use(page, "X", "species")
    use(page, "X", "flipper_length_mm")
    predict_at(page, "flipper_length_mm", "200, 210.5")
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm"}, predict: {"flipper_length_mm": {200, 210.5}})')
    expect(page.locator("#report table").last.locator("tbody tr")).to_have_count(6)
    predict_at(page, "species", '"Gentoo"')
    expect(page.locator("#report table").last.locator("tbody tr")).to_have_count(2)
    predict_at(page, "flipper_length_mm", "20x")
    expect(page.locator("#message")).to_contain_text('"20x" is not a number')
    predict_at(page, "year", "2007")
    expect(page.locator("#message")).to_contain_text("Press X beside year first")
    press(page, "Predict at: nothing")
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm"})')
    press(page, "Add predicted values and residuals")
    expect(page.locator("#message")).to_contain_text("Residual body_mass_g were added")
    logged(page, 'penguins.add_linear_model_columns("body_mass_g", x: {"species", "flipper_length_mm"})')
    assert penguins.column_names[-2:] == ["Predicted body_mass_g", "Residual body_mass_g"]


def test_a_linear_model_from_a_command_opens(page, penguins):
    page.fill("#commands", 'penguins.linear_model("body_mass_g", x: {"bill_length_mm", "sex"}, interactions: "all", squares: "all", predict: {"sex": "male"})')
    press(page, "Run")
    analysis_code(page, 'penguins.linear_model("body_mass_g", x: {"bill_length_mm", "sex"}, interactions: {"bill_length_mm", "sex"}, squares: "bill_length_mm", predict: {"sex": "male"})')
    expect(page.get_by_label("Predict at: sex")).to_have_value("male")
    expect(page.get_by_role("button", name="Every square")).to_have_attribute("aria-pressed", "true")


def test_llm_panel_opens_analyses(page, llm):
    llm.answers = [['penguins.one_variable_analysis("sex")'], "Here it is."]
    page.fill("#llm-request", "describe sex")
    page.keyboard.press("Enter")
    analysis_code(page, 'penguins.one_variable_analysis("sex")')


# ------------------------------------------------------------ designing experiments

def design_code(page, code):
    expect(page.locator("#design-code")).to_have_value(code)


def write(page, label, text):
    page.get_by_label(label, exact=True).fill(text)
    page.keyboard.press("Tab")


def test_design_an_experiment(page, server):
    """It works before any table is open."""
    press(page, "Design experiment", "#toolbar")
    expect(page.locator("#design-report")).to_contain_text("Full factorial")
    write(page, "Seed", "5")
    design_code(page, 'full_factorial_design({"Factor 1": {-1, 1}, "Factor 2": {-1, 1}, "Factor 3": {-1, 1}}, seed: 5, name: "Experiment")')
    write(page, "Name of factor 1", "Temperature")
    write(page, "Settings of factor 1", "150, 200")
    write(page, "Units of factor 1", "°C")
    press(page, "Treat factor 2 as groups")
    press(page, "Remove factor 3")
    write(page, "Responses", "Yield, Cost")
    write(page, "Replicates", "2")
    design_code(page, 'full_factorial_design({"Temperature": {150, 200}, "Factor 2": {"A", "B"}}, responses: {"Yield", "Cost"}, replicates: 2, '
                'units: {"Temperature": "°C"}, seed: 5, name: "Experiment")')
    press(page, "Make the table")
    expect(page.locator("#message")).to_contain_text("made with 8 runs")
    expect(head(page, "Yield")).to_be_visible()
    t = server.session.workspace.tables[0]
    assert t.column_names == ["Standard order", "Run order", "Temperature", "Factor 2", "Yield", "Cost"] and t.row_count == 8
    logged(page, 'experiment = full_factorial_design({"Temperature": {150, 200}')
    press(page, "Evaluate design", "#toolbar")  # begins with the factors and the model of the design
    analysis_code(page, "experiment.evaluate_design()")
    expect(page.locator("#model-terms")).to_contain_text("Terms: Temperature, Factor 2, Temperature × Factor 2.")


def test_design_a_fraction(page, server):
    press(page, "Design experiment", "#toolbar")
    for _ in range(3):
        press(page, "Add factor")
    press(page, "Fractional factorial")
    expect(page.locator("#design-report")).to_contain_text("Press the number of runs")
    expect(page.locator("[data-runs] small")).to_have_text(["–", "III", "IV", "VI", "–", "–"])
    press(page, "64 runs")
    expect(page.locator("#message")).to_contain_text("no standard fraction with 64 runs for 6 factors")
    press(page, "16 runs")
    expect(page.locator("#design-report")).to_contain_text("Factor 5 = Factor 1 × Factor 2 × Factor 3")
    expect(page.locator("#design-report")).to_contain_text("Factor 1 × Factor 2 can't be told apart from Factor 3 × Factor 5")
    expect(page.locator("#design-report svg")).to_have_count(1)
    press(page, "Remove factor 6")
    press(page, "Remove factor 5")
    expect(page.locator("#design-report")).to_contain_text("Press the number of runs")  # 4 factors have no fraction with 16
    press(page, "Make the table")
    expect(page.locator("#message")).to_contain_text("Press the number of runs")
    assert server.session.workspace.tables == []


def test_design_a_response_surface(page, server):
    press(page, "Design experiment", "#toolbar")
    write(page, "Seed", "1")
    press(page, "On the faces")  # chooses the type as well
    factors = '{"Factor 1": {-1, 1}, "Factor 2": {-1, 1}, "Factor 3": {-1, 1}}'
    design_code(page, f'response_surface_design({factors}, axial: "face", seed: 1, name: "Experiment")')
    expect(page.get_by_label("Center points", exact=True)).to_have_value("4")
    write(page, "Blocks", "2")
    press(page, "For the blocks")
    expect(page.locator("#design-report")).to_contain_text("1.826 from the center")
    write(page, "Distance of the axial points", "1.5")
    design_code(page, f'response_surface_design({factors}, axial: 1.5, blocks: 2, seed: 1, name: "Experiment")')
    press(page, "Box-Behnken")
    expect(page.locator("#design-report")).to_contain_text("can have 1 block")  # the problem is in place of the report
    write(page, "Blocks", "1")
    press(page, "Standard", "#design-side")
    design_code(page, f'response_surface_design({factors}, design: "box_behnken", random_order: false, name: "Experiment")')
    press(page, "Treat factor 1 as groups")
    expect(page.locator("#design-report")).to_contain_text("needs continuous factors")


def test_mistakes_in_a_design_are_explained(page, server):
    press(page, "Design experiment", "#toolbar")
    write(page, "Settings of factor 1", "low, high")
    expect(page.locator("#design-report")).to_contain_text('"low" is not a number')
    write(page, "Settings of factor 1", "1, 2")
    write(page, "Name of factor 2", "Factor 1")
    expect(page.locator("#design-report")).to_contain_text("two factors called Factor 1")
    write(page, "Name of factor 2", "<img src=x onerror=alert(1)>")
    expect(page.locator("#design-report")).to_contain_text("<img src=x")
    assert page.locator("#design img").count() == 0
    write(page, "Blocks", "1.5")
    expect(page.locator("#message")).to_contain_text("Blocks needs a whole number")


def test_the_controls_of_a_design_never_change(page, server):
    """Every control stays where it is, whatever is chosen, and pointing at one shows nothing of its result."""
    press(page, "Design experiment", "#toolbar")
    controls = "[...document.querySelectorAll('#design-side button, #design-side input')].map(b => `${b.getAttribute('aria-label') ?? b.textContent},${b.disabled},${b.offsetParent !== null}`)"
    expect(page.locator("#design-report")).to_contain_text("Full factorial")
    until(page, "!busy")
    before = page.evaluate(controls)
    strip = [re.sub(r"(III|IV|V|–)", "", x) for x in before]
    for name in ("Fractional factorial", "4 runs", "Central composite", "Rotatable", "On the faces", "Box-Behnken", "Standard", "Random", "Full factorial"):
        press(page, name, "#design-side")
        until(page, "!busy")
        assert [re.sub(r"(III|IV|V|–)", "", x) for x in page.evaluate(controls)] == strip
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "design" in r.url else None)
    for button in page.locator("#design-side button").all():
        button.hover()
        button.focus()
    assert asked == []


def test_evaluate_any_table(page, penguins):
    press(page, "Evaluate design", "#toolbar")
    expect(page.locator("#report")).to_contain_text("Press Factor beside each column")
    use(page, "Factor", "species")
    use(page, "Factor", "sex")
    analysis_code(page, 'penguins.evaluate_design({"species", "sex"})')
    use(page, "X × X", "sex")
    use(page, "X × X", "island")
    use(page, "Block", "year")
    use(page, "Response", "body_mass_g")
    analysis_code(page, 'penguins.evaluate_design({"species", "sex", "island"}, interactions: {"sex", "island"}, block: "year", response: "body_mass_g")')
    use(page, "Block", "sex")  # a column has one place at a time
    analysis_code(page, 'penguins.evaluate_design({"species", "island"}, block: "sex", response: "body_mass_g")')
    write(page, "Smallest correlation to list", "0.9")
    analysis_code(page, 'penguins.evaluate_design({"species", "island"}, block: "sex", response: "body_mass_g", high_correlation: 0.9)')
    write(page, "Smallest correlation to list", "3")
    expect(page.locator("#message")).to_contain_text("above 0 and up to 1")
    press(page, "Use the model of the design")
    expect(page.locator("#message")).to_contain_text("was not made as a design in Fly")


def test_the_model_of_a_design(page, server):
    page.fill("#commands", 'd = response_surface_design({"A": {1, 3}, "B": {1, 3}}, blocks: 2, seed: 1, name: "D")\n'
              "d.set_formula(\"Response\", A + B * B + [Standard order] / 50)\nd.evaluate_design(squares: \"A\")")
    press(page, "Run")
    analysis_code(page, 'd.evaluate_design(squares: "A")')
    press(page, "No interactions")
    analysis_code(page, 'd.evaluate_design(interactions: {}, squares: "A")')
    press(page, "Use the model of the design")
    analysis_code(page, "d.evaluate_design()")
    press(page, "Linear model", "#toolbar")
    press(page, "Use the model of the design")
    analysis_code(page, 'd.linear_model("Response", x: {"Block", "A", "B"}, interactions: {"A", "B"}, squares: {"A", "B"})')
    expect(page.locator("#report")).to_contain_text("Test of each term")
