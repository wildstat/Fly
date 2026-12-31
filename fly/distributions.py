"""Probability distributions, for tests and intervals.

A tail is worked out directly and not as 1 minus the rest, so very small p values keep their digits.
"""

import functools
import math

import numpy as np

TINY = 1e-300


def _beta_fraction(a, b, x):
    """The continued fraction for the incomplete beta function (Lentz's method)."""
    c, d = 1.0, 1 / max(1 - (a + b) * x / (a + 1), TINY)
    out = d
    for m in range(1, 20_000):
        for top in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + top * d
            d = 1 / (d if abs(d) > TINY else TINY)
            c = 1 + top / c
            c = c if abs(c) > TINY else TINY
            out *= c * d
        if abs(c * d - 1) < 1e-15:
            break
    return out


def _beta_share(a, b, x, rest):
    """The incomplete beta function, from 0 to 1. rest is 1 - x, given separately so that neither loses digits."""
    if x <= 0 or rest <= 0:
        return 0.0 if x <= 0 else 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(rest))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_fraction(a, b, x) / a
    return 1 - front * _beta_fraction(b, a, rest) / b


def t_two_sided(t, df):
    """The chance that a value from the t distribution is at least this far from 0, in either direction."""
    square = t * t
    return _beta_share(df / 2, 0.5, df / (df + square), square / (df + square)) if math.isfinite(square) else 0.0


def t_probability(t, df):
    """The chance that a value from the t distribution is at most t."""
    tail = t_two_sided(t, df) / 2
    return 1 - tail if t > 0 else tail


def t_quantile(p, df):
    """The value that the t distribution is at most with chance p."""
    if p < 0.5:
        return -t_quantile(1 - p, df)
    return _find(lambda t: t_probability(t, df), p)


def _find(probability, p):
    """The value above 0 at which a rising probability reaches p."""
    low, high = 0.0, 1.0
    while probability(high) < p:
        low, high = high, high * 2
    for _ in range(100):
        middle = (low + high) / 2
        if not low < middle < high:
            break
        low, high = (middle, high) if probability(middle) < p else (low, middle)
    return (low + high) / 2


def f_upper(f, df1, df2):
    """The chance that a value from the F distribution is at least f."""
    if not math.isfinite(f):
        return 0.0
    total = df2 + df1 * f
    return _beta_share(df2 / 2, df1 / 2, df2 / total, df1 * f / total)


def chi_square_upper(x, df):
    """The chance that a value from the chi-square distribution is at least x."""
    a, x = df / 2, x / 2
    if x <= 0:
        return 1.0
    front = math.exp(a * math.log(x) - x - math.lgamma(a))
    if x < a + 1:  # the series for the lower part
        term = total = 1 / a
        n = a
        while abs(term) > abs(total) * 1e-16:
            n += 1
            term *= x / n
            total += term
        return 1 - front * total
    b = x + 1 - a  # the continued fraction for the upper part
    c, d = 1 / TINY, 1 / b
    out = d
    for i in range(1, 20_000):
        top = -i * (i - a)
        b += 2
        d = top * d + b
        d = 1 / (d if abs(d) > TINY else TINY)
        c = b + top / c
        c = c if abs(c) > TINY else TINY
        out *= c * d
        if abs(c * d - 1) < 1e-15:
            break
    return front * out


def normal_two_sided(z):
    """The chance that a value from the normal distribution is at least this far from 0, in either direction."""
    return math.erfc(abs(z) / math.sqrt(2))


NORMAL_975 = 1.959963984540054  # 95% of the normal distribution is within this distance of 0


# ---------------------------------------------------------------- the studentized range, for comparing every pair of groups

STEP = 0.02


@functools.lru_cache(maxsize=64)
def _range_table(groups):
    """The chance that the range of some normal values is at most w, and its slope, for w = 0, 0.02, 0.04..."""
    erfc = np.frompyfunc(math.erfc, 1, 1)
    z = np.arange(-9, 9.05, 0.1)[:, None]
    w = np.arange(0, 20 + STEP / 2, STEP)[None, :]
    density = np.exp(-z * z / 2) / math.sqrt(2 * math.pi)
    # the difference of two lower tails, or of two upper ones where both are near 1
    lower = erfc(-z / math.sqrt(2)).astype(float) / 2
    between = np.clip(lower - erfc((w - z) / math.sqrt(2)).astype(float) / 2, 0, 1)
    shifted = np.exp(-(z - w) ** 2 / 2) / math.sqrt(2 * math.pi)
    chance = groups * 0.1 * (density * between ** (groups - 1)).sum(axis=0)
    slope = groups * (groups - 1) * 0.1 * (density * shifted * between ** (groups - 2)).sum(axis=0)
    return np.minimum(chance, 1), slope


def _range_probability(w, groups):
    """The chance that the range of some normal values is at most w, read from the table with cubic curves."""
    chance, slope = _range_table(groups)
    w = np.minimum(w, 20 - 1e-9)
    i = (w / STEP).astype(int)
    s = w / STEP - i
    return ((1 + 2 * s) * (1 - s) ** 2 * chance[i] + s * (1 - s) ** 2 * STEP * slope[i]
            + s * s * (3 - 2 * s) * chance[i + 1] + s * s * (s - 1) * STEP * slope[i + 1])


def studentized_range_upper(q, groups, df):
    """The chance that the studentized range of some groups is at least q."""
    if not math.isfinite(q):
        return 0.0
    reach = math.sqrt(40 / df)
    u = np.linspace(-(40 / df + reach), reach, 400)  # the logarithm of the estimated standard deviation
    log_density = math.log(2) + df / 2 * math.log(df / 2) - math.lgamma(df / 2) + df * u - df * np.exp(2 * u) / 2
    weight = np.exp(log_density)
    weight /= weight.sum()
    return float(min(1, max(0, weight @ (1 - _range_probability(q * np.exp(u), groups)))))


def studentized_range_quantile(p, groups, df):
    """The value that the studentized range of some groups is at most with chance p."""
    return _find(lambda q: 1 - studentized_range_upper(q, groups, df), p)
