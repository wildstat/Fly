"""The fits are compared with results from SciPy, and the p values with published tables."""

import math

import numpy as np
import pytest

from fly import curves, fitting


def near(found, answer, by=1e-4):
    assert found == pytest.approx(answer, rel=by, abs=1e-9)


@pytest.fixture(scope="module")
def depth(request):
    import fly
    return np.sort(np.array([x for x in fly.open(fly.sample()).column_values("bill_depth_mm") if x is not None]))


# the parameters, log likelihood and Anderson-Darling statistic that SciPy gives for the depth of the bills of the penguins
@pytest.mark.parametrize("name, parameters, likelihood, statistic", [
    ("normal", [17.15117, 1.9719], -717.4948, 2.9222), ("logistic", [17.20923, 1.17646], -729.4686, 3.3555),
    ("smallest_extreme_value", [18.11895, 1.78188], -725.3116, 2.0888), ("largest_extreme_value", [16.15408, 1.87564], -738.9077, 6.6765),
    ("exponential", [17.15117], -1313.9867, 123.029), ("gamma", [73.95072, 0.23193], -719.8357, 3.6659),
    ("lognormal", [math.log(17.03534), 0.11722], -721.7969, 4.1334), ("weibull", [9.95268, 18.02434], -717.8951, 1.7331)])
def test_fits_match_scipy(depth, name, parameters, likelihood, statistic):
    found = fitting.fit(depth, fitting.DISTRIBUTIONS[name])
    near(found["parameters"], parameters, 1e-3)
    near([found["log_likelihood"], found["statistic"]], [likelihood, statistic])
    near(found["aicc"], 2 * len(parameters) - 2 * likelihood, 1e-3)


@pytest.mark.parametrize("name, parameters", [
    ("normal", (50, 4)), ("students_t", (5, 2, 4)), ("logistic", (3, 2)), ("smallest_extreme_value", (-3, 2)), ("largest_extreme_value", (3, 2)),
    ("exponential", (3,)), ("gamma", (0.7, 3)), ("gamma", (3000, 0.01)), ("lognormal", (1, 0.6)), ("weibull", (1.7, 4)), ("beta", (0.8, 3)), ("beta", (3000, 90))])
def test_fits_find_the_distribution_that_made_the_data(name, parameters):
    kind = fitting.DISTRIBUTIONS[name]
    x = np.sort(kind.draw(np.random.default_rng(5), 4000, *parameters))
    found = fitting.fit(x, kind)
    for value, error, truth in zip(found["parameters"], found["standard_errors"], parameters):
        assert abs(value - truth) < 4 * error < 2 * abs(truth)
    assert found["p_value"] > 0.01
    # the density adds up to the chance, and no parameters nearby are more likely
    at = np.linspace(*np.quantile(x, [0.2, 0.8]), 2001)
    density = np.exp(kind.log_density(at, *found["parameters"]))
    chance = kind.tails(at[[0, -1]], *found["parameters"])[0]
    near(float(np.sum((density[1:] + density[:-1]) / 2 * np.diff(at))), float(chance[1] - chance[0]), 1e-3)
    for i in range(len(parameters)):
        for by in (0.999, 1.001):
            moved = [p * (by if i == j else 1) for j, p in enumerate(found["parameters"])]
            assert kind.log_density(x, *moved).sum() < found["log_likelihood"] + 1e-6


def test_p_values():
    # the 5% points for many values: Stephens (1986) in Goodness-of-Fit Techniques
    for name, point in (("normal", 0.752), ("weibull", 0.757), ("logistic", 0.660), ("exponential", 1.321)):
        kind = fitting.DISTRIBUTIONS[name]
        assert fitting.p_value(point, kind, kind.standard, 1000) == pytest.approx(0.05, abs=0.012)
    # data from the distribution are rejected 5 times in 100
    random, kind = np.random.default_rng(2), fitting.DISTRIBUTIONS["gamma"]
    p = [fitting.fit(np.sort(random.gamma(2, 3, 40)), kind)["p_value"] for _ in range(60)]
    assert np.mean(np.array(p) < 0.05) < 0.15 and 0.35 < np.mean(p) < 0.65


def test_tails_keep_their_digits():
    lower, upper = fitting.gamma_tails(np.array([1.0, 1.0]), np.array([1e-10, 50.0]))
    near([lower[0], upper[1]], [1e-10, math.exp(-50)])
    lower, upper = fitting.beta_tails(1.0, 5.0, np.array([0.5, 0.999]))
    near([lower[0], upper[1]], [1 - 0.5 ** 5, 1e-15], 1e-3)
    near(fitting.normal_tails(np.array([-10.0]))[0][0], 7.619853e-24)


def test_what_cannot_be_fitted():
    x, kinds = np.arange(10.0), fitting.DISTRIBUTIONS
    assert fitting.fit(x, kinds["gamma"]) == "needs values above 0" and "between 0 and 1" in fitting.fit(x + 1, kinds["beta"])
    assert "heavier tails" in fitting.fit(x, kinds["students_t"])
    assert "so many values are the same" in fitting.fit(np.array([0.0] * 20 + [1, 2, 3]), kinds["students_t"])


def test_large_numbers_keep_their_digits():
    x = np.sort(np.random.default_rng(1).normal(0, 1, 200))
    for name in ("normal", "logistic", "largest_extreme_value"):
        a, b = (fitting.fit(x + shift, fitting.DISTRIBUTIONS[name]) for shift in (0, 1e8))
        near(a["statistic"], b["statistic"], 1e-5)
        near(a["standard_errors"], b["standard_errors"], 1e-2)


def test_smooth_density():
    x = np.array([1.0, 2, 4, 7, 11])
    width, density = fitting.smooth_density(x)
    near(width, 0.9 * 5 / 1.34 * 5 ** -0.2)  # bw.nrd0 in R
    at = np.linspace(-20, 40, 3001)
    near(float(density(at).sum() * 0.02), 1)
    many = np.random.default_rng(1).normal(0, 1, 20_000)  # counted in narrow ranges first
    width, density = fitting.smooth_density(many)
    near(density(np.array([0.5]))[0], float(np.exp(-0.5 * ((0.5 - many) / width) ** 2).mean() / width / math.sqrt(2 * math.pi)), 1e-4)


# ---------------------------------------------------------------- curves and contours

def test_smoothing_spline():
    x = np.arange(30.0) * 2 + 5
    found = curves.smoothing_spline(x, np.sin(x / 9) * 4 + np.cos(x * x))
    near([found.parameters, *found.value(np.array([6.0, 20, 33, 50]))], [6.98514535, 3.40457529, 3.19801706, -1.48018685, -2.38077066])  # as in SciPy, for the same number of parameters
    line = curves.smoothing_spline(x, 3 * x + 1e6)
    near(line.value(x), 3 * x + 1e6, 1e-9)
    many = np.random.default_rng(1).uniform(0, 6, 3000)
    near(curves.smoothing_spline(many, np.sin(many)).value(np.array([1.0, 3, 5])), np.sin([1, 3, 5]), 1e-3)
    assert curves.smoothing_spline(np.array([1.0, 1, 2, 3]), np.arange(4.0)) is None
    few = np.array([3.0, 1, 4, 1, 5, 9, 2, 6])
    assert curves.smoothing_spline(np.arange(8.0), few).parameters <= 4 + 1e-9  # it never just joins up the points


def test_polynomials_far_from_zero():
    x = np.linspace(2000, 2030, 31)
    found = curves.polynomial(x, 5 + 2 * (x - 2015) - 0.01 * (x - 2015) ** 5, 5, 2015.0)
    near(found.estimates, [5, 2, 0, 0, 0, -0.01], 1e-6) if abs(found.estimates[2:5]).max() < 1e-9 else pytest.fail(str(found.estimates))
    assert curves.polynomial(np.array([1.0, 2, 2]), np.arange(3.0), 2, 0.0) is None


def test_bivariate_normal():
    x, y = np.random.default_rng(4).multivariate_normal([10, -5], [[4, 3], [3, 9]], 20_000).T
    found = curves.bivariate_normal(x, y)
    near(found["correlation"], np.corrcoef(x, y)[0, 1])
    for percent, inside in found["inside"].items():
        assert inside / 200 == pytest.approx(percent, abs=1)
    a, b = found["contours"][95][0]  # every place on an ellipse is as far from the middle
    away = np.column_stack([a - x.mean(), b - y.mean()])
    near(np.sum(away @ np.linalg.inv(np.cov(x, y)) * away, axis=1), np.full(len(a), 5.991465))
    assert curves.bivariate_normal(np.arange(5.0), np.arange(5.0)) is None


def test_kernel_density():
    x, y = np.random.default_rng(4).normal(0, 1, (2, 400))
    found = curves.kernel_density(x, y)
    (u, w), (gx, gy) = found["bandwidths"], found["grids"]
    near(u, curves.bandwidth(x))
    i, j = len(gx) // 2, len(gy) // 3
    direct = np.exp(-0.5 * ((gx[i] - x) / u) ** 2 - 0.5 * ((gy[j] - y) / w) ** 2).mean() / (2 * math.pi * u * w)
    near(found["density"][i, j], direct, 2e-2)
    near(float(found["density"].sum() * (gx[1] - gx[0]) * (gy[1] - gy[0])), 1, 1e-2)
    for percent, lines in found["contours"].items():
        inside = np.zeros(400, int)
        for a, b in lines:
            assert (a[0], b[0]) == (a[-1], b[-1])  # it goes all the way round
            p, q = a[:-1, None], b[:-1, None]
            r, s = a[1:, None], b[1:, None]
            crosses = (q > y) != (s > y)
            with np.errstate(divide="ignore", invalid="ignore"):
                inside += (crosses & (x < (r - p) * (y - q) / (s - q) + p)).sum(axis=0)
        assert (inside % 2).mean() * 100 == pytest.approx(percent, abs=1)


def test_contours_of_a_saddle():
    lines = curves.contour(np.arange(2.0), np.arange(2.0), np.array([[1.0, 0], [0, 1]]), 0.4)
    assert len(lines) == 2 and all(len(a) == 2 for a, _ in lines)
    assert all(abs(a[0] - a[1]) == pytest.approx(0.4) or abs(a[0] - a[1]) == pytest.approx(0.6) for a, _ in lines)
