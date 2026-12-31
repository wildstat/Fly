import re
import xml.etree.ElementTree as ET

import numpy as np
import pytest

import fly
from fly import draw, stats
from fly.graph import GRAPH_TYPES, Drawing
from fly.language import Interpreter

SVG = "{http://www.w3.org/2000/svg}"
# The cars data that come with R: speed, and distance to stop.
SPEED = [4, 4, 7, 7, 8, 9, 10, 10, 10, 11, 11, 12, 12, 12, 12, 13, 13, 13, 13, 14, 14, 14, 14, 15, 15, 15, 16, 16, 17, 17, 17, 18, 18, 18, 18, 19,
         19, 19, 20, 20, 20, 20, 20, 22, 23, 24, 24, 24, 24, 25]
DIST = [2, 10, 4, 22, 16, 10, 18, 26, 34, 17, 28, 14, 20, 24, 28, 26, 34, 34, 46, 26, 36, 60, 80, 20, 26, 54, 32, 40, 32, 40, 50, 42, 56, 76, 84, 36,
        46, 68, 32, 48, 52, 56, 64, 66, 54, 70, 92, 93, 120, 85]


def window(table, **settings):
    return Drawing(table.graph(**settings), selection=True).for_window()


def marks(made):
    """(what it says, which rows) for everything in a picture that answers the pointer."""
    return [(e.get("data-tip"), e.get("data-rows")) for e in ET.fromstring(made["svg"]).iter() if e.get("data-tip")]


# ---------------------------------------------------------------- the arithmetic

@pytest.mark.parametrize("p, df, answer", [(.975, 1, 12.7062047), (.975, 2, 4.3026527), (.975, 10, 2.2281389), (.975, 48, 2.0106348),
                                           (.95, 5, 2.0150484), (.025, 10, -2.2281389), (.975, 100000, 1.9599877), (.5, 3, 0), (.500001, 5, 2.634e-6)])
def test_t_quantiles_match_published_tables(p, df, answer):
    assert stats.t_quantile(p, df) == pytest.approx(answer, abs=1e-6)


def test_line_of_fit_matches_r():
    fit = stats.line_of_fit(np.array(SPEED, float), np.array(DIST, float))
    assert (fit["intercept"], fit["slope"], fit["r_squared"]) == pytest.approx((-17.57909, 3.932409, 0.6510794), abs=1e-5)
    # predict(lm(dist ~ speed, cars), data.frame(speed = 12), interval = "confidence")
    middle = fit["intercept"] + 12 * fit["slope"]
    assert (middle, middle - fit["band"](12), middle + fit["band"](12)) == pytest.approx((29.60981, 24.39514, 34.82448), abs=1e-5)


def test_line_of_fit_of_little_data():
    x = np.array([1.0, 2.0])
    assert stats.line_of_fit(x[:1], x[:1]) is None and stats.line_of_fit(np.ones(3), np.arange(3.0)) is None
    two, flat = stats.line_of_fit(x, x * 2), stats.line_of_fit(np.arange(3.0), np.ones(3))
    assert two["slope"] == 2 and two["band"] is None and flat["slope"] == 0 and flat["r_squared"] is None


def test_smooth_curve_matches_weighted_least_squares():
    x, y = np.array(SPEED, float), np.array(DIST, float)
    at = np.array([4, 9.5, 15, 25])
    for place, found in zip(at, stats.smooth_curve(x, y, at)):
        far = np.abs(x - place)
        reach = np.sort(far)[int(len(x) * 2 / 3 + 1e-5) - 1]
        w = np.sqrt(np.clip(1 - (far / reach) ** 3, 0, None) ** 3)
        answer = np.linalg.lstsq(np.stack([w, w * (x - place)], 1), w * y, rcond=None)[0][0]
        assert found == pytest.approx(answer)
    assert stats.smooth_curve(x, 3 * x + 1, at) == pytest.approx(3 * at + 1)
    assert np.isfinite(stats.smooth_curve(np.array([0.0] * 9 + [1]), np.arange(10.0), np.array([0, .5, 1]))).all()


def test_box():
    b = stats.box(np.array([1, 2, 3, 4, 5, 6, 7, 8, 30.0]))
    assert (b["q1"], b["median"], b["q3"], b["low"], b["high"]) == (3, 5, 7, 1, 8)


@pytest.mark.parametrize("low, high, most, texts", [(0, 10, 5, ["0", "2", "4", "6", "8", "10"][:6]), (0.13, 0.52, 5, ["0.2", "0.3", "0.4", "0.5"]),
                                                    (0, 25000, 3, ["0", "10,000", "20,000"]), (-3, 3, 4, ["-2", "0", "2"])])
def test_number_ticks(low, high, most, texts):
    found = [t for _, t in draw.number_ticks(low, high, most + 1)]
    assert found == texts


@pytest.mark.parametrize("first, last, texts", [
    ("2020-02-10", "2024-03-01", ["2021", "2022", "2023", "2024"]), ("2026-01-15", "2026-05-02", ["2026-02", "2026-03", "2026-04", "2026-05"]),
    ("2026-01-01", "2026-01-28", ["2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26"]), ("2026-01-01", "2026-01-01T04", None)])
def test_date_ticks(first, last, texts):
    low, high = (np.datetime64(x, "s").astype(int) / 86400 for x in (first, last))
    found = draw.date_ticks(low, high, 5)
    assert 1 < len(found) <= 5 and all(low <= x <= high and draw.day_text(x)[:4] == t[:4] for x, t in found)
    assert texts or len({t for _, t in found}) == len(found)
    assert texts is None or [t for _, t in found] == texts


# ---------------------------------------------------------------- choosing the graph

@pytest.mark.parametrize("settings, type", [
    ({"x": "body_mass_g"}, "histogram"), ({"y": "species"}, "bars"), ({"x": "bill_length_mm", "y": "body_mass_g"}, "points"),
    ({"x": "species", "y": "body_mass_g"}, "box_plot"), ({"x": "body_mass_g", "y": "species"}, "box_plot"), ({"x": "species", "y": "island"}, "heatmap"),
    ({"x": "species", "y": "island", "color": "sex"}, "points"), ({"x": "body_mass_g", "color": "year"}, "histogram"),
    ({"x": ["bill_length_mm", "bill_depth_mm"]}, "histogram"), ({"x": "species", "y": ["bill_length_mm", "bill_depth_mm"]}, "box_plot"),
    ({"x": ["species", "body_mass_g"], "separate": True}, "bars, histogram")])
def test_the_type_suits_the_columns(penguins, settings, type):
    assert penguins.graph(**settings).type == type


@pytest.mark.parametrize("settings, message", [
    ({}, "Choose a column for x or y"), ({"x": "bil_length_mm"}, 'Did you mean "bill_length_mm"'), ({"x": "year", "y": "year"}, "different columns"),
    ({"x": [5]}, "name of a column"), ({"color": ["year"], "x": "year"}, "name of one column"), ({"x": "year", "graph_type": "pie"}, "Choose one of"), ({"x": "species", "graph_type": "histogram"}, "A histogram needs"),
    ({"x": "species", "y": "year", "graph_type": "bars", "statistic": "mode"}, "Choose one of"), ({"x": "species", "y": "year", "graph_type": "bars", "stacked": True}, "Only counts and sums"),
    ({"x": "year", "bin_width": 0}, "above 0"), ({"x": "year", "width": 10}, "from 200 to 4000"), ({"x": ["year", "year"]}, "twice"), ({"x": ["year", "species"]}, "can't share the x axis"), ({"x": "year", "y": ["species", "year"]}, '"year" is on both'),
    ({"x": ["year", "body_mass_g", "bill_length_mm"], "y": ["bill_depth_mm", "flipper_length_mm", "species"]}, "share the y axis"),
    ({"x": "species", "y": "island", "color": "sex", "graph_type": "heatmap"}, "take the color column away"),
    ({"x": "species", "y": "island", "overlay": "sex", "graph_type": "heatmap"}, "take the overlay column away"),
    ({"x": "year", "y": ["body_mass_g", "bill_length_mm"], "graph_type": "heatmap"}, "one column on each axis")])
def test_mistakes(penguins, settings, message):
    with pytest.raises(fly.StatError, match=message):
        penguins.graph(**settings)


def test_too_much_to_draw(penguins):
    with pytest.raises(fly.StatError, match="can be 12 panels"):
        penguins.graph("body_mass_g", panels_across="bill_length_mm").svg()
    with pytest.raises(fly.StatError, match="more than 1,000 bars"):
        penguins.graph("body_mass_g", bin_width=.1).svg()
    many = fly.table("many", {"id": [f"n{i}" for i in range(300)]})
    with pytest.raises(fly.StatError, match="300 groups"):
        many.graph("id").svg()
    penguins.exclude_rows("all")
    with pytest.raises(fly.StatError, match="no rows to draw"):
        penguins.graph("body_mass_g").svg()


# ---------------------------------------------------------------- what is drawn

@pytest.mark.parametrize("settings", [
    dict(x="bill_length_mm", y="body_mass_g", graph_type=t, color=c, panels_across=p) for t in ("points", "line_of_fit", "smooth_curve", "line")
    for c in (None, "species", "bill_depth_mm") for p in (None, "island")] + [
    dict(x="species", y="body_mass_g", graph_type=t, color="sex", panels_down="year") for t in ("points", "bars", "box_plot", "line")] + [
    dict(y="species", x="body_mass_g", graph_type=t, color="sex") for t in ("points", "bars", "box_plot")] + [
    dict(x="body_mass_g", y=["bill_length_mm", "bill_depth_mm"], graph_type=t, overlay=o, color=c, separate=e)
    for t in ("points", "line_of_fit", "smooth_curve", "line") for o in (None, "sex") for c in (None, "species", "sex", "year") for e in (False, True)] + [
    dict(x="species", y=["bill_length_mm", "bill_depth_mm"], graph_type=t, overlay=o, color=c, separate=e, statistic="sum", stacked=t == "bars" and e)
    for t in ("bars", "box_plot") for o in (None, "sex", "species") for c in (None, "island", "sex", "year") for e in (False, True)] + [
    dict(y=["bill_length_mm", "bill_depth_mm"], overlay=o, color=c) for o in (None, "sex") for c in (None, "island", "year")] + [
    dict(x="body_mass_g", color="species"), dict(y="body_mass_g"), dict(x="species", color="species"), dict(x="species", y="body_mass_g", graph_type="heatmap")])
def test_every_kind_of_picture_is_sound(penguins, settings):
    penguins.select_rows("1-40")
    plain, made = penguins.graph(**settings).svg(), window(penguins, **settings)
    for text in (plain, made["svg"]):
        ET.fromstring(text)
        assert not re.search(r"\bnan\b|\binf\b", text)
    assert "data-" not in plain
    for _, rows in marks(made):
        if rows:
            assert penguins.find_rows(rows).any()


def counted(table, made):
    """Check that pressing each mark selects as many rows as the mark says it stands for."""
    total = 0
    for tip, rows in marks(made):
        said = re.search(r"([\d,]+) rows?\b", tip)
        if not said:  # a line, or a name in the legend
            continue
        n = int(said.group(1).replace(",", ""))
        hit = table.find_rows(rows)
        assert hit.sum() == n, (tip, rows)
        total += n
    return total


def test_marks_stand_for_the_rows_they_select(penguins):
    penguins.set_column("year", measure="ordinal")
    assert counted(penguins, window(penguins, x="species", color="sex")) == 344
    assert counted(penguins, window(penguins, x="body_mass_g", color="species", panels_across="year")) == 342
    assert counted(penguins, window(penguins, x="bill_length_mm", y="body_mass_g", graph_type="heatmap", panels_down="sex")) == 333
    penguins.delete_rows("is_missing(body_mass_g)")
    assert counted(penguins, window(penguins, x="species", y="body_mass_g", color="sex")) == 342
    assert counted(penguins, window(penguins, y="species", x="body_mass_g", graph_type="bars", color="year")) == 342
    assert counted(penguins, window(penguins, x="year", y="body_mass_g", graph_type="line", color="sex")) >= 342


def test_histogram_edges_are_exact():
    t = fly.table("t", {"x": [i / 10 for i in range(31)]})  # 0.1 * 3 is not 0.3 to a computer
    made = window(t, x="x", bin_width=0.1)
    assert counted(t, made) == 31 and all(tip.startswith("1 row\n") for tip, _ in marks(made))
    assert counted(t, window(t, x="x")) == 31


def test_bars_show_the_statistic(penguins):
    tips = [t for t, _ in marks(window(penguins, x="species", y="body_mass_g", graph_type="bars"))]
    assert tips[0] == "mean of body_mass_g 3700.66\nspecies: Adelie\n151 rows"  # as published with the palmerpenguins package
    tips = [t for t, _ in marks(window(penguins, x="species", y="body_mass_g", graph_type="bars", statistic="median"))]
    assert tips[2].startswith("median of body_mass_g 5000\n")


def test_dates():
    t = fly.table("t", {"day": [f"2026-0{1 + i // 28}-{i % 28 + 1:02}" for i in range(112)], "x": list(range(112))})
    t.set_column("day", type="date")
    made = window(t, x="day")
    assert counted(t, made) == 112
    made = window(t, x="day", y="x", graph_type="line_of_fit")
    assert "for each day of day" in made["details"][0] and made["frames"][0]["pairs"][0]["x"]["date"]
    assert counted(t, window(t, x="day", y="x", graph_type="heatmap")) == 112


def test_excluded_and_missing_rows_are_left_out(penguins):
    penguins.exclude_rows('species = "Gentoo"')
    made = window(penguins, x="species", y="body_mass_g", graph_type="points")
    assert len(made["spots"]["row"]) == 151 + 68 and made["notes"] == ["1 row is left out because of a missing value."]
    assert made["frames"][0]["pairs"][0]["x"]["levels"] == ['"Adelie"', '"Chinstrap"']


def test_colors_belong_to_values(penguins):
    def color(name):
        svg = ET.fromstring(window(penguins, x="species", color="species")["svg"])
        return next(e.get("fill") for e in svg.iter(f"{SVG}rect") if name in (e.get("data-tip") or "") and "rows" in e.get("data-tip"))
    before = color("Gentoo")
    penguins.exclude_rows('species = "Adelie"')
    assert color("Gentoo") == before


def test_many_colors_and_awkward_names():
    t = fly.table("t", {"a <b> & \"c\"": [f"<{i}>" for i in range(12)] * 2, "in": list(range(24))})
    made = window(t, x="in", y=None, color='a <b> & "c"')
    assert "The others are gray" in made["notes"][0]
    others = next(rows for tip, rows in marks(made) if tip.startswith("5 others"))
    assert t.find_rows(others).sum() == 10
    assert counted(t, window(t, x='a <b> & "c"')) == 24
    ET.fromstring(fly.table("t", {"x\x01y": [1, 2]}).graph("x\x01y").svg())


def test_values_that_never_change():
    t = fly.table("t", {"x": [5, 5, 5], "y": [1, 2, 3], "g": ["a", "a", "a"], "z": [0, 0, 0], "tiny": [1e-9, 2e-9, 3e-9]})
    for settings in ({"x": "x"}, {"x": "x", "y": "y"}, {"x": "g", "y": "x"}, {"x": "g", "y": "z", "graph_type": "bars"}, {"x": "z", "y": "x", "graph_type": "heatmap"},
                     {"x": "tiny", "y": "y"}, {"x": "tiny"}, {"x": "y", "color": "x", "graph_type": "points"}):
        assert "nan" not in t.graph(**settings).svg()
    assert "no line" in window(t, x="x", y="y", graph_type="line_of_fit")["notes"][0]
    assert "no curve" in window(t, x="x", y="y", graph_type="smooth_curve")["notes"][0]


def test_stacked_bars_reach_the_totals(penguins):
    made = window(penguins, x="species", color="sex", stacked=True)
    bars = [e for e in ET.fromstring(made["svg"]).iter(f"{SVG}rect") if "Adelie" in (e.get("data-tip") or "")]
    places = sorted((float(b.get("y")), float(b.get("height"))) for b in bars)
    assert len(places) == 3 and all(y + tall == pytest.approx(following, abs=.1) for (y, tall), (following, _) in zip(places, places[1:]))


# ---------------------------------------------------------------- overlay and color

def fills(made, about):
    """The colors of the bars and boxes whose words include some text, from the bottom of the drawing order up."""
    return [e.get("fill") for e in ET.fromstring(made["svg"]).iter(f"{SVG}rect") if about in (e.get("data-tip") or "") and "Click" not in e.get("data-tip")]


def test_overlay_splits_and_color_does_not(penguins):
    settings = {"x": "bill_length_mm", "y": "bill_depth_mm", "graph_type": "line_of_fit"}
    one, split = window(penguins, **settings, color="species"), window(penguins, **settings, overlay="species")
    assert len(one["details"]) == 1 and "342 rows" in one["details"][0] and "on overlay as well" in one["notes"][-1]
    assert [d.split(":")[0] for d in split["details"]] == ["Adelie", "Chinstrap", "Gentoo"] and "151 rows" in split["details"][0]
    # with both, each line still covers its group, and its color is the one that all its rows share
    both = window(penguins, **settings, overlay="species", color="species")
    assert both["svg"] == split["svg"]
    assert window(penguins, **settings, overlay="species", color="sex")["details"] == split["details"]


def test_color_of_bars_and_boxes(penguins):
    blue, orange, green = draw.COLORS[False]["groups"][:3]
    gray = draw.COLORS[False]["other"]
    counts = window(penguins, x="species", color="sex")  # one bar each, shared out between the colors
    assert fills(counts, "Gentoo") == [blue, orange, gray] and counted(penguins, counts) == 344
    side_by_side = window(penguins, x="species", overlay="sex", color="island")
    assert counted(penguins, side_by_side) == 344 and set(fills(side_by_side, "Gentoo")) == {blue}
    means = window(penguins, x="species", y="body_mass_g", graph_type="bars", color="island")
    assert fills(means, "Adelie") == [gray] and fills(means, "Chinstrap") == [orange] and fills(means, "Gentoo") == [blue]
    boxes = window(penguins, x="species", y="body_mass_g", overlay="sex", color="species")
    assert set(fills(boxes, "species: Chinstrap") + fills(boxes, "species: Gentoo")) == {orange, green}


def test_color_by_an_amount(penguins):
    made = window(penguins, x="species", y="body_mass_g", graph_type="bars", color="flipper_length_mm")
    tips = [t for t, _ in marks(made)]
    assert "mean of flipper_length_mm: 217.187" in tips[2]  # as published with the palmerpenguins package
    assert len(set(fills(made, "rows"))) == 3
    lone = fly.table("t", {"g": ["a", "b"], "x": [1, 2], "c": [None, 5]})
    assert fills(window(lone, x="g", y="x", graph_type="bars", color="c"), "g: a") == [draw.COLORS[False]["other"]]


def test_many_overlays():
    t = fly.table("t", {"g": [f"g{i % 12:02}" for i in range(60)], "x": list(range(60)), "y": list(range(60)), "id": [f"n{i}" for i in range(60)]})
    made = window(t, x="x", y="y", overlay="g", graph_type="line_of_fit")
    assert len(made["details"]) == 12 and "12 groups" in made["notes"][-1]  # each has a line, though five share a color
    assert next(t.find_rows(rows).sum() for tip, rows in marks(made) if tip.startswith("5 others")) == 25
    big = fly.table("big", {"g": [f"n{i}" for i in range(101)], "x": list(range(101))})
    with pytest.raises(fly.StatError, match="overlay can show 100"):
        big.graph("x", overlay="g").svg()


# ---------------------------------------------------------------- several columns

BILL = ["bill_length_mm", "bill_depth_mm"]


def test_several_columns_in_one_graph(penguins):
    penguins.set_column("year", measure="ordinal")
    made = window(penguins, x="body_mass_g", y=BILL, graph_type="line_of_fit")
    alone = [window(penguins, x="body_mass_g", y=y, graph_type="line_of_fit")["details"][0] for y in BILL]
    assert made["details"] == alone and len(made["frames"]) == 1 and len(made["spots"]["row"]) == 684
    assert [p["y"]["name"] for p in made["frames"][0]["pairs"]] == BILL
    assert counted(penguins, window(penguins, x=BILL)) == 684
    assert counted(penguins, window(penguins, x=BILL, overlay="species", color="sex", panels_across="year")) == 684
    penguins.delete_rows("is_missing(body_mass_g)")
    assert counted(penguins, window(penguins, x="species", y=BILL, graph_type="bars", overlay="sex")) == 684
    assert counted(penguins, window(penguins, x="species", y=BILL, overlay="species")) == 684


def test_missing_values_are_left_out_for_each_pair():
    t = fly.table("t", {"x": [1, 2, 3, 4], "a": [1, None, 3, 4], "b": [None, None, 3, 4]})
    made = window(t, x="x", y=["a", "b"])
    assert made["spots"]["row"] == [1, 3, 4, 3, 4]
    assert made["notes"] == ["a: 1 row is left out because of a missing value.", "b: 2 rows are left out because of a missing value."]


def test_separate_graphs(penguins):
    made = window(penguins, x=[*BILL, "species"], y=["body_mass_g", "flipper_length_mm"], separate=True, color="sex")
    assert made["graph_type"] == "points, box_plot" and len(made["frames"]) == 6
    assert len({(round(f["left"]), round(f["top"])) for f in made["frames"]}) == 6
    lows = [f["pairs"][0]["y"]["low"] for f in made["frames"]]
    assert lows[0] > 2000 and lows[3] < 200  # each graph has axes of its own
    assert made["svg"].count(">male<") == 1  # and they share a legend
    ids = re.findall(r'id="([^"]+)"', made["svg"])
    assert len(set(ids)) == len(ids) == 6
    # what is drawn is what each graph would be alone
    alone = window(penguins, x="bill_depth_mm", y="flipper_length_mm", color="sex")
    inside = [e for e in ET.fromstring(made["svg"]).iter() if e.get("id", "").startswith("panel-4-0-")]
    assert inside and made["frames"][4]["pairs"] == alone["frames"][0]["pairs"]
    assert counted(penguins, window(penguins, x=["species", "island", "body_mass_g"], separate=True)) == 344 * 2 + 342
    assert window(penguins, x="species", separate=True)["svg"] == window(penguins, x="species")["svg"]


def test_separate_heatmaps_keep_their_own_counts(penguins):
    made = window(penguins, x="species", y=["sex", "island"], separate=True)
    assert made["graph_type"] == "heatmap" and made["svg"].count(">count<") == 2


def test_limits_on_several_columns():
    t = fly.table("t", {f"c{i}": [1, 2, 3 + i] for i in range(40)})
    t.graph([f"c{i}" for i in range(8)]).svg()
    with pytest.raises(fly.StatError, match="can show 8 pairs"):
        t.graph([f"c{i}" for i in range(3)], ["c5", "c6", "c7"])
    with pytest.raises(fly.StatError, match="36 separate graphs"):
        t.graph([f"c{i}" for i in range(37)], separate=True)
    with pytest.raises(fly.StatError, match="not enough room"):
        t.graph([f"c{i}" for i in range(30)], separate=True, width=300, height=200).svg()


def test_a_graph_follows_its_table(penguins):
    g = penguins.graph("species")
    before = g.svg()
    penguins.exclude_rows('species = "Adelie"')
    assert g.svg() != before
    assert penguins.graph("species").svg() == penguins.graph("species").svg()


def test_large_table():
    r = np.random.default_rng(1)
    t = fly.table("t", {"x": r.normal(size=100_000), "y": r.normal(size=100_000)})
    for type in ("points", "line_of_fit", "smooth_curve", "heatmap"):
        assert len(t.graph("x", "y", graph_type=type).svg()) < 3_000_000


# ---------------------------------------------------------------- scripts and Python

def test_in_a_script(tmp_path, monkeypatch):
    opened, shown, i = [], [], Interpreter(write=lambda x: shown.append(x))
    monkeypatch.setattr("webbrowser.open", opened.append)
    path = (tmp_path / "g.svg").as_posix()
    i.run(f't = table("t", {{"x": {{1, 2, 3}}, "y": {{2, 4, 6}}}})\ng = t.graph("x", y: "y", graph_type: "line_of_fit")\nprint(g)\ng.save("{path}")\ng.show()')
    assert shown == ["Graph of t: line of fit, x x, y y\ny = 0 + 2 × x, R² 1.000, 3 rows"]
    assert ET.parse(path).getroot().tag == f"{SVG}svg" and opened[0].startswith("file:")
    assert i.workspace.log[1:] == [f't.graph("x", y: "y", graph_type: "line_of_fit").save("{path}")']
    again = Interpreter()
    (tmp_path / "g.svg").unlink()
    again.run(i.workspace.script)
    assert (tmp_path / "g.svg").exists()


@pytest.mark.parametrize("script, message", [("g.svae(\"x\")", 'Did you mean "save"'), ('g.save("g.png")', "end in .svg"), ("g.save()", "path"), ("g + 1", "a graph"),
                                             ("g.name", "a graph"), ('g.save("/no/such/folder/g.svg")', "Can't save"), ("t.graph(formula(x))", "can't be a formula")])
def test_mistakes_in_scripts(script, message):
    with pytest.raises(fly.StatError, match=message):
        Interpreter().run(f't = table("t", {{"x": {{1, 2}}}})\ng = t.graph("x")\n{script}')


def test_python(penguins):
    g = penguins.graph("species", y="body_mass_g")
    assert isinstance(g, fly.Graph) and g.svg().startswith("<svg") and g.code == 'penguins.graph("species", y: "body_mass_g")'
    assert penguins.log == [f"penguins = open({fly.commands.code(fly.sample())})"]  # looking at a graph is not recorded


def test_every_type_is_documented():
    from fly.commands import COMMANDS
    said = next(p["description"] for p in COMMANDS["graph"].parameters if p["name"] == "graph_type")
    assert all(f'"{t}"' in said for t in GRAPH_TYPES)


def test_several_columns_in_a_script():
    shown = []
    Interpreter(write=shown.append).run('t = table("t", {"a": {1, 2}, "b": {3, 4}, "g": {"p", "q"}})\nprint(t.graph({"a", "b"}, overlay: "g"))')
    assert shown[0].startswith("Graph of t: histogram, x a and b, overlay g")
