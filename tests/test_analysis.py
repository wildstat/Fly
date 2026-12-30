"""The arithmetic is compared with results that R gives for data that come with it."""

import math

import numpy as np
import pytest
from test_graph import DIST, SPEED

import fly
from fly import analysis, distributions

# Extra sleep with two drugs, and the weight of plants with three treatments. Both come with R.
SLEEP = [np.array([.7, -1.6, -.2, -1.2, -.1, 3.4, 3.7, .8, 0, 2]), np.array([1.9, .8, 1.1, .1, -.1, 4.4, 5.5, 1.6, 4.6, 3.4])]
PLANTS = {"ctrl": [4.17, 5.58, 5.18, 6.11, 4.50, 4.61, 5.17, 4.53, 5.33, 5.14], "trt1": [4.81, 4.17, 4.41, 3.59, 5.87, 3.83, 6.03, 4.89, 4.32, 4.69],
          "trt2": [6.31, 5.12, 5.54, 5.50, 5.37, 5.29, 4.92, 6.15, 5.80, 5.26]}
# Cars from 1974: weight, and whether the gears are manual
WEIGHT = [2.62, 2.875, 2.32, 3.215, 3.44, 3.46, 3.57, 3.19, 3.15, 3.44, 3.44, 4.07, 3.73, 3.78, 5.25, 5.424, 5.345, 2.2, 1.615, 1.835, 2.465, 3.52,
          3.435, 3.84, 3.845, 1.935, 2.14, 1.513, 3.17, 2.77, 3.57, 2.78]
MANUAL = [1, 1, 1, *[0] * 14, 1, 1, 1, *[0] * 5, *[1] * 7]


def rows(parts, title):
    """The rows of one output table, as dictionaries."""
    parts = getattr(parts, "parts", parts)
    return [dict(zip([c.name for c in t.columns], r)) for t in parts if getattr(t, "title", None) == title for r in t.rows]


def words(parts):
    return " ".join(x.text for x in getattr(parts, "parts", parts) if isinstance(x, analysis.Words))


def near(found, answer, by=1e-4):
    assert found == pytest.approx(answer, rel=by, abs=1e-9)


# ---------------------------------------------------------------- distributions

@pytest.mark.parametrize("found, answer", [
    (distributions.t_two_sided(2.228138852, 10), .05), (distributions.t_two_sided(40, 48), 1.36158e-38), (distributions.t_two_sided(0, 5), 1),
    (distributions.f_upper(4.102821015, 2, 10), .05), (distributions.f_upper(0, 2, 10), 1), (distributions.f_upper(math.inf, 2, 10), 0),
    (distributions.chi_square_upper(3.841458821, 1), .05), (distributions.chi_square_upper(18.30703805, 10), .05), (distributions.chi_square_upper(0, 3), 1),
    (distributions.chi_square_upper(200, 1), 2.088488e-45), (distributions.normal_two_sided(1.959963985), .05),
    (distributions.studentized_range_quantile(.95, 3, 10), 3.877676), (distributions.studentized_range_quantile(.95, 5, 60), 3.977),
    (distributions.studentized_range_quantile(.95, 2, 7), 2.364624 * 2 ** .5), (distributions.studentized_range_upper(math.inf, 3, 10), 0)])
def test_distributions_match_published_tables(found, answer):
    near(found, answer, 3e-4)


# ---------------------------------------------------------------- one variable

def test_describing_amounts():
    x = SLEEP[1] - SLEEP[0]
    near(list(rows(analysis.describe_amounts(x, 3), "Statistics")[0].values()), [10, 3, 1.58, 1.229995, .3889587, .7001142, 2.4598858])
    test = rows(analysis.describe_amounts(x, 0, 0), "Test of the mean")[0]
    near([test["t"], test["df"], test["p_value"]], [4.062128, 9, .002832890])
    near(list(rows(analysis.describe_amounts(np.array(DIST, float)), "Quantiles")[0].values()), [2, 26, 36, 56, 120])


def test_describing_few_amounts():
    one = analysis.describe_amounts(np.array([5.0]), 0, 4)
    assert rows(one, "Statistics")[0]["sd"] is None and "can't be tested" in words(one)
    assert "can't be tested" in words(analysis.describe_amounts(np.ones(4), 0, 0))


def test_frequencies():
    # prop.test(15, 50, correct = FALSE)
    first, never = rows(analysis.frequencies([("a", 15), ("b", 35)]), "Frequencies")[0], rows(analysis.frequencies([("a", 0), ("b", 9)]), "Frequencies")
    near(list(first.values())[1:], [15, 30, 19.10318, 43.75033], 1e-3)
    assert never[0]["lower"] == 0 and never[1]["upper"] == 100


# ---------------------------------------------------------------- two variables

def test_line_of_fit():
    found = analysis.line_of_fit(np.array(SPEED, float), np.array(DIST, float))
    intercept, slope = rows(found, "Estimates")
    near(list(intercept.values())[2:], [-17.5791, 6.7584, -2.601, .0123, -31.167850, -3.990340], 2e-3)
    near(list(slope.values())[2:], [3.9324, .4155, 9.464, 1.489836e-12, 3.096964, 4.767853], 2e-4)
    near(list(rows(found, "Fit")[0].values())[1:], [50, 2, .8068949, .6510794, .6438102, 15.37959])


def test_lines_through_little_data():
    x = np.arange(3.0)
    assert "No line can be fitted" in words(analysis.line_of_fit(np.ones(3), x))
    assert "only two rows" in words(analysis.line_of_fit(x[:2], x[:2]))
    for y in (3 * x + .1, np.ones(3)):  # exactly on a line, and flat
        exact = analysis.line_of_fit(x, y)
        assert "Every point is on the line" in words(exact) and rows(exact, "Estimates")[1]["p_value"] is None


def test_two_means():
    welch, equal = (rows(analysis.compare_means(SLEEP, ["1", "2"], e), "Differences between means")[0] for e in (False, True))
    near([welch[k] for k in ("difference", "t", "df", "p_value", "lower", "upper")], [-1.58, -1.8608, 17.776, .07939, -3.3654832, .2054832])
    near([equal[k] for k in ("t", "df", "p_value", "lower", "upper")], [-1.8608, 18, .07919, -3.363874, .203874])


def test_several_means():
    groups, labels = [np.array(x) for x in PLANTS.values()], list(PLANTS)
    equal = analysis.compare_means(groups, labels, True)
    between, within, total = rows(equal, "Analysis of variance")
    near([between["sum_of_squares"], within["sum_of_squares"], within["df"], between["f"], between["p_value"]], [3.76634, 10.49209, 27, 4.846088, .01590996])
    near(total["sum_of_squares"], 14.25843)
    # TukeyHSD(aov(weight ~ group, PlantGrowth)), with the signs turned
    near([[r[k] for k in ("difference", "lower", "upper", "p_value")] for r in rows(equal, "Differences between means")][0], [.371, -.3202161, 1.0622161, .3908711])
    near([r["p_value"] for r in rows(equal, "Differences between means")], [.3908711, .1979960, .0120064])
    # oneway.test(weight ~ group, PlantGrowth)
    near(list(rows(analysis.compare_means(groups, labels), "Test of equal means")[0].values()), [5.181, 2, 17.128, .01739], 2e-4)


def test_means_that_can_not_be_compared():
    a, flat, one = np.array([1.0, 2, 3]), np.ones(3), np.array([4.0])
    assert "don't vary in b and c" in words(analysis.compare_means([a, flat, one], list("abc")))
    assert rows(analysis.compare_means([a, flat, one], list("abc"), True), "Analysis of variance")
    assert "don't vary inside" in words(analysis.compare_means([flat, flat + 1], list("ab"), True))
    assert "only one group" in words(analysis.compare_means([a], ["a"]))
    many = [a + i for i in range(13)]
    assert "up to 12 groups" in words(analysis.compare_means(many, [str(i) for i in range(13)]))


def test_cross_tables():
    # chisq.test(table(mtcars$cyl, mtcars$am))
    found = analysis.cross_table(np.array([[3, 8], [4, 3], [12, 2]]), ["4", "6", "8"], ["automatic", "manual"], "cylinders", "gears")
    near(list(rows(found, "Tests of independence")[0].values())[1:], [8.7407, 2, .01265], 5e-4)
    assert rows(found, "Counts")[-1] == {"cylinders": "total", "automatic": 19, "manual": 13, "total": 32}
    assert rows(found, "Percents of each row")[0]["manual"] == pytest.approx(800 / 11)
    assert "3 of the 6 expected counts are below 5" in words(found)
    tea = analysis.cross_table(np.array([[3, 1], [1, 3]]), ["milk", "tea"], ["milk", "tea"])
    near(rows(tea, "Tests of independence")[1]["p_value"], .4857143)
    assert "nothing to test" in words(analysis.cross_table(np.array([[3, 1]]), ["a"], ["b", "total"]))


def test_logistic_regression():
    # glm(am ~ wt, binomial, mtcars)
    found = analysis.logistic(np.array(WEIGHT), np.array(MANUAL) == 1, "wt", "am", ("automatic", "manual"))
    intercept, slope = rows(found, "Estimates")
    near(list(intercept.values())[1:5], [12.040, 4.510, 2.670, .00759], 1e-3)
    near(list(slope.values())[1:5], [-4.024, 1.436, -2.801, .00509], 2e-3)
    near(rows(found, "Test of the model")[0]["chi_square"], 43.230 - 19.176, 1e-4)
    near(rows(found, "Odds ratio")[0]["odds_ratio"], math.exp(-4.0239757))
    assert "chance that am is manual rather than automatic" in words(found)


def test_logistic_regression_without_an_answer():
    x = np.arange(6.0)
    for second in (x > 2, x < 3):
        assert "separates" in words(analysis.logistic(x, second))
    assert "separates" in words(analysis.logistic(np.array([1.0, 2, 2, 3]), np.array([False, False, True, True])))
    assert "only one value" in words(analysis.logistic(np.ones(4), x[:4] > 1))


# ---------------------------------------------------------------- the commands

def test_the_columns_decide_the_analysis(penguins):
    def titles(y, x, **settings):
        return [t.title for t in penguins.two_variable_analysis(y, x, **settings).parts if isinstance(t, analysis.OutputTable)]
    assert titles("body_mass_g", "bill_length_mm") == ["Fit", "Estimates"]
    assert titles("body_mass_g", "species") == ["Means", "Test of equal means", "Differences between means"]
    assert titles("body_mass_g", "species", equal_variances=True)[1] == "Analysis of variance"
    assert titles("species", "sex") == ["Counts", "Percents of each row", "Tests of independence"]
    assert titles("sex", "body_mass_g") == ["Test of the model", "Estimates", "Odds ratio"]
    assert "put body_mass_g on y and species on x" in words(penguins.two_variable_analysis("species", "body_mass_g"))
    penguins.set_column("year", measure="ordinal")
    assert titles("body_mass_g", "year")[0] == "Means"


def test_every_y_with_every_x(penguins):
    made = penguins.two_variable_analysis(["body_mass_g", "sex"], ["species", "bill_length_mm"])
    assert [p.text for p in made.parts if isinstance(p, analysis.Heading)] == [
        "body_mass_g by species", "body_mass_g by bill_length_mm", "sex by species", "sex by bill_length_mm"]
    assert len(made.pictures) == 5  # the line of fit also has a graph of residuals


def test_excluded_and_missing_rows_are_left_out(penguins):
    penguins.exclude_rows('species = "Adelie"')
    one = penguins.one_variable_analysis(["body_mass_g", "sex", "species"])
    assert [rows(one, "Statistics")[0][k] for k in ("count", "missing")] == [191, 1]
    assert [r["value"] for r in rows(one, "Frequencies")] == ["female", "male", "Chinstrap", "Gentoo"]
    two = penguins.two_variable_analysis("body_mass_g", "species")
    assert [r["count"] for r in rows(two, "Means")] == [68, 123] and "1 row is left out" in words(two)
    penguins.exclude_rows("all")
    assert "no values" in words(penguins.one_variable_analysis("sex")) and "no rows" in words(penguins.two_variable_analysis("sex", "species"))


# ---------------------------------------------------------------- fits in a report

def test_fitted_distributions_in_one_variable(penguins):
    found = penguins.one_variable_analysis("bill_depth_mm", distributions="all")
    ranked = rows(found, "Fitted distributions")
    assert [r["rank"] for r in ranked] == list(range(1, 9)) and ranked[0]["distribution"] == "Weibull" and ranked[-1]["distribution"] == "Exponential"
    assert [r["anderson_darling"] for r in ranked] == sorted(r["anderson_darling"] for r in ranked)
    assert "Student's t is left out" in words(found) and "Beta is left out: it needs values between 0 and 1" in words(found)
    assert "3 that fit best" in words(found) and rows(found, "Smooth curve")[0]["count"] == 342
    picture = found.pictures[-1].svg()
    assert all(k in picture for k in ("Weibull", "Smooth (kernel density)")) and "Exponential" not in picture
    assert found.pictures[-1].in_window is False
    assert found.text() == penguins.one_variable_analysis("bill_depth_mm", distributions="all").text()  # p values never change by themselves
    assert not rows(penguins.one_variable_analysis("sex", distributions="all"), "Fitted distributions")


def test_fitted_distributions_with_overlay(penguins):
    found = penguins.one_variable_analysis("bill_depth_mm", overlay="species", distributions=["smooth", "normal"])
    assert [r["overlay"] for r in rows(found, "Fitted distributions")] == ["Adelie", "Chinstrap", "Gentoo"]
    alone = penguins.subset('species = "Gentoo"').one_variable_analysis("bill_depth_mm", distributions="normal")
    assert rows(found, "Fitted distributions")[2] == {"overlay": "Gentoo", **rows(alone, "Fitted distributions")[0]}
    assert found.pictures[-1].graph.settings["panels_across"] == "species"
    found.html()


def test_distributions_beside_the_groups(penguins):
    found = penguins.two_variable_analysis("body_mass_g", "species", distributions=["normal", "gamma", "smooth"])
    ranked = rows(found, "Fitted distributions")
    assert [(r["group"], r["rank"]) for r in ranked] == [(g, k) for g in ("Adelie", "Chinstrap", "Gentoo") for k in (1, 2)]
    assert len(found.pictures) == 1 and ">density<" in found.pictures[0].svg() and "Best fitting" in found.pictures[0].svg()
    assert found.pictures[0].svg().count("stroke-dasharray") == 4  # the smooth curve of each group, and the legend
    each = penguins.two_variable_analysis("body_mass_g", "species", overlay="sex", distributions="normal")
    assert len(each.pictures) == 3 and [p.title for p in each.pictures[1:]] == ["Distributions of female", "Distributions of male"]
    assert len(rows(each, "Fitted distributions")) == 6 and set(rows(each, "Fitted distributions")[0]) >= {"overlay", "group", "rank"}
    each.html()


def test_quadratic_fit():
    parts, lines, left = analysis.fit_curves(np.array(SPEED, float), np.array(DIST, float), ["quadratic"])
    intercept, slope, square = rows(parts, "Estimates")
    # summary(lm(dist ~ speed + I(speed^2), cars)), with powers of speed - 15.4
    near([square["estimate"], square["standard_error"], square["t"], square["p_value"]], [.09996, .06597, 1.515, .1364], 1e-3)
    near(slope["estimate"], .91329 + 2 * 15.4 * .09996, 1e-3)
    near(intercept["estimate"], 2.47014 + .91329 * 15.4 + .09996 * 15.4 ** 2, 1e-3)
    fit = rows(parts, "Fit")[0]
    near([fit["r_squared"], fit["adjusted_r_squared"], fit["residual_sd"]], [.6673, .6532, 15.18], 1e-3)
    assert "× (x - 15.4)²" in words(parts) and len(lines) == 3 and len(left["quadratic"]) == 50  # the curve and its band


def test_every_fit_together(penguins):
    every = list(analysis.FITS)
    found = penguins.two_variable_analysis("bill_depth_mm", "bill_length_mm", fits=every)
    fits = rows(found, "Fit")
    assert [r["fit"] for r in fits] == [analysis.FITS[f] for f in every[:6]]
    assert all(a["r_squared"] < b["r_squared"] for a, b in zip(fits, fits[1:5])) and [r["parameters"] for r in fits[:5]] == [2, 3, 4, 5, 6]
    assert [r["contour"] for r in rows(found, "Rows inside the contours")] == [50, 75, 90, 95] and rows(found, "Kernel density")
    assert len(found.pictures) == 7 and found.pictures[0].svg().count(">95%<") == 2
    grouped = penguins.two_variable_analysis("bill_depth_mm", "bill_length_mm", overlay="species", fits=every)
    assert len(rows(grouped, "Fit")) == 18 and len(rows(grouped, "Bivariate normal")) == 3
    grouped.html()
    assert not rows(penguins.two_variable_analysis("bill_depth_mm", "bill_length_mm", fits=[]), "Fit")


def test_fits_without_an_answer():
    x = np.arange(3.0)
    parts, lines, left = analysis.fit_curves(x, x, ["quadratic", "cubic", "spline", "bivariate_normal", "kernel_density"])
    said = words(parts)
    assert "Quadratic: There are only as many rows as parameters" in said and "Cubic: No curve can be fitted, because that needs 4 rows" in said
    assert "Smoothing spline: No curve" in said and "not on a line" in said and "needs five rows" in said and not left
    parts, _ = analysis.fit_distributions(np.ones(9), ["normal", "smooth"])
    assert "not all the same" in words(parts)
    parts, _ = analysis.fit_distributions(np.arange(9.0), ["gamma", "weibull"])
    assert "Gamma and Weibull are left out: each needs values above 0" in words(parts)


@pytest.mark.parametrize("y, x", [("body_mass_g", "flipper_length_mm"), ("body_mass_g", "species"), ("island", "species"), ("sex", "body_mass_g")])
def test_overlay_does_the_analysis_for_each_group(penguins, y, x):
    penguins.exclude_rows("body_mass_g > 6000 or is_missing(sex)")
    together, seen = penguins.two_variable_analysis(y, x, overlay="year"), 0
    for year in ("2007", "2008", "2009"):
        alone = penguins.subset(f"year = {year}", name="penguins").two_variable_analysis(y, x)
        for t in [p for p in alone.parts if isinstance(p, analysis.OutputTable)]:
            mine = [r for r in rows(together, t.title) if r.pop("overlay") == year]
            answer = rows(alone, t.title)
            if t.title in ("Counts", "Percents of each row"):  # a group that is empty in one year is still shown
                mine = [{k: x for k, x in r.items() if x or k in answer[0]} for r in mine]
            assert mine == answer
            seen += 1
    assert seen >= 6


def test_overlay_in_one_variable_analysis(penguins):
    found = penguins.one_variable_analysis(["body_mass_g", "species"], overlay="sex", test_mean=4200)
    assert [(r["overlay"], r["count"], r["missing"]) for r in rows(found, "Statistics")] == [("female", 165, 0), ("male", 168, 0)]
    assert len(rows(found, "Frequencies")) == 6 and len(rows(found, "Test of the mean")) == 2
    assert "11 rows are left out because sex is missing" in words(found) and "male: 168 rows in 3 groups." in words(found)
    assert all(p.graph.settings["overlay"] == "sex" for p in found.pictures)
    table = next(p for p in found.parts if getattr(p, "title", "") == "Statistics")
    assert table.columns[0].heading == "sex"


def test_groups_of_overlay_without_an_answer(penguins):
    found = penguins.two_variable_analysis("body_mass_g", "island", overlay="species")
    assert "Chinstrap: There is only one group" in words(found) and [r["overlay"] for r in rows(found, "Test of equal means")] == ["Adelie"]
    t = fly.table("t", {"y": ["a", "b", "a", "b", "a", "a"], "x": [1, 2, 4, 3, 5, 6], "g": ["p"] * 4 + ["q"] * 2})
    assert "q: No curve can be fitted, because y is always a." in words(t.two_variable_analysis("y", "x", overlay="g"))


def test_dates():
    t = fly.table("t", {"day": np.array(["2026-01-02", "2026-03-01", "NaT"], "datetime64[s]"), "x": [1, 2, 3]})
    assert rows(t.one_variable_analysis("day"), "Statistics") == [{"count": 2, "missing": 1, "first": "2026-01-02", "last": "2026-03-01"}]
    with pytest.raises(fly.StatError, match="holds dates"):
        t.two_variable_analysis("x", "day")


def test_groups_with_awkward_names():
    t = fly.table("t", {"g": ["total", "", "g", "<b>|*"] * 5, "h": ["a", "b"] * 10})
    found = t.two_variable_analysis("g", "h")
    counts = found.output_table("Counts")
    assert len(set(counts.column_names)) == len(counts.column_names) and counts.row_count == 3
    assert "\\<b\\>\\|\\*" in found.markdown() and "<b>" not in found.html()


def test_too_many_groups():
    t = fly.table("t", {"id": [f"a{i}" for i in range(300)], "x": list(range(300)), "g": ["a", "b"] * 150})
    assert "300 different values" in words(t.one_variable_analysis("id")) and "300 different values" in words(t.two_variable_analysis("x", "id"))
    few = t.subset("1-40")
    assert "Put id on x instead" in words(few.two_variable_analysis("id", "g")) and rows(few.two_variable_analysis("g", "id"), "Counts")


@pytest.mark.parametrize("make, message", [
    (lambda t: t.one_variable_analysis([]), "at least one column"), (lambda t: t.one_variable_analysis("sexx"), 'Did you mean "sex"'),
    (lambda t: t.one_variable_analysis("sex", test_mean=3), "Only a continuous"), (lambda t: t.one_variable_analysis("year", test_mean="x"), "must be a number"),
    (lambda t: t.two_variable_analysis("sex", []), "one for x"), (lambda t: t.two_variable_analysis("sex", ["year", "sex"]), "is on both"),
    (lambda t: t.one_variable_analysis("year", distributions="cauchy"), "not a valid distribution"),
    (lambda t: t.two_variable_analysis("year", "year", fits=3), "different columns|list of names"),
    (lambda t: t.two_variable_analysis("year", "body_mass_g", fits="sextic"), "not a valid fit"),
    (lambda t: t.two_variable_analysis("sex", "year", overlay="sex"), "used for both"), (lambda t: t.one_variable_analysis("sex", overlay="sex"), "used for both"),
    (lambda t: t.one_variable_analysis("sex", overlay="body_mass_g"), "overlay can have 12"), (lambda t: t.one_variable_analysis("sex", overlay=["year"]), "name of one column")])
def test_mistakes(penguins, make, message):
    with pytest.raises(fly.StatError, match=message):
        make(penguins)
    assert not penguins._running
