"""The evaluation of designs, compared with published alias tables and with R."""

import itertools
import random

import numpy as np
import pytest

import fly
from fly.design_evaluation import DesignEvaluation, Effects
from fly.errors import StatError
from fly.report import Report
from fly.server import plain


def two(names):
    return {n: [-1, 1] for n in names}


def rows(report, title):
    t = report.output_table(title)
    return list(zip(*(t.column_values(c) for c in t.column_names[1:])))


def words(report):
    return report.text()


def precision(report):
    return {r[0]: r[1:] for r in rows(report, "Precision of the estimates")}


def alias_groups(table):
    return {frozenset((a, *b.split(", "))) for a, b in rows(table.evaluate_design(), "Effects that can't be told apart")}


def groups(text):
    """Published groups such as "AB CD, AC BD", with the names this program gives."""
    return {frozenset(" × ".join(w) for w in g.split()) for g in text.split(", ")}


@pytest.mark.parametrize("names, runs, published", [
    ("ABC", 4, "A BC, B AC, C AB"),
    ("ABCD", 8, "AB CD, AC BD, AD BC"),
    # Montgomery (2012), table 8.8: 2^(6-2) with E = ABC and F = BCD
    ("ABCDEF", 16, "AB CE, AC BE, AD EF, AE BC DF, AF DE, BD CF, BF CD"),
    # Montgomery (2012), 2^(7-4) with D = AB, E = AC, F = BC and G = ABC
    ("ABCDEFG", 8, "A BD CE FG, B AD CF EG, C AE BF DG, D AB CG EF, E AC BG DF, F BC AG DE, G CD BE AF"),
    # 2^(5-2) with D = AB and E = AC
    ("ABCDE", 8, "A BD CE, B AD, C AE, D AB, E AC, BC DE, BE CD")])
def test_alias_groups_are_the_published_ones(names, runs, published):
    assert alias_groups(fly.fractional_factorial_design(two(names), runs, seed=1)) == groups(published)


def test_resolution_five_has_no_alias_groups():
    r = fly.fractional_factorial_design(two("ABCDE"), 16, seed=1).evaluate_design()
    assert "No two effects of the kinds looked at here are completely mixed up" in words(r)
    assert "nothing is left to estimate error" in words(r)


def test_center_points_show_bending_but_not_of_what():
    r = fly.full_factorial_design({"A": [0, 10], "B": [0, 4]}, center_points=3, seed=1).evaluate_design()
    assert rows(r, "Effects that can't be told apart") == [("A²", "B²")]
    assert rows(r, "Runs") == [(7, 5, 4, 4, 3, 2)]
    assert ("Intercept", "A²", pytest.approx(4 / 7)) in rows(r, "Bias from effects outside the model")


def test_interactions_mixed_up_with_blocks():
    t = fly.full_factorial_design(two("ABC"), blocks=4, seed=1)
    assert t.design["interactions"] == [] and rows(t.evaluate_design(), "Effects that can't be told apart") == [("Block", "A × B, A × C, B × C")]
    t = fly.full_factorial_design(two("ABCD"), blocks=4, seed=1)
    assert len(t.design["interactions"]) == 5  # all but the one that is lost to the blocks
    r = t.evaluate_design()
    assert rows(r, "Design")[-1][0] == "Mixed up with blocks" and None not in [x[0] for x in precision(r).values()]


def test_plackett_burman():
    """In the 12 run design of Plackett and Burman (1946), a main effect has a correlation of 1/3 with each interaction without it."""
    first = [1, 1, -1, 1, 1, 1, -1, -1, -1, 1, -1]
    x = np.array([np.roll(first, i) for i in range(11)] + [[-1] * 11])
    t = fly.table("pb", {f"x{i}": x[:, i].tolist() for i in range(11)})
    r = t.evaluate_design(t.column_names, high_correlation=0.3)
    found = {(a, b): x for a, b, *x in rows(r, "Correlations between effects")}
    assert found["main effects", "main effects"] == [55, 0, 0, 0]
    pairs, average, largest, high = found["main effects", "interactions"]
    assert (pairs, largest, high) == (11 * 55, pytest.approx(1 / 3), 11 * 45) and average == pytest.approx(45 / 55 / 3)
    bias = rows(r, "Bias from effects outside the model")
    assert all(abs(b) == pytest.approx(1 / 3) for _, _, b in bias) and "there are 495 effects" in words(r).lower()


def test_supersaturated_design():
    """Half of a 24 run Hadamard matrix, as Lin (1993) makes them: 22 factors in 12 runs.

    The average square of the products of its columns is n²(m - n + 1) / ((m - 1)(n - 1)), the least that is possible (Nguyen, 1996).
    """
    squares = {i * i % 23 for i in range(1, 23)}
    core = np.array([[1 if i == j or (j - i) % 23 in squares else -1 for j in range(23)] for i in range(23)])
    whole = np.vstack([np.ones(23, int), -core])  # the matrix of Paley (1933), without its column of ones
    assert (whole.T @ whole == 24 * np.eye(23)).all()
    half = whole[whole[:, 0] == 1][:, 1:]
    t = fly.table("s", {f"x{i}": half[:, i].tolist() for i in range(22)})
    size = np.abs(DesignEvaluation(t, t.column_names).effects.correlations[:22, :22][np.triu_indices(22, 1)])
    assert (size ** 2).mean() * 144 == pytest.approx(144 * 11 / (21 * 11)) and size.max() == pytest.approx(1 / 3)
    r = t.evaluate_design(t.column_names)
    assert "supersaturated for the model: it has more parameters (23) than runs (12)" in words(r)
    assert rows(r, "Runs")[0][3:5] == (12, 0) and rows(r, "Correlations between effects")[0][4] == pytest.approx(1 / 3)
    assert "Relative variance of the predictions" not in words(r)


def test_central_composite_agrees_with_r():
    """R: solve(crossprod(X)) and solve(cor(X)) for ccd(3, n0 = c(6, 0)) of rsm, and the mean of 400,000 random points."""
    r = fly.response_surface_design({"A": [150, 200], "B": [10, 30], "C": [1, 2]}, center_points=6, seed=1).evaluate_design()
    found = precision(r)
    assert found["Intercept"][0] == pytest.approx(.4079, abs=1e-4) and found["A"] == pytest.approx((.2706, 1), abs=1e-4)
    assert found["B²"] == pytest.approx((.2634, 1.0183), abs=1e-4) and found["A × C"] == pytest.approx((.3536, 1), abs=1e-4)
    variance = [x for _, x in rows(r, "Relative variance of the predictions")]
    assert variance[:2] == pytest.approx([.16634, .2138], abs=2e-4)


def test_box_behnken_in_blocks_agrees_with_r():
    r = fly.response_surface_design(two("ABCD"), design="box_behnken", blocks=3, center_points=1, seed=1).evaluate_design()
    found = precision(r)
    assert [found[k][0] for k in ("Intercept", "Block", "A", "D²", "B × C")] == pytest.approx([.57735, .27217, .28868, .43301, .5], abs=1e-4)
    assert found["D²"][1] == pytest.approx(1.25) and found["Block"][1] == pytest.approx(1)


def unbalanced():
    t = fly.table("g", {"T": [1, 2, 3] * 6, "Cat": [c for c in "abc" for _ in range(3)] * 2, "B": ["x"] * 9 + ["y"] * 9})
    t.exclude_rows([1, 2, 5, 15])
    return t


def test_groups_agree_with_r():
    """R: contr.sum for Cat and solve(crossprod(X)); cancor for the correlations; determinants of cor(X) for the inflation."""
    t = unbalanced()
    e = DesignEvaluation(t, ["T", "Cat", "B"], [["T", "Cat"]])
    r = Report("x", e.parts())
    found = precision(r)
    assert [x[0] for x in found.values()] == pytest.approx([.28622, .34111, .43303, .29089, .48453], abs=1e-4)
    assert [x[1] for x in list(found.values())[1:]] == pytest.approx([1.16356, 1.11801, 1.16044, 1.07019], abs=1e-4)
    size = dict(zip(itertools.combinations(e.labels, 2), e.effects.correlations[np.triu_indices(len(e.labels), 1)]))
    assert [abs(size[k]) for k in (("T", "Cat"), ("T", "B"), ("Cat", "T × Cat"), ("Cat", "T²"))] == pytest.approx([.22361, .17078, .19365, .09129], abs=1e-4)
    bias = {(a, b): x for a, b, x in rows(r, "Bias from effects outside the model")}
    assert [bias[k] for k in (("T", "T²"), ("B", "T × B"))] == pytest.approx([-.03730, .06154], abs=1e-4)
    assert abs(bias["Cat", "T²"]) == pytest.approx(.07615, abs=1e-4)


def test_the_coding_of_groups_makes_no_difference():
    rng = np.random.default_rng(3)
    group, x = rng.integers(0, 4, 30), rng.normal(size=30)
    first = np.eye(4)[group][:, 1:]
    other = first @ rng.normal(size=(3, 3)) + 2
    a, b = (Effects(np.column_stack([np.ones(30), m, x]), [slice(1, 4), slice(4, 5)]).correlations[0, 1] for m in (first, other))
    fitted = np.column_stack([np.ones(30), first])
    left = x - fitted @ np.linalg.lstsq(fitted, x, rcond=None)[0]
    assert a == pytest.approx(b) and a == pytest.approx(np.sqrt(1 - left @ left / ((x - x.mean()) ** 2).sum()))


def test_the_same_answer_from_a_file(tmp_path):
    t = fly.response_surface_design({"A": [150, 200], "B": [10, 30]}, blocks=2, center_points=3, seed=1)
    wanted = plain(t.evaluate_design().describe())["parts"]
    t.save(tmp_path / "d.flytable")
    assert plain(fly.open(tmp_path / "d.flytable").evaluate_design().describe())["parts"] == wanted
    t.save(tmp_path / "d.csv")  # which keeps only the values, so the low and high are given
    r = fly.open(tmp_path / "d.csv").evaluate_design({"A": [150, 200], "B": [10, 30]}, interactions="all", squares="all", block="Block")
    for title in ("Runs", "Correlations between effects", "Precision of the estimates", "Relative variance of the predictions"):
        assert rows(r, title) == rows(t.evaluate_design(), title)
    t = fly.fractional_factorial_design(two("ABCDEF"), 16, seed=1)
    t.save(tmp_path / "f.csv")
    opened = fly.open(tmp_path / "f.csv").evaluate_design(list("ABCDEF"))
    assert plain(opened.describe())["parts"] == plain(t.evaluate_design().describe())["parts"][2:]  # without how it was made


def test_runs_that_were_lost():
    t = fly.full_factorial_design(two("AB"), responses="Yield", replicates=2, seed=1)
    t.set_cells(1, "Yield", [[x] for x in (5, 6, 7, None, 4, 3, 2, 1)])
    r = t.evaluate_design(response="Yield")
    assert rows(r, "Runs")[0][0] == 7 and "8 runs, and 7 are used here" in words(r) and "1 row is left out" in words(r)
    t.exclude_rows("B = 1")
    r = t.evaluate_design()
    assert "B and A × B never" not in words(r) and "B never changes in these runs" in words(r)
    assert precision(r)["B"] == (None, None) and precision(r)["A"][0] is None
    assert "can't estimate every effect" in words(r)


def test_settings():
    t = fly.response_surface_design(two("ABC"), seed=1)
    assert t.evaluate_design().code == "response_surface.evaluate_design()"
    r = t.evaluate_design(interactions=[["A", "B"]], squares=[])
    assert list(precision(r)) == ["Intercept", "A", "B", "C", "A × B"]
    assert r.code.endswith('evaluate_design(interactions: {{"A", "B"}}, squares: {})')
    assert r.analysis[1]["factors"] == ["A", "B", "C"]
    assert list(precision(t.evaluate_design("A"))) == ["Intercept", "A"]


@pytest.mark.parametrize("settings, message", [
    ({}, "was not made as a design in Fly, so choose the columns"), ({"factors": []}, "at least one factor"),
    ({"factors": ["T", "T"]}, "twice"), ({"factors": "Z"}, 'no column called "Z"'), ({"factors": ["T"], "block": "T"}, "only one of them"),
    ({"factors": ["T"], "squares": "Cat"}, "not in"), ({"factors": ["T", "Cat"], "squares": "Cat"}, "groups, which have no square"),
    ({"factors": ["B"], "high_correlation": 2}, "above 0 and at most 1"), ({"factors": {"T": [1, 1]}}, "two different numbers"),
    ({"factors": {"T": 5}}, "needs the low and high"), ({"factors": ["T"], "interactions": ["T", "B"]}, "not in"),
    ({"factors": ["T"], "block": "B", "response": "B"}, "must be different"),
])
def test_mistakes_are_explained(settings, message):
    with pytest.raises(StatError, match=message):
        unbalanced().evaluate_design(**settings)


def test_two_settings_have_no_square():
    t = fly.table("t", {"a": [1, 2, 1, 2], "b": [1, 1, 2, 2]})
    with pytest.raises(StatError, match="fewer than three different settings"):
        t.evaluate_design(["a", "b"], squares="a")
    assert "a and b have fewer than three settings" in words(t.evaluate_design(["a", "b"], squares="all"))


def test_large_designs(tmp_path):
    pick = random.Random(1)
    t = fly.table("large", {f"x{i}": [pick.choice((-1, 0, 1)) for _ in range(40)] for i in range(30)})
    r = t.evaluate_design(t.column_names, interactions="all", squares="all")  # 495 effects
    assert "these are the 100 largest" in words(r) and len(r.pictures) == 0
    r = t.evaluate_design(t.column_names)
    assert len(r.pictures) == 1 and len(r.pictures[0].svg()) < 400_000
    t = fly.table("wide", {f"x{i}": [pick.choice((-1, 1)) for _ in range(40)] for i in range(60)})
    assert "too many possible effects" in words(t.evaluate_design(t.column_names))
    r.save(tmp_path / "r.md")
    assert (tmp_path / "r_pictures" / "graph_1.svg").read_text(encoding="utf-8").startswith("<svg")
    r.save(tmp_path / "r.html")


def test_names_are_never_code():
    t = fly.full_factorial_design({"<b>x</b>": [1, 2], "y": ["<i>", "&"]}, seed=1)
    html = t.evaluate_design().html()
    assert "<b>x" not in html and "&lt;b&gt;x" in html
