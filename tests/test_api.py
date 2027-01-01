import os
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest

import fly
from fly import StatError, settings
from fly.server import make_server


def test_a_whole_session(api, tmp_path):
    t = api("open", {"path": fly.sample()})
    assert (t["variable"], t["rows"], len(t["columns"])) == ("penguins", 344, 8)
    r = api("tables/penguins/select_rows", {"rows": "body_mass_g > 6000"})["result"]
    assert r["selected"] == 2
    page = api("tables/penguins/rows?start=4&count=2")
    assert page["start"] == 4 and page["rows"][0][:4] == ["Adelie", "Torgersen", None, None] and len(page["rows"]) == 2
    s = api("tables/penguins/summarize", {"columns": "body_mass_g", "by": "species"})["result"]
    assert s["name"] == "penguins summary" and [x["name"] for x in api("tables")] == ["penguins", "penguins summary"]
    d = api("tables/penguins/column_statistics", {"columns": ["year"]})["result"]
    assert dict(zip([c["name"] for c in d["columns"]], d["rows"][0]))["count"] == 344
    assert api("tables/penguins/column_values", {"column": "year", "rows": 1})["result"] == [2007]
    assert api("tables/penguins%20summary/join", {"other": "penguins", "by": "species"})["result"]["rows"] == 344
    api("tables/penguins/save", {"path": str(tmp_path / "p.csv")})
    assert (tmp_path / "p.csv").exists()
    assert "penguins.select_rows(body_mass_g > 6000)" in api("script")["script"]
    api("save_script", {"path": str(tmp_path / "s.fly")})
    assert (tmp_path / "s.fly").read_text() == api("script")["script"]
    assert api("tables/penguins")["unsaved"] is False
    assert api("tables/penguins%20summary")["unsaved"] is True
    api("tables/penguins/close", {})
    assert api("tables/penguins", expect=404)["error"].startswith("There is no open table")


def test_new_table_and_dates(api):
    api("tables", {"name": "t", "columns": {"d": ["x"], "n": [1]}})
    api("tables/t/add_column", {"name": "when", "values": ["2026-01-31"], "type": "date"})
    assert api("tables/t/rows")["rows"] == [["x", 1, "2026-01-31"]]
    api("tables/t/replace_values", {"column": "n", "changes": {"1": "2"}})
    assert api("tables/t/rows")["rows"][0][1] == 2


def test_run(api):
    assert api("run", {"script": 't = table("t", {"x": {1, 2}})\nprint("hi")\nt.row_count'}) == {"output": "hi\n2", "error": None, "line": None}
    r = api("run", {"script": "x = 1\nprint(x)\nnope"})
    assert r["output"] == "1" and r["line"] == 3 and "Nothing is called" in r["error"]
    assert api("run", {"script": "x + 1"})["output"] == "2"
    assert api("run", {"script": 't.sort_rows("x")'})["output"] == ""
    assert api("state")["tables"][0]["variable"] == "t"


def test_a_running_script_can_be_stopped(api):
    result = {}
    thread = threading.Thread(target=lambda: result.update(api("run", {"script": "while true\nend"})))
    thread.start()
    for _ in range(50):
        time.sleep(0.05)
        api("stop", {})
        if not thread.is_alive():
            break
    thread.join(5)
    assert result["error"] == "Stopped."
    assert api("run", {"script": "print(1)"})["output"] == "1"


def test_mistakes(api):
    api("tables", {"name": "t", "columns": {"x": [1]}})
    assert "no command" in api("tables/t/sortt_rows", {}, expect=404)["error"]
    assert "no command" in api("tables/t/_set", {}, expect=404)["error"]
    assert "no setting" in api("tables/t/sort_rows", {"bye": "x"}, expect=400)["error"]
    assert "no column" in api("tables/t/sort_rows", {"by": "y"}, expect=400)["error"]
    api("tables/t/rows?count=99999999", expect=400)
    api("tables/t/rows?start=x", expect=400)
    api("nowhere", expect=404)
    api("tables/t/sort_rows", [1], expect=400)
    api("run", {}, expect=400)
    api("files?folder=/no/such/place", expect=400)


def test_looking_for_files(api, tmp_path):
    (tmp_path / "inside").mkdir()
    (tmp_path / "x.csv").write_text("a\n1\n")
    found = api("files?folder=" + quote(str(tmp_path)))
    assert found["folders"] == ["inside"] and found["files"] == [{"name": "x.csv", "bytes": (tmp_path / "x.csv").stat().st_size}]
    places = api("places")
    assert places[0]["folder"] == str(Path.home().resolve()) and len(places) >= 2
    for place in places[:2]:
        assert api("files?folder=" + quote(place["folder"]))["folder"] == place["folder"]


def test_only_this_computer_with_the_token_is_answered(api):
    api("state", expect=403, Host="evil.example")
    api.token = "wrong"
    api("state", expect=401)
    api("run", {"script": "print(1)"}, expect=401)


def test_catalogue(api):
    c = api("commands")
    names = {x["name"] for x in c["commands"]}
    assert {"select_rows", "summarize", "undo"} <= names
    assert all(x["summary"] for x in c["commands"] + c["functions"])


def test_many_requests_at_once(api):
    api("tables", {"name": "t", "columns": {"x": [0]}})
    threads = [threading.Thread(target=api, args=("tables/t/add_rows", {})) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert api("tables/t")["rows"] == 21


def test_quit(api, server):
    assert api("quit", {}) == {}


def files_in(folder):
    folder.mkdir()
    (folder / "x.csv").write_text("a\n1\n")
    return str(folder.resolve())


def test_open_starts_where_a_file_was_last_opened(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "settings_file", lambda: tmp_path / "settings" / "settings.json")
    one, two = files_in(tmp_path / "one"), files_in(tmp_path / "two")

    def start(remember=True):
        return make_server(remember=remember)

    def now(server):
        return server.session.get(["files"], {})["folder"]

    first = start()
    try:
        assert now(first) == os.path.realpath(os.getcwd())
        first.session.post(["open"], {"path": os.path.join(one, "x.csv")})
        assert now(first) == one
        first.session.get(["files"], {"folder": two})  # only looking doesn't count
        first.session.post(["open"], {"path": fly.sample()})
        with pytest.raises(StatError):
            first.session.post(["open"], {"path": os.path.join(two, "none.csv")})
        assert now(first) == one
    finally:
        first.server_close()

    second, other = start(), start(remember=False)
    try:
        assert now(second) == one and now(other) != one
        second.session.post(["run"], {"script": f'open("{Path(two, "x.csv").as_posix()}")'})
        assert now(second) == two
        shutil.rmtree(two)
        assert now(second) == os.path.realpath(os.getcwd())
    finally:
        second.server_close()
        other.server_close()
    settings.settings_file().write_text("damaged")
    third = start()
    third.server_close()
    assert now(third) == os.path.realpath(os.getcwd())


def test_graphs(api, tmp_path):
    api("tables", {"name": "t", "columns": {"x": [1, 2, 3], "g": ["a", "b", "b"]}})
    made = api("tables/t/graph", {"x": "g"})["result"]
    assert made["svg"].startswith("<svg") and made["graph_type"] == "bars" and made["code"] == 't.graph("g")'
    path = tmp_path / "g.svg"
    assert api("tables/t/save_graph", {"x": "g", "path": str(path)}) == {"saved": True} and path.exists()
    assert api("tables/t/save_graph", {"x": "g", "path": str(path), "replace": False}) == {"saved": False}
    assert "end in .svg" in api("tables/t/save_graph", {"x": "g"}, expect=400)["error"]
    assert "Choose a column" in api("tables/t/graph", {}, expect=400)["error"]
    drawn = api("tables/t/draw_graph", {"x": "x", "graph_type": "bars", "dark": True})
    assert drawn["graph_type"] == "histogram" and drawn["problems"]["bars"] and "#1f232b" in drawn["svg"]
    assert api("tables/t/draw_graph", {"x": "x", "stacked": True})["code"] == 't.graph("x")'
    assert api("run", {"script": 't.graph("x")'})["graph"]["settings"]["x"] == "x"
    assert "graph" not in api("run", {"script": "1"})
    assert {x["name"] for x in api("commands")["graph_types"]} >= {"points", "bars"}


def test_linear_model(api):
    api("tables", {"name": "t", "columns": {"y": [1, 2, 4, 3, 6, 9], "x": [1, 2, 3, 4, 5, 6], "g": list("abaabb")}})
    made = api("tables/t/linear_model", {"y": "y", "x": ["x", "g"], "interactions": [["x", "g"]], "predict": {"x": [2, 3], "g": "a"}})["result"]
    assert made["code"] == 't.linear_model("y", x: {"x", "g"}, interactions: {{"x", "g"}}, predict: {"x": {2, 3}, "g": "a"})'
    assert next(p for p in made["parts"] if p.get("title") == "Predictions")["rows"][1][:2] == [3, "a"]
    shown = api("run", {"script": 't.linear_model("y", x: {"x", "g"}, predict: {"g": "b"})'})["analysis"]
    assert shown["settings"]["predict"] == {"g": "b"} and shown["settings"]["interactions"] == []
    api("tables/t/add_linear_model_columns", {"y": "y", "x": "x"})
    assert "Predicted y" in [c["name"] for c in api("state")["tables"][0]["columns"]]


def test_analyses(api, tmp_path):
    api("tables", {"name": "t", "columns": {"g": ["a", "b", "a", "b"], "x": [1, 2, 3, 5]}})
    made = api("tables/t/two_variable_analysis", {"y": "x", "x": "g"})["result"]
    assert made["code"] == 't.two_variable_analysis("x", x: "g")' and made["markdown"].startswith("# Two variable analysis of t")
    means = next(p for p in made["parts"] if p.get("title") == "Means")
    assert means["columns"][0] == {"name": "group", "heading": "group"} and means["rows"][0][:3] == ["a", 2, 2]
    ask = {"analysis": "one_variable_analysis", "settings": {"columns": ["x", "g"]}}
    drawn = api("tables/t/draw_report", {**ask, "dark": True})
    assert "#1f232b" in drawn["html"] and drawn["graphs"] == [{"x": "x", "separate": False, "graph_type": "auto", "statistic": "mean", "stacked": False, "bin_width": "auto"},
                                                             {**drawn["graphs"][0], "graph_type": "box_plot"}, {**drawn["graphs"][0], "x": "g"}]
    path = tmp_path / "a.md"
    assert api("tables/t/save_report", {**ask, "path": str(path)}) == {"saved": True} and path.exists()
    assert api("tables/t/save_report", {**ask, "path": str(path), "replace": False}) == {"saved": False}
    assert "Send the analysis" in api("tables/t/draw_report", {"analysis": "delete_rows", "settings": {}}, expect=400)["error"]
    assert "no setting" in api("tables/t/draw_report", {**ask, "path": "x"}, expect=400)["error"]
    assert api("run", {"script": 't.one_variable_analysis("x")'})["analysis"] == {
        "table": "t", "analysis": "one_variable_analysis", "settings": {"columns": ["x"], "overlay": None, "test_mean": None, "distributions": None}}
    assert {c["name"] for c in api("commands")["report_commands"]} >= {"add", "save"}


def test_designs(api):
    factors = {"T": [150, 200], "P": [1, 3], "C": ["a", "b"]}
    drawn = api("draw_design", {"design": "fractional_factorial_design", "settings": {"factors": factors, "runs": 4, "seed": 2}})
    assert "Resolution III" in drawn["html"] and drawn["runs"] == 4 and api("state")["tables"] == []
    made = api("designs/fractional_factorial_design", {"factors": factors, "runs": 4, "seed": 2, "name": "D"})
    assert made["rows"] == 4 and made["design"]["generators"] == [["C", ["T", "P"]]] and made["design"]["factors"]["T"] == {"low": 150, "high": 200}
    assert api("state")["script"] == "d = " + drawn["code"].replace("seed: 2", 'seed: 2, name: "D"') + "\n"
    parts = api("tables/d/evaluate_design", {})["result"]["parts"]
    assert next(p for p in parts if p.get("title") == "Runs")["rows"] == [[4, 4, 4, 4, 0, 0]]
    sizes = api("designs/fractional_factorial_sizes", {"factors": 5})
    assert [r[:3] for r in sizes["rows"]] == [[8, "1/4", "III"], [16, "1/2", "V"]]
    assert "no design called" in api("designs/open", {"path": "x"}, expect=404)["error"]
    assert "no design called" in api("draw_design", {"design": "open", "settings": {}}, expect=404)["error"]
    assert "has no setting called" in api("draw_design", {"design": "full_factorial_design", "settings": {"level": 2}}, expect=400)["error"]
    assert "Give the factors" in api("designs/full_factorial_design", {"factors": {}}, expect=400)["error"]
