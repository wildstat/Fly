"""Fitting continuous distributions to some numbers, and testing how well each one fits.

Every distribution is fitted by maximum likelihood. How well it fits is measured by the Anderson-Darling statistic, the distance
between the distribution and the data, in which the tails count for more. Its usual p value is wrong for a distribution that was
fitted to the same data, so the p value comes from simulation: samples are drawn from the fitted distribution, each is fitted in
the same way, and the p value is the share of them that are at least as far from their own fit. The samples are always the same,
so the same data always give the same p value.

The fits work on many samples at once. x has a row for each sample, sorted, and each parameter has one value for each row.
"""

import functools
import math

import numpy as np

SAMPLES = 2000  # drawn for each p value
LONGEST = 100  # values in each sample. The statistic hardly depends on the number of values beyond this
FEWEST = 5  # values that are needed
MOST_DF = 200  # beyond this, Student's t can't be told from the normal distribution
LARGE = 2000  # parameters of the gamma and beta distributions beyond which a close approximation is used
TINY = 1e-300

_erfc = np.frompyfunc(math.erfc, 1, 1)


# ---------------------------------------------------------------- functions of whole arrays

def normal_tails(z):
    """The chance of a value below z, and above it."""
    lower = _erfc(np.abs(z) / math.sqrt(2)).astype(float) / 2
    return np.where(z < 0, lower, 1 - lower), np.where(z < 0, 1 - lower, lower)


def digamma(x):
    """The slope of the logarithm of the gamma function, for x above 0."""
    x, out = np.asarray(x, float), 0.0
    for _ in range(8):  # move to where the series is exact
        out, x = out - 1 / x, x + 1
    y = 1 / (x * x)
    return out + np.log(x) - 0.5 / x - y * (1 / 12 - y * (1 / 120 - y * (1 / 252 - y * (1 / 240 - y / 132))))


def trigamma(x):
    """The slope of digamma."""
    x, out = np.asarray(x, float), 0.0
    for _ in range(8):
        out, x = out + 1 / (x * x), x + 1
    y = 1 / (x * x)
    return out + 1 / x + y / 2 + y / x * (1 / 6 - y * (1 / 30 - y * (1 / 42 - y * (1 / 30 - y * 5 / 66))))


def log_gamma(x):
    """The logarithm of the gamma function, for x above 0."""
    x, out = np.asarray(x, float), 0.0
    for _ in range(8):
        out, x = out - np.log(x), x + 1
    y = 1 / (x * x)
    return out + (x - 0.5) * np.log(x) - x + 0.5 * math.log(2 * math.pi) + (1 / 12 - y * (1 / 360 - y * (1 / 1260 - y / 1680))) / x


def _fraction(first, step, most=10_000):
    """A continued fraction (Lentz's method). step(m) gives the pairs (top, bottom) of its m-th part."""
    d = 1 / np.where(np.abs(first) < TINY, TINY, first)
    out = d
    c = np.where(np.abs(first) < TINY, 1 / TINY, np.inf)
    for m in range(1, most):
        for top, bottom in step(m):
            d = bottom + top * d
            d = 1 / np.where(np.abs(d) < TINY, TINY, d)
            c = bottom + top / c
            c = np.where(np.abs(c) < TINY, TINY, c)
            out = out * c * d
        if np.all(np.abs(c * d - 1) < 1e-12):
            break
    return out


def gamma_tails(a, x):
    """The chance that a value from the gamma distribution with shape a and scale 1 is below x, and above it."""
    a, x = np.broadcast_arrays(np.asarray(a, float), np.asarray(x, float))
    if a.max() > LARGE:  # Wilson and Hilferty's approximation
        return normal_tails((np.cbrt(np.maximum(x, 0) / a) - 1 + 1 / (9 * a)) * 3 * np.sqrt(a))
    lower = np.zeros(x.shape)
    upper = np.ones(x.shape)
    front = np.exp(a * np.log(np.maximum(x, TINY)) - x - log_gamma(a))
    left = (x > 0) & (x < a + 1)
    if left.any():
        p, q = a[left], x[left]
        term = total = 1 / p
        for i in range(1, 10_000):
            term = term * q / (p + i)
            total = total + term
            if np.all(term < total * 1e-14):
                break
        lower[left] = np.minimum(front[left] * total, 1)
        upper[left] = 1 - lower[left]
    right = x >= a + 1
    if right.any():
        p, b = a[right], x[right] + 1 - a[right]
        upper[right] = np.clip(front[right] * _fraction(b, lambda m: [(-m * (m - p), b + 2 * m)]), 0, 1)
        lower[right] = 1 - upper[right]
    return lower, upper


def beta_tails(a, b, x, rest=None):
    """The chance that a value from the beta distribution is below x, and above it. rest is 1 - x, if it is known better."""
    rest = 1 - x if rest is None else rest
    a, b, x, rest = np.broadcast_arrays(*(np.asarray(t, float) for t in (a, b, x, rest)))
    if (a + b).max() > LARGE and min(a.min(), b.min()) > 10:  # the cube roots of two gamma values, which are nearly normal
        u, w = np.cbrt(b * x), np.cbrt(a * rest)
        z = 3 * (u * (1 - 1 / (9 * b)) - w * (1 - 1 / (9 * a))) / np.sqrt(np.maximum(u * u / b + w * w / a, TINY))
        return normal_tails(z)
    swap = x > (a + 1) / (a + b + 2)
    p, q, s, r = np.where(swap, b, a), np.where(swap, a, b), np.where(swap, rest, x), np.where(swap, x, rest)
    s, r = np.maximum(s, 0), np.maximum(r, TINY)

    def parts(m):
        yield m_part(-(p + m - 1) * (p + q + m - 1) * s / ((p + 2 * m - 2) * (p + 2 * m - 1)))
        yield m_part(m * (q - m) * s / ((p + 2 * m - 1) * (p + 2 * m)))

    def m_part(top):
        return top, 1.0
    front = np.exp(log_gamma(p + q) - log_gamma(p) - log_gamma(q) + p * np.log(np.maximum(s, TINY)) + q * np.log(r)) / p
    one = np.clip(front * _fraction(np.ones(s.shape), parts), 0, 1)
    return np.where(swap, 1 - one, one), np.where(swap, one, 1 - one)


# ---------------------------------------------------------------- the distributions

class Distribution:
    """A distribution that can be fitted. Each parameter in positive is above 0. inside says which values it can have."""

    name = heading = ""
    parameters = positive = ()
    inside = None  # None for any value, "above 0" or "between 0 and 1"
    standard = None  # if the statistic depends only on the number of values, the parameters to draw samples with

    def fit(self, x):
        """The parameters for each row of x."""

    def tails(self, x, *parameters):
        """The chance of a value below each x, and above it."""

    def log_density(self, x, *parameters):
        """The logarithm of the density at each x."""

    def draw(self, random, size, *parameters):
        """Random values."""


def _around(x):
    """The values as distances from their mean, in standard deviations. This keeps the digits of large numbers."""
    mean = x.mean(axis=1, keepdims=True)
    sd = x.std(axis=1, keepdims=True)
    return mean, sd, (x - mean) / sd


class Normal(Distribution):
    name, heading, parameters, positive, standard = "normal", "Normal", ("mean", "sd"), ("sd",), (0.0, 1.0)

    def fit(self, x):
        return x.mean(axis=1), x.std(axis=1)

    def tails(self, x, mean, sd):
        return normal_tails((x - mean) / sd)

    def log_density(self, x, mean, sd):
        return -0.5 * ((x - mean) / sd) ** 2 - np.log(sd) - 0.5 * math.log(2 * math.pi)

    def draw(self, random, size, mean, sd):
        return random.normal(mean, sd, size)


class StudentsT(Distribution):
    name, heading, parameters = "students_t", "Student's t", ("location", "scale", "df")
    positive = ("scale", "df")

    def fit(self, x):
        middle, spread, z = _around(x)
        at, log_scale, df = np.median(z, axis=1, keepdims=True), np.full(middle.shape, math.log(0.8)), np.full(middle.shape, 5.0)
        exact, most = (1e-9, 300) if len(x) == 1 else (1e-4, 60)  # many samples only have to be close
        for _ in range(most):  # Fisher's scoring, which uses the expected curvature of the likelihood
            scale = np.exp(log_scale)
            r = (z - at) / scale
            square = r * r
            weight = (df + 1) / (df + square)
            on_at = (weight * r).mean(axis=1, keepdims=True)
            on_scale = (weight * square).mean(axis=1, keepdims=True) - 1
            on_df = 0.5 * (digamma((df + 1) / 2) - digamma(df / 2) - 1 / df - np.log1p(square / df).mean(axis=1, keepdims=True)
                           + (weight * square).mean(axis=1, keepdims=True) / df)
            aa, ab = 2 * df / (df + 3), -2 / ((df + 1) * (df + 3))
            bb = (trigamma(df / 2) - trigamma((df + 1) / 2)) / 4 - (df + 5) / (2 * df * (df + 1) * (df + 3))
            across = aa * bb - ab * ab
            by_df = np.where(across > 0, (aa * on_df - ab * on_scale) / np.maximum(across, TINY), on_df * df * df)
            new = np.clip(df * np.exp(np.clip(by_df / df, -0.7, 0.7)), 1, MOST_DF)
            held = new == df  # at a limit, so only the others move
            by_scale = np.where(held, on_scale / aa, (on_scale - ab * by_df) / aa)
            move = on_at * scale * (df + 3) / (df + 1)
            at, log_scale = at + move, log_scale + np.clip(by_scale, -0.7, 0.7)
            done = max(np.abs(move).max(), np.abs(by_scale).max(), np.abs(new / df - 1).max()) < exact
            df = new
            if done:
                break
        return (middle + spread * at)[:, 0], (spread * np.exp(log_scale))[:, 0], df[:, 0]

    def tails(self, x, location, scale, df):
        z = (x - location) / scale
        square = z * z
        both = beta_tails(df / 2, 0.5, df / (df + square), square / (df + square))[0] / 2
        return np.where(z < 0, both, 1 - both), np.where(z < 0, 1 - both, both)

    def log_density(self, x, location, scale, df):
        z = (x - location) / scale
        return (log_gamma((df + 1) / 2) - log_gamma(df / 2) - 0.5 * np.log(df * math.pi) - np.log(scale)
                - (df + 1) / 2 * np.log1p(z * z / df))

    def draw(self, random, size, location, scale, df):
        return location + scale * random.standard_t(df, size)


class Logistic(Distribution):
    name, heading, parameters, positive, standard = "logistic", "Logistic", ("location", "scale"), ("scale",), (0.0, 1.0)

    def fit(self, x):
        middle, spread, z = _around(x)
        at, log_scale = np.zeros(middle.shape), np.full(middle.shape, math.log(math.sqrt(3) / math.pi))
        for _ in range(200):
            scale = np.exp(log_scale)
            r = (z - at) / scale
            pull = np.tanh(r / 2)
            move = 3 * scale * pull.mean(axis=1, keepdims=True)
            wider = np.clip(9 / (3 + math.pi ** 2) * ((r * pull).mean(axis=1, keepdims=True) - 1), -0.7, 0.7)
            at, log_scale = at + move, log_scale + wider
            if max(np.abs(move).max(), np.abs(wider).max()) < 1e-10:
                break
        return (middle + spread * at)[:, 0], (spread * np.exp(log_scale))[:, 0]

    def tails(self, x, location, scale):
        z = np.clip((x - location) / scale, -700, 700)
        return 1 / (1 + np.exp(-z)), 1 / (1 + np.exp(z))

    def log_density(self, x, location, scale):
        z = np.abs((x - location) / scale)
        return -z - 2 * np.log1p(np.exp(-z)) - np.log(scale)

    def draw(self, random, size, location, scale):
        return random.logistic(location, scale, size)


class SmallestExtremeValue(Distribution):
    name, heading = "smallest_extreme_value", "Smallest extreme value"
    parameters, positive, standard = ("location", "scale"), ("scale",), (0.0, 1.0)

    def fit(self, x):
        middle, spread, z = _around(x)
        top = z.max(axis=1, keepdims=True)
        scale = np.full(middle.shape, math.sqrt(6) / math.pi)
        for _ in range(100):  # Newton's method for the scale, on which the location depends
            w = np.exp((z - top) / scale)
            total = w.sum(axis=1, keepdims=True)
            mean = (w * z).sum(axis=1, keepdims=True) / total
            varied = (w * (z - mean) ** 2).sum(axis=1, keepdims=True) / total
            new = np.clip(scale + (mean - scale) / (1 + varied / scale ** 2), scale / 3, scale * 3)
            done = np.abs(new / scale - 1).max() < 1e-12
            scale = new
            if done:
                break
        at = top + scale * np.log(np.exp((z - top) / scale).mean(axis=1, keepdims=True))
        return (middle + spread * at)[:, 0], (spread * scale)[:, 0]

    def tails(self, x, location, scale):
        t = np.exp(np.minimum((x - location) / scale, 700))
        return -np.expm1(-t), np.exp(-t)

    def log_density(self, x, location, scale):
        z = (x - location) / scale
        return z - np.exp(np.minimum(z, 700)) - np.log(scale)

    def draw(self, random, size, location, scale):
        return location - scale * random.gumbel(0, 1, size)


class LargestExtremeValue(SmallestExtremeValue):
    """The smallest extreme value distribution, turned around."""

    name, heading = "largest_extreme_value", "Largest extreme value"

    def fit(self, x):
        location, scale = super().fit(-x)
        return -location, scale

    def tails(self, x, location, scale):
        return super().tails(-x, -location, scale)[::-1]

    def log_density(self, x, location, scale):
        return super().log_density(-x, -location, scale)

    def draw(self, random, size, location, scale):
        return -super().draw(random, size, -location, scale)


class Exponential(Distribution):
    name, heading, parameters, positive, inside, standard = "exponential", "Exponential", ("mean",), ("mean",), "above 0", (1.0,)

    def fit(self, x):
        return (x.mean(axis=1),)

    def tails(self, x, mean):
        return -np.expm1(-x / mean), np.exp(-x / mean)

    def log_density(self, x, mean):
        return -x / mean - np.log(mean)

    def draw(self, random, size, mean):
        return random.exponential(mean, size)


class Gamma(Distribution):
    name, heading, parameters, inside = "gamma", "Gamma", ("shape", "scale"), "above 0"
    positive = parameters

    def fit(self, x):
        mean = x.mean(axis=1)
        share = x / mean[:, None]
        u = share - 1
        logs = np.where(np.abs(u) < 0.5, np.log1p(np.maximum(u, -0.5)), np.log(np.maximum(share, TINY)))  # each keeps its digits
        gap = np.maximum((u - logs).mean(axis=1), 1e-15)  # the logarithm of the mean, less the mean of the logarithms
        shape = (3 - gap + np.sqrt((gap - 3) ** 2 + 24 * gap)) / (12 * gap)
        for _ in range(20):
            if shape.min() > 1e4:
                break  # the start is exact here
            step = (np.log(shape) - digamma(shape) - gap) / (1 / shape - trigamma(shape))
            shape = np.where(shape > 1e4, shape, np.maximum(shape - step, shape / 3))
            if np.abs(step / shape).max() < 1e-12:
                break
        return shape, mean / shape

    def tails(self, x, shape, scale):
        return gamma_tails(shape, x / scale)

    def log_density(self, x, shape, scale):
        return (shape - 1) * np.log(x) - x / scale - log_gamma(shape) - shape * np.log(scale)

    def draw(self, random, size, shape, scale):
        return np.maximum(random.gamma(shape, scale, size), TINY)


class Lognormal(Distribution):
    name, heading, parameters, inside = "lognormal", "Lognormal", ("mean_of_log", "sd_of_log"), "above 0"
    positive, standard, of_log = ("sd_of_log",), (0.0, 1.0), Normal()

    def fit(self, x):
        return self.of_log.fit(np.log(x))

    def tails(self, x, mean, sd):
        return self.of_log.tails(np.log(x), mean, sd)

    def log_density(self, x, mean, sd):
        return self.of_log.log_density(np.log(x), mean, sd) - np.log(x)

    def draw(self, random, size, mean, sd):
        return np.exp(self.of_log.draw(random, size, mean, sd))


class Weibull(Distribution):
    name, heading, parameters, inside = "weibull", "Weibull", ("shape", "scale"), "above 0"
    positive, standard, of_log = parameters, (1.0, 1.0), SmallestExtremeValue()

    def fit(self, x):
        location, scale = self.of_log.fit(np.log(x))
        return 1 / scale, np.exp(location)

    def tails(self, x, shape, scale):
        return self.of_log.tails(np.log(x), np.log(scale), 1 / shape)

    def log_density(self, x, shape, scale):
        return self.of_log.log_density(np.log(x), np.log(scale), 1 / shape) - np.log(x)

    def draw(self, random, size, shape, scale):
        return np.maximum(scale * random.weibull(shape, size), TINY)


class Beta(Distribution):
    name, heading, parameters, inside = "beta", "Beta", ("alpha", "beta"), "between 0 and 1"
    positive = parameters

    def fit(self, x):
        low, high, mean = np.log(x).mean(axis=1), np.log1p(-x).mean(axis=1), x.mean(axis=1)
        total = np.maximum(mean * (1 - mean) / x.var(axis=1) - 1, 0.1)
        a, b = mean * total, (1 - mean) * total
        for _ in range(100):  # Newton's method
            both, t = digamma(a + b), trigamma(a + b)
            on_a, on_b = low - digamma(a) + both, high - digamma(b) + both
            p, q = trigamma(a) - t, trigamma(b) - t
            across = p * q - t * t
            new_a, new_b = a + (q * on_a + t * on_b) / across, b + (t * on_a + p * on_b) / across
            new_a, new_b = np.clip(new_a, a / 3, a * 3), np.clip(new_b, b / 3, b * 3)
            done = max(np.abs(new_a / a - 1).max(), np.abs(new_b / b - 1).max()) < 1e-10
            a, b = new_a, new_b
            if done:
                break
        return a, b

    def tails(self, x, a, b):
        return beta_tails(a, b, x)

    def log_density(self, x, a, b):
        return (a - 1) * np.log(x) + (b - 1) * np.log1p(-x) + log_gamma(a + b) - log_gamma(a) - log_gamma(b)

    def draw(self, random, size, a, b):
        return np.clip(random.beta(a, b, size), TINY, 1 - 1e-16)


DISTRIBUTIONS = {d.name: d for d in (Normal(), StudentsT(), Logistic(), SmallestExtremeValue(), LargestExtremeValue(), Exponential(),
                                     Gamma(), Lognormal(), Weibull(), Beta())}


# ---------------------------------------------------------------- how well they fit

def anderson_darling(x, distribution, parameters):
    """The Anderson-Darling statistic of each row of x, which is sorted."""
    n = x.shape[1]
    below, above = distribution.tails(x, *(np.reshape(p, (-1, 1)) for p in parameters))
    logs = np.log(np.maximum(below, TINY)) + np.log(np.maximum(above, TINY))[:, ::-1]
    return -n - logs @ (2 * np.arange(1, n + 1) - 1) / n


@functools.lru_cache(maxsize=256)
def _simulated(name, parameters, n):
    """The sorted statistics of samples from a distribution, each compared with its own fit."""
    distribution = DISTRIBUTIONS[name]
    x = np.sort(distribution.draw(np.random.default_rng(1), (SAMPLES, n), *parameters), axis=1)
    x = x[x[:, 0] < x[:, -1]]
    return np.sort(anderson_darling(x, distribution, distribution.fit(x)))


def p_value(statistic, distribution, parameters, n):
    """How often samples from the fitted distribution are at least this far from their own fit."""
    found = _simulated(distribution.name, distribution.standard or parameters, min(n, LONGEST))
    return (1 + len(found) - int(np.searchsorted(found, statistic))) / (1 + len(found))


def standard_errors(x, distribution, parameters):
    """The standard error of each parameter, from the curvature of the likelihood. None if it can't be found."""
    def likelihood(at):
        return float(distribution.log_density(x, *at).sum())
    best, k = likelihood(parameters), len(parameters)
    steps = []
    for i, value in enumerate(parameters):  # steps over which the likelihood changes just enough to measure
        step = (abs(value) or 1.0) * 1e-3
        for _ in range(60):
            fall = best - likelihood([p + step * (j == i) for j, p in enumerate(parameters)])
            if 1e-4 < fall < 1e-2:
                break
            step *= min(max(math.sqrt(1e-3 / fall), 0.01), 100) if fall > 0 else 10 if fall == 0 else 0.5
        steps.append(step)

    def moved(i, a, j, b):
        return likelihood([p + steps[t] * (a * (t == i) + b * (t == j)) for t, p in enumerate(parameters)])
    curve = np.empty((k, k))
    for i in range(k):
        curve[i, i] = 2 * best - moved(i, 1, i, 0) - moved(i, -1, i, 0)
        for j in range(i):
            curve[i, j] = curve[j, i] = (moved(i, 1, j, -1) + moved(i, -1, j, 1) - moved(i, 1, j, 1) - moved(i, -1, j, -1)) / 4
    try:
        spread = np.diag(np.linalg.inv(curve))
    except np.linalg.LinAlgError:
        return None
    return [step * math.sqrt(s) for step, s in zip(steps, spread)] if np.all(spread > 0) else None


def fit(x, distribution):
    """Fit one distribution to some sorted numbers. Returns a dictionary, or words that say why it can't be fitted."""
    if distribution.inside == "above 0" and x[0] <= 0 or distribution.inside == "between 0 and 1" and (x[0] <= 0 or x[-1] >= 1):
        return f"needs values {distribution.inside}"
    parameters = tuple(float(p[0]) for p in distribution.fit(x[None, :]))
    if distribution.name == "students_t":
        if parameters[2] >= MOST_DF:
            return "has heavier tails than these values, and comes to the normal distribution"
        if parameters[1] < 1e-6 * x.std():
            return "can't be fitted when so many values are the same"
    k, n = len(parameters), len(x)
    likelihood = float(distribution.log_density(x, *parameters).sum())
    if not all(map(math.isfinite, (*parameters, likelihood))):
        return "can't be fitted to these values"
    statistic = float(anderson_darling(x[None, :], distribution, parameters)[0])
    return {"distribution": distribution, "parameters": parameters, "statistic": statistic,
            "p_value": p_value(statistic, distribution, parameters, n), "log_likelihood": likelihood,
            "aicc": 2 * k - 2 * likelihood + 2 * k * (k + 1) / (n - k - 1),
            "standard_errors": standard_errors(x, distribution, parameters)}


# ---------------------------------------------------------------- a smooth curve

def smooth_density(x):
    """A kernel density: a small normal curve around every value, added up. Returns its bandwidth and a function.

    The bandwidth, the standard deviation of the small curves, follows Silverman's rule of thumb.
    """
    q1, q3 = np.quantile(x, [0.25, 0.75])
    sd = float(x.std(ddof=1))
    bandwidth = 0.9 * (min(sd, float(q3 - q1) / 1.34) or sd) * len(x) ** -0.2
    places, weights = x, np.full(len(x), 1 / len(x))
    if len(x) > 5000:  # many values are first counted in narrow ranges
        most = min(20_000, max(200, math.ceil((x.max() - x.min()) / bandwidth * 50)))
        counts, edges = np.histogram(x, most)
        places, weights = ((edges[1:] + edges[:-1]) / 2)[counts > 0], counts[counts > 0] / len(x)

    def density(at):
        return np.array([weights @ np.exp(-0.5 * ((a - places) / bandwidth) ** 2) for a in at]) / (bandwidth * math.sqrt(2 * math.pi))
    return bandwidth, density
