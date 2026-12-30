"""Summary statistics of one set of numbers. Every part of the program uses these."""

import math

import numpy as np

from .errors import StatError


def _quantile(p):
    # Linear interpolation: the default in R (type 7), NumPy and Excel.
    return lambda x: float(np.quantile(x, p)) if len(x) else None


# name: (what it is, function of an array with no missing values)
STATISTICS = {
    "count": ("Number of values that are not missing", len),
    "mean": ("Average", lambda x: float(np.mean(x)) if len(x) else None),
    "sd": ("Standard deviation (divides by n - 1)", lambda x: _sd(x)),
    "min": ("Smallest value", lambda x: x.min() if len(x) else None),
    "q1": ("First quartile", _quantile(0.25)),
    "median": ("Middle value", _quantile(0.5)),
    "q3": ("Third quartile", _quantile(0.75)),
    "max": ("Largest value", lambda x: x.max() if len(x) else None),
    "sum": ("Total", lambda x: float(np.sum(x)) if len(x) else None),
}
ANY_TYPE = ("count",)
DATES_TOO = ("count", "min", "max")


def _sd(x):
    if len(x) < 2:
        return None
    if x.min() == x.max():
        return 0.0
    return float(np.std(x, ddof=1))


def applies(statistic, type):
    """Can this statistic be worked out for a column of this type?"""
    return type == "number" or statistic in (DATES_TOO if type == "date" else ANY_TYPE)


def compute(statistic, present, type="number", name="the column"):
    """One statistic of an array that has had its missing values removed."""
    if not applies(statistic, type):
        raise StatError(f'The {statistic} needs numbers, but "{name}" holds {type} values.')
    result = STATISTICS[statistic][1](present)
    return float(result) if isinstance(result, int) else result


def grouped(statistic, data, missing, codes, n_groups, type="number", name="the column"):
    """The statistic within each group. codes gives each row's group, -1 for none."""
    keep = ~missing & (codes >= 0)
    by = np.argsort(codes[keep], kind="stable")
    sorted_data, sorted_codes = data[keep][by], codes[keep][by]
    edges = np.searchsorted(sorted_codes, np.arange(n_groups + 1))
    return [compute(statistic, sorted_data[edges[g]:edges[g + 1]], type, name) for g in range(n_groups)]


# ---------------------------------------------------------------- the t distribution

def _beta_fraction(a, b, x):
    """The continued fraction for the incomplete beta function (Lentz's method)."""
    tiny = 1e-300
    c, d = 1.0, 1 / max(1 - (a + b) * x / (a + 1), tiny)
    out = d
    for m in range(1, 500):
        for top in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + top * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + top / c
            c = c if abs(c) > tiny else tiny
            out *= c * d
        if abs(c * d - 1) < 1e-15:
            break
    return out


def t_probability(t, df):
    """The chance that a value from the t distribution is at most t."""
    a, b, x = df / 2, 0.5, df / (df + t * t)
    if x == 1:  # t is 0, or too small to tell from it
        return 0.5
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        tail = front * _beta_fraction(a, b, x) / a
    else:
        tail = 1 - front * _beta_fraction(b, a, 1 - x) / b
    return 1 - tail / 2 if t > 0 else tail / 2


def t_quantile(p, df):
    """The value that the t distribution is at most with chance p."""
    if p < 0.5:
        return -t_quantile(1 - p, df)
    low, high = 0.0, 1.0
    while t_probability(high, df) < p:
        high *= 2
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if t_probability(middle, df) < p else (low, middle)
    return (low + high) / 2


# ---------------------------------------------------------------- lines through points

def line_of_fit(x, y):
    """The least squares line through some points, or None if there isn't one.

    Returns a dictionary: count, intercept, slope, r_squared (None when y never changes), and band, a
    function giving half the width of the 95% confidence band for the mean at some x (None below 3 points).
    """
    n = len(x)
    if n < 2 or x.min() == x.max():
        return None
    middle, level = x.mean(), y.mean()
    dx, dy = x - middle, y - level
    sxx, syy = float(dx @ dx), float(dy @ dy)
    if not sxx:
        return None
    slope = float(dx @ dy) / sxx
    left = dy - slope * dx
    sse = float(left @ left)
    band = None
    if n > 2:
        s, t = math.sqrt(sse / (n - 2)), t_quantile(0.975, n - 2)

        def band(at):
            return t * s * np.sqrt(1 / n + (at - middle) ** 2 / sxx)
    return {"count": n, "intercept": float(level - slope * middle), "slope": slope,
            "r_squared": 1 - sse / syy if syy else None, "band": band}


def smooth_curve(x, y, at, span=2 / 3):
    """A curve through points by local linear regression (loess) with tricube weights, worked out at some x."""
    n = len(x)
    near = min(n, max(2, int(n * span + 1e-5)))
    out = np.empty(len(at))
    for i, place in enumerate(at):
        dx = x - place
        far = np.abs(dx)
        reach = np.partition(far, near - 1)[near - 1]
        w = np.clip(1 - (far / reach) ** 3, 0, None) ** 3 if reach > 0 else (far == 0).astype(float)
        total = w.sum()
        if not total:  # every nearby point is exactly at the edge of the span
            w = (far <= reach).astype(float)
            total = w.sum()
        mx, my = (w @ dx) / total, (w @ y) / total
        sxx = w @ (dx - mx) ** 2
        slope = (w @ ((dx - mx) * (y - my))) / sxx if sxx > 1e-12 * total * max(reach, 1e-300) ** 2 else 0.0
        out[i] = my - slope * mx
    return out


def box(present):
    """The parts of a box plot. The whiskers reach the last values within 1.5 times the box's length of it."""
    q1, median, q3 = (float(q) for q in np.quantile(present, [0.25, 0.5, 0.75]))
    inside = present[(present >= q1 - 1.5 * (q3 - q1)) & (present <= q3 + 1.5 * (q3 - q1))]
    return {"count": len(present), "low": min(q1, float(inside.min())), "q1": q1, "median": median, "q3": q3,
            "high": max(q3, float(inside.max()))}
