"""Linear models are compared with the results of R 4.3 for the sample data, which has missing values and unequal groups, and for
Longley's data, which come with R and are hard to work out exactly."""

import itertools

import numpy as np
import pytest
from test_analysis import near, rows, words

import fly
from fly.errors import StatError
from fly.linear_model import LinearModel
from fly.model_terms import Factor, LeastSquares, Terms, choose_terms, independent

# body_mass_g ~ species * fc + species * sex + I(fc^2) + fc * bc, where fc is flipper_length_mm - 201 and bc is bill_length_mm - 44
FULL = {"y": "body_mass_g", "x": ["species", "flipper_length_mm", "sex", "bill_length_mm"], "squares": "flipper_length_mm",
        "interactions": [["species", "flipper_length_mm"], ["species", "sex"], ["flipper_length_mm", "bill_length_mm"]]}
FLIPPER, BILL = "(flipper_length_mm - 201)", "(bill_length_mm - 44)"
# estimate, standard error, t, p, lower, upper, with contr.sum and with the usual contr.treatment
WITH_MEAN = {
    "species: Adelie": [-155.536647214, 59.5343111431, -2.61255474746, .00940953108192, -272.663361897, -38.4099325315],
    "species: Chinstrap": [-404.705073098, 64.4726305343, -6.27716086259, 1.11739987482e-9, -531.547347014, -277.862799182],
    "flipper_length_mm": [19.5986590179, 3.26940791552, 5.99455911417, 5.48477452285e-9, 13.1664856922, 26.0308323437],
    "sex: female": [-195.670074176, 22.8466625843, -8.56449266729, 4.6006340128e-16, -240.618180210, -150.721968141],
    "bill_length_mm": [23.9088184059, 7.12555290733, 3.35536325627, .000887660062553, 9.89013596365, 37.9275008481],
    f"{FLIPPER}²": [.0549467132682, .271066151023, .202705919056, .839493316360, -.478343873644, .588237300181],
    f"species: Chinstrap × {FLIPPER}": [6.40311804685, 5.71228847192, 1.12093744535, .263152379731, -4.83513379799, 17.6413698917],
    "species: Adelie × sex: female": [-69.2501102477, 25.2334322441, -2.74437934474, .00640365532364, -118.893903250, -19.6063172456],
    f"{FLIPPER} × {BILL}": [-.0108496410980, .439275484002, -.0246989451793, .980310443184, -.875072192662, .853372910466]}
WITH_FIRST = {
    "species: Gentoo": [706.488877976, 118.589008295, 5.95745666593, 6.73140295138e-9, 473.179032403, 939.798723549],
    "flipper_length_mm": [16.0738054465, 6.93437199368, 2.31799007338, .0210781073234, 2.43124883653, 29.7163620565],
    "sex: male": [529.840368847, 55.6257970788, 9.52508362435, 4.18187918809e-19, 420.403193236, 639.277544457],
    f"species: Gentoo × {FLIPPER}": [.646589095964, 16.3543070816, .0395363186429, .968487375692, -31.5285754873, 32.8217536792],
    "species: Chinstrap × sex: male": [-434.079640587, 98.4482278502, -4.40921741372, 1.41709290469e-5, -627.764883147, -240.394398027]}
# columns: deflator, GNP, unemployed, armed forces, population, year, employed
LONGLEY = """83 234.289 235.6 159 107.608 1947 60.323;88.5 259.426 232.5 145.6 108.632 1948 61.122;88.2 258.054 368.2 161.6 109.773 1949 60.171;
89.5 284.599 335.1 165 110.929 1950 61.187;96.2 328.975 209.9 309.9 112.075 1951 63.221;98.1 346.999 193.2 359.4 113.27 1952 63.639;
99 365.385 187 354.7 115.094 1953 64.989;100 363.112 357.8 335 116.219 1954 63.761;101.2 397.469 290.4 304.8 117.388 1955 66.019;
104.6 419.18 282.2 285.7 118.734 1956 67.857;108.4 442.769 293.6 279.8 120.445 1957 68.169;110.8 444.546 468.1 263.7 121.95 1958 66.513;
112.6 482.704 381.3 255.2 123.366 1959 68.655;114.2 502.601 393.1 251.4 125.368 1960 69.564;115.7 518.173 480.6 257.2 127.852 1961 69.331;
116.9 554.894 400.7 282.7 130.081 1962 70.551"""


def values(row, *leave_out):
    return [x for k, x in row.items() if k not in ("term", *leave_out)]


def table(**columns):
    return fly.table("t", columns)


@pytest.mark.parametrize("compare, answers, intercept", [("mean", WITH_MEAN, [-838.876203817, 669.769479736]),
                                                         ("first", WITH_FIRST, [-550.837467602, 1332.754102313])])
def test_estimates_match_r(penguins, compare, answers, intercept):
    found = {r["term"]: values(r) for r in rows(penguins.linear_model(**FULL, compare_groups_with=compare), "Estimates")}
    for term, answer in answers.items():
        near(found[term], answer, 1e-8)
    near(found["Intercept"][:2], intercept, 1e-8)  # where the columns by themselves are 0
    assert len(found) == (19 if compare == "mean" else 12)
    if compare == "mean":
        for group in ("species: ", "species: Adelie × sex: ", "sex: "):
            assert sum(x[0] for t, x in found.items() if t.startswith(group) and t.count("×") == group.count("×")) == pytest.approx(0, abs=1e-7)


def test_fit_and_tests_match_r(penguins):
    found = penguins.linear_model(**FULL)
    near(list(rows(found, "Fit")[0].values()), [333, 11, 12, .880291090945, .876188916492, 283.329667029, 4720.57558026], 1e-9)
    model = rows(found, "Analysis of variance")[0]
    near([model["df"], model["f"]], [11, 214.591334645660], 1e-9)
    answers = {"species": [2, 4497273.84770, 28.0114270908, 6.12414643854e-12, 8.33912052075],
               "flipper_length_mm": [1, 2884686.33326, 35.9347389733, 5.48477452285e-9, 8.6841203369],
               "sex": [1, 5888265.53031, 73.3505346480, 4.6006340128e-16, 2.16506239513],
               "bill_length_mm": [1, 903780.967122, 11.2584625815, .000887660062553, 6.2799225924],
               "flipper_length_mm²": [1, 3298.50360607, .0410896896205, .839493316360, 12.063217618],
               "species × flipper_length_mm": [2, 137752.154046, .857994098276, .424981804292, 10.6296195585],
               "species × sex": [2, 1752637.46202, 10.9163635897, 2.59031638566e-5, 1.6571780891],
               "flipper_length_mm × bill_length_mm": [1, 48.9712190218, .000610037893014, .980310443183, 3.89121341179]}
    tests = rows(found, "Test of each term")
    assert [r["term"] for r in tests] == [*FULL["x"], "flipper_length_mm²", *list(answers)[5:]]
    for r in tests:
        near(values(r), answers[r["term"]], 1e-7)
    assert "flipper_length_mm² and species × flipper_length_mm overlap so much" in words(found) and "11 rows are left out" in words(found)
    assert tests == rows(penguins.linear_model(**FULL, compare_groups_with="first"), "Test of each term")


def test_predictions_match_r(penguins):
    found = penguins.linear_model(**FULL, predict={"species": "Gentoo", "sex": "male", "flipper_length_mm": [200, 220], "bill_length_mm": 45})
    answers = [[4994.14788315, 4706.94706455, 5281.34870174, 4367.09230713, 5621.20345916], [5348.11959795, 5229.64027555, 5466.59892035, 4778.24966976, 5917.98952613]]
    for r, answer in zip(rows(found, "Predictions"), answers):
        near([r[k] for k in ("predicted", "mean_lower", "mean_upper", "single_lower", "single_upper")], answer, 1e-9)
    near(float(np.abs(LinearModel(penguins, **FULL).fit.residuals).sum()), 73704.8869258, 1e-9)


def test_longley():
    names = ["deflator", "gnp", "unemployed", "armed", "population", "year", "employed"]
    data = np.array([[float(x) for x in line.split()] for line in LONGLEY.split(";")])
    t = table(**{n: data[:, i].tolist() for i, n in enumerate(names)})
    found = t.linear_model("employed", names[:-1])
    near([values(r)[0] for r in rows(found, "Estimates")],
         [-3482.25863460, .0150618722714, -.0358191792926, -.0202022980382, -.0103322686717, -.0511041056536, 1.82915146461], 1e-9)
    near([values(r)[1] for r in rows(found, "Estimates")][0], 890.420383607, 1e-9)
    near([r["variance_inflation"] for r in rows(found, "Test of each term")], [135.53243828, 1788.51348272, 33.618890596, 3.58893019345, 399.151022313, 758.980597407], 1e-7)
    assert "deflator, gnp, unemployed, population and year overlap so much" in words(found)


def test_one_x_agrees_with_two_variable_analysis(penguins):
    for x in ("flipper_length_mm", "species"):
        model, pair = penguins.linear_model("body_mass_g", x), penguins.two_variable_analysis("body_mass_g", x, equal_variances=True)
        if x == "species":
            near(rows(model, "Test of each term")[0]["f"], rows(pair, "Analysis of variance")[0]["f"], 1e-10)
        else:
            near(values(rows(model, "Estimates")[1]), list(rows(pair, "Estimates")[1].values())[2:], 1e-10)


# ---------------------------------------------------------------- effects that can't be told apart

def test_empty_combinations_match_r(penguins):
    settings = {"y": "body_mass_g", "x": ["species", "island", "sex", "flipper_length_mm"], "interactions": ["species", "island"]}
    found = penguins.linear_model(**settings, predict={"sex": "male", "flipper_length_mm": 220})
    fit = rows(found, "Fit")[0]
    near([fit["parameters"], fit["r_squared"], fit["residual_sd"]], [7, .867174964201, 296.150521499], 1e-9)
    found_rows = {r["term"]: r for r in rows(found, "Estimates")}
    near(values(found_rows["sex: male"])[:3], [528.298679723 / 2, 37.9897563261 / 2, 13.9063455735], 1e-9)  # half the difference of the sexes
    assert found_rows["species: Gentoo"]["estimate"] is None and found_rows["Intercept"]["estimate"] is None
    for text in ("can't fully tell species × island apart from species and island", "Chinstrap with Biscoe, Chinstrap with Torgersen, Gentoo with Dream",
                 "species, island and species × island can't be tested", "Predictions that these rows can't settle are empty"):
        assert text in words(found)
    predictions = {(r["species"], r["island"]): r for r in rows(found, "Predictions")}
    near([predictions["Gentoo", "Biscoe"][k] for k in ("predicted", "mean_lower", "mean_upper")], [5406.09410488, 5344.19093562, 5467.99727414], 1e-9)
    assert predictions["Gentoo", "Dream"]["predicted"] is None and len(predictions) == 9


def test_a_column_made_from_others():
    rng = np.random.default_rng(1)
    a, b, e = rng.normal(size=(3, 30))
    t = table(y=(a + e).tolist(), a=a.tolist(), b=b.tolist(), total=(a + b).tolist(), same=[4] * 30, one=["x"] * 30)
    found = t.linear_model("y", ["a", "b", "total", "same", "one"])
    assert "can't fully tell total apart from a and b" in words(found)
    assert "same has the same value in every row" in words(found) and "one is always x" in words(found)
    estimates = {r["term"]: r["estimate"] for r in rows(found, "Estimates")}
    assert estimates["a"] is estimates["b"] is estimates["total"] is estimates["same"] is None and "one: x" not in estimates
    plain = t.linear_model("y", ["a", "b"])
    near(rows(found, "Fit")[0]["residual_sd"], rows(plain, "Fit")[0]["residual_sd"], 1e-10)
    predicted = [LinearModel(t, "y", x).predicted_rows()[0] for x in (["a", "b", "total"], ["a", "b"])]
    near(predicted[0], predicted[1], 1e-9)


def test_few_rows():
    exact = table(y=[1, 2, 4], x=[1, 2, 3]).linear_model("y", "x", squares="x")
    assert "only as many rows as parameters" in words(exact) and rows(exact, "Estimates")[1]["p_value"] is None
    assert "exactly on the model" in words(table(y=[1, 3, 5, 7], x=[1, 2, 3, 4]).linear_model("y", "x", predict={"x": 9}))
    assert "nothing to explain" in words(table(y=[1, 1, 1], x=[1, 2, 3]).linear_model("y", "x"))
    crowded = table(y=[1, 2, 4], a=[1, 2, 3], b=[3, 1, 9], c=[2, 9, 1]).linear_model("y", ["a", "b", "c"])
    assert "can't fully tell c apart from a and b" in words(crowded)
    assert "has 4 parameters and there are only 3 rows" in words(crowded)
    many = {n: list(np.random.default_rng(i).normal(size=9)) for i, n in enumerate("yabcde")}
    found = table(**many).linear_model("y", list("abcde"), "all")
    assert "7 terms can't be fully told apart" in words(found) and words(found).count("can't fully tell") == 5


# ---------------------------------------------------------------- settings

@pytest.mark.parametrize("settings, problem", [
    ({"y": "sex", "x": "species"}, "explains amounts"), ({"y": "body_mass_g", "x": []}, "at least one column for x"),
    ({"y": "body_mass_g", "x": ["body_mass_g"]}, "must be different"), ({"y": "body_mass_g", "x": ["sex", "sex"]}, "twice"),
    ({"y": "body_mass_g", "x": "sex", "squares": "sex"}, "have no square"), ({"y": "body_mass_g", "x": "sex", "squares": "year"}, "not in x"),
    ({"y": "body_mass_g", "x": ["sex", "year"], "interactions": ["sex"]}, "pairs of columns"),
    ({"y": "body_mass_g", "x": ["sex", "year"], "interactions": ["sex", "island"]}, "not in x"),
    ({"y": "body_mass_g", "x": ["sex", "year"], "interactions": ["sex", "sex"]}, "can't interact with itself"),
    ({"y": "body_mass_g", "x": "sex", "predict": {"sex": "mal"}}, 'Did you mean "male"'), ({"y": "body_mass_g", "x": "year", "predict": {"year": "a"}}, "must be numbers"),
    ({"y": "body_mass_g", "x": "year", "predict": {"year": list(range(1001))}}, "up to 1,000"), ({"y": "body_mass_g", "x": "year", "predict": [1]}, "needs a value for each"),
    ({"y": "body_mass_g", "x": "year", "compare_groups_with": "last"}, "way to compare"), ({"y": ["body_mass_g", "year"], "x": "sex"}, "name of one column")])
def test_mistakes(penguins, settings, problem):
    with pytest.raises(StatError, match=problem):
        penguins.linear_model(**settings)


def test_settings_in_a_script():
    shown = []
    run = fly.language.Interpreter(write=shown.append)
    run.run(f'''t = open({fly.formula.quote_text(str(fly.sample()))})
m = t.linear_model("body_mass_g", x: {{"species", "sex", "year"}}, interactions: {{{{"species", "sex"}}, {{"year", "sex"}}}}, predict: {{"sex": "male"}})
print(m.output_table("Test of each term").column_values("term"))
''')
    assert shown[0] == '{"species", "sex", "year", "species × sex", "sex × year"}'
    code = fly.open(fly.sample()).linear_model("body_mass_g", ["species", "sex", "year"], [["species", "sex"], ["year", "sex"]], predict={"sex": "male"}).code
    assert code == 'penguins.linear_model("body_mass_g", x: {"species", "sex", "year"}, interactions: {{"species", "sex"}, {"year", "sex"}}, predict: {"sex": "male"})'


def test_predictions_without_every_value(penguins):
    penguins.set_column("year", measure="ordinal")
    found = penguins.linear_model("body_mass_g", ["sex", "year", "bill_length_mm"], predict={"year": [2008, 2009]})
    assert [(r["sex"], r["year"]) for r in rows(found, "Predictions")] == [("female", "2008"), ("female", "2009"), ("male", "2008"), ("male", "2009")]
    assert "bill_length_mm is 44, about its mean" in words(found) and "outside" not in words(found)
    assert "Some values of bill_length_mm are outside the data" in words(penguins.linear_model("body_mass_g", "bill_length_mm", predict={"bill_length_mm": 99}))


def test_adding_columns(penguins):
    penguins.exclude_rows('species = "Gentoo"')
    penguins.add_linear_model_columns("body_mass_g", ["species", "flipper_length_mm"])
    predicted, residual = (penguins.array(f"{k} body_mass_g") for k in ("Predicted", "Residual"))
    actual = penguins.array("body_mass_g")
    gentoo = np.array([x == "Gentoo" for x in penguins.column_values("species")])
    assert np.isnan(predicted[gentoo]).all()  # no row of the model is in this group
    good = ~np.isnan(actual) & ~gentoo
    near(predicted[good] + residual[good], actual[good], 1e-12)
    assert residual[good].sum() == pytest.approx(0, abs=1e-6)
    penguins.add_linear_model_columns("body_mass_g", "year", predicted="p", residuals="r")
    assert penguins.column_names[-2:] == ["p", "r"] and not np.isnan(penguins.array("p")).any()
    penguins.undo()
    penguins.undo()
    assert len(penguins.column_names) == 8


def test_saving(penguins, tmp_path):
    penguins.linear_model(**FULL).save(tmp_path / "model.md")
    text = (tmp_path / "model.md").read_text(encoding="utf-8")
    assert "**Test of each term**" in text and len(list((tmp_path / "model_pictures").iterdir())) == 3


# ---------------------------------------------------------------- the model matrix, which designs use as well

def design(names, levels=(-1, 1)):
    return dict(zip(names, np.array(list(itertools.product(levels, repeat=len(names)))).T.astype(float)))


def test_coding_a_design():
    runs = design(["heat", "time"], (100, 150, 200))
    terms = Terms([Factor("heat", None, 150, 50), Factor("time", None, 150, 50)], choose_terms(["heat", "time"], [("time", "heat")], ["heat"]))
    matrix = terms.matrix(runs)
    assert [terms.name(t) for t in terms.terms] == ["Intercept", "heat", "time", "heat²", "heat × time"]
    assert matrix[0].tolist() == [1, -1, -1, 1, 1] and matrix[5].tolist() == [1, 0, 1, 0, 0]
    labels = {label: weights for _, label, weights in terms.effects()}
    assert labels["(heat - 150) × (time - 150)"][-1] == pytest.approx(1 / 2500)


def test_groups_add_up_to_nothing():
    f = Factor("g", ("a", "b", "c"))
    assert f.coded([0, 1, 2]).tolist() == [[1, 0], [0, 1], [-1, -1]]
    terms = Terms([f, Factor("h", ("x", "y"))], choose_terms(["g", "h"], [("g", "h")]))
    matrix = terms.matrix({"g": np.repeat([0, 1, 2], 2), "h": np.tile([0, 1], 3)})
    assert matrix.shape == (6, 6) and (matrix[:, 1:].sum(axis=0) == 0).all()


def test_aliases_of_a_fraction():
    runs = design(["a", "b", "c"])
    runs["d"] = runs["a"] * runs["b"] * runs["c"]  # a half fraction, in which two-factor interactions are aliased in pairs
    names = list("abcd")
    terms = Terms([Factor(n) for n in names], choose_terms(names, itertools.combinations(names, 2)))
    matrix = terms.matrix(runs)
    fit = LeastSquares(matrix, np.arange(8.0) ** 2)
    assert matrix.shape == (8, 11) and fit.rank == 8 == len(independent(matrix))
    assert fit.can_estimate(np.eye(11)).tolist() == [True] * 5 + [False] * 6
    together = np.zeros(11)
    together[[terms.places["a", "b"].start, terms.places["c", "d"].start]] = 1
    assert fit.can_estimate(together).all()  # only the sum of a × b and c × d is known


def test_both_ways_of_testing_a_term_agree():
    rng = np.random.default_rng(2)
    matrix = np.column_stack([np.ones(40), rng.normal(size=(40, 5))])
    y = matrix @ np.arange(6) + rng.normal(size=40)
    quick, slow = LeastSquares(matrix, y), LeastSquares(np.column_stack([matrix, matrix[:, 1]]), y)
    for place in (slice(2, 3), slice(3, 6)):
        near(quick.without(place), slow.without(place), 1e-9)
    assert slow.without(slice(1, 2))[0] == 0
