"""Summary statistics of one set of numbers. Every part of the program uses these."""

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
