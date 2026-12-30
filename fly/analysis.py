"""One variable and two variable analysis.

What is done depends only on what the columns are treated as, so there is little to choose:

    one variable    continuous             statistics, quantiles, and a test of the mean if asked for
                    groups                 how many rows each group has
    two variables   continuous by continuous    a line of fit
                    continuous by groups        a comparison of means
                    groups by groups            counts, percents and a test of independence
                    two groups by continuous    logistic regression

With an overlay column, all of this is done for each of its groups. They share each graph, and each table of results.

Each function here takes plain arrays and gives words and output tables, so the arithmetic can be tested alone. All
intervals are 95% intervals.
"""

import copy
import math

import numpy as np

from . import distributions as d
from . import stats
from . import values as v
from .column import Column
from .errors import StatError
from .report import Heading, OutputColumn, OutputTable, Picture, Report, Words

MOST_LEVELS = 200  # groups that can be analyzed
MOST_ACROSS = 30  # groups that can be the columns of a table of counts
MOST_OVERLAID = 12  # groups of the overlay column
MOST_COMPARED = 12  # groups for which every pair is compared
SIZE = {"width": 480, "height": 300, "title": ""}  # of each graph. The heading above it says what it shows
GROUPS_HINT = "Treat it as continuous if its values are amounts."

VALUE = OutputColumn("value", "text")
COUNT = OutputColumn("count", "count")
P_VALUE = OutputColumn("p_value", "p_value")
LOWER, UPPER = OutputColumn("lower", "number", "lower 95%"), OutputColumn("upper", "number", "upper 95%")
SD, STANDARD_ERROR = OutputColumn("sd"), OutputColumn("standard_error")
F = OutputColumn("f", "statistic", "F")
T, DF = OutputColumn("t", "statistic"), OutputColumn("df", "df")


def one_variable(table, columns, overlay, test_mean):
    """The report of a one variable analysis."""
    chosen = [table.column(x) for x in columns]
    if not chosen:
        raise StatError("Choose at least one column to analyze.")
    amounts = [c for c in chosen if c.measure == "continuous" and c.type == "number"]
    if test_mean is not None:
        if isinstance(test_mean, bool) or not isinstance(test_mean, (int, float, np.number)) or not math.isfinite(test_mean):
            raise StatError("test_mean must be a number.")
        if not amounts:
            raise StatError("Only a continuous column of numbers has a mean to test.")
    original, (table, over) = table, _keep(table, overlay, chosen)
    included, parts = ~table._state.excluded, over.notes[:]
    for c in chosen:
        missing = c.missing()
        parts.append(Heading(c.name))
        if not (included & ~missing).any():
            parts.append(Words("There are no values to analyze. Every row is excluded or has a missing value."))
            continue
        pictures = [_picture(table, c.name, overlay=over.name)]
        if c.measure != "continuous":
            levels, codes = c.codes()
            labels, found = _labels(c, levels), len(np.unique(codes[included & ~missing]))
            if found > MOST_LEVELS:
                parts.append(Words(f"This has {found:,} different values, and up to {MOST_LEVELS} groups can be "
                                   f"analyzed.{' ' + GROUPS_HINT if c.type != 'text' else ''}"))
                continue

            def describe(present, gaps, codes=codes, labels=labels):
                counts = np.bincount(codes[present], minlength=len(labels))
                return frequencies([(x, int(k)) for x, k in zip(labels, counts) if k], gaps)
        elif c.type == "date":
            def describe(present, gaps, data=c.data):
                days = data[present]
                return [OutputTable("Statistics", (
                    COUNT, OutputColumn("missing", "count"), OutputColumn("first", "text"), OutputColumn("last", "text")),
                    ((len(days), gaps, v.show(days.min()), v.show(days.max())),))]
        else:
            pictures.append(_picture(table, c.name, overlay=over.name, graph_type="box_plot"))

            def describe(present, gaps, data=c.data):
                return describe_amounts(data[present], gaps, test_mean)
        parts += pictures + over.each(
            included & ~missing, lambda hit, group, missing=missing, describe=describe: describe(hit, int((group & missing).sum())))
    return Report(f"One variable analysis of {table.name}", parts, table=original,
                  analysis=("one_variable_analysis", {"columns": columns, "overlay": overlay, "test_mean": test_mean}))


def two_variables(table, ys, xs, overlay, equal_variances):
    """The report of a two variable analysis, with a part for each pair of a y and an x column."""
    ys, xs = [table.column(n) for n in ys], [table.column(n) for n in xs]
    if not ys or not xs:
        raise StatError("Choose at least one column for y and one for x.")
    for c in (*ys, *xs):
        if c.type == "date" and c.measure == "continuous":
            raise StatError(f'"{c.name}" holds dates, which can\'t be analyzed as amounts. Make a column of numbers from it with a '
                            "formula, or treat it as ordinal.")
    if both := [c.name for c in ys if any(c is x for x in xs)]:
        raise StatError(f'x and y must be different columns, and "{both[0]}" is on both.')
    original, (table, over) = table, _keep(table, overlay, [*ys, *xs])
    included, parts = ~table._state.excluded, over.notes[:]
    for y in ys:
        for x in xs:
            keep = included & ~y.missing() & ~x.missing()
            parts.append(Heading(f"{y.name} by {x.name}"))
            if not keep.any():
                parts.append(Words("There are no rows to analyze. Every row is excluded or has a missing value."))
                continue
            left_out = int(included.sum() - keep.sum())
            if left_out:
                parts.append(Words(f"{left_out:,} row{' is' if left_out == 1 else 's are'} left out because of a missing value."))
            parts += _pair(table, y, x, keep, over, equal_variances)
    return Report(f"Two variable analysis of {table.name}", parts, table=original,
                  analysis=("two_variable_analysis", {"y": [c.name for c in ys], "x": [c.name for c in xs], "overlay": overlay,
                                                      "equal_variances": equal_variances}))


def _pair(table, y, x, keep, over, equal_variances):
    """The parts of the report for one y and one x column."""
    groups = {}
    for c in (y, x):
        if c.measure != "continuous":
            levels, codes = c.codes()
            used = np.unique(codes[keep])
            if len(used) > MOST_LEVELS:
                hint = " " + GROUPS_HINT if c.type != "text" else ""
                return [Words(f"{c.name} has {len(used):,} different values, and up to {MOST_LEVELS} groups can be analyzed.{hint}")]
            labels = _labels(c, levels)
            groups[c.name] = [labels[i] for i in used], np.searchsorted(used, codes)  # only the rows in keep are looked up
    if not groups:
        residuals = np.full(len(keep), np.nan)

        def fit(hit, _):
            a, b = x.data[hit], y.data[hit]
            line = stats.line_of_fit(a, b)
            if line and len(a) > 2:  # worked out from the middle, as the line itself is, so that large numbers lose nothing
                residuals[hit] = (b - b.mean()) - line["slope"] * (a - a.mean())
            return line_of_fit(a, b, x.name, y.name)
        found = over.each(keep, fit)
        pictures = [_picture(table, x.name, y=y.name, overlay=over.name, graph_type="line_of_fit")]
        if not np.isnan(residuals).all():
            pictures.append(_residuals(residuals, x, over))
        return pictures + found
    if len(groups) == 2:
        (rows, i), (across, j) = groups[x.name], groups[y.name]
        if len(across) > MOST_ACROSS:
            return [Words(f"{y.name} has {len(across)} groups, and a table of counts can have {MOST_ACROSS} columns. "
                          f"Put {y.name} on x instead.")]

        def cross(hit, _):
            counts = np.zeros((len(rows), len(across)), int)
            np.add.at(counts, (i[hit], j[hit]), 1)
            return cross_table(counts, rows, across, x.name, y.name)
        # the bars already show y as an overlay, so the groups get panels
        size = {} if over.name is None else {"panels_across": over.name, "width": min(960, max(480, 160 + 200 * len(over.groups)))}
        return [_picture(table, x.name, overlay=y.name, stacked=True, **size), *over.each(keep, cross)]
    picture = _picture(table, x.name, y=y.name, overlay=over.name, graph_type="box_plot")
    if x.name in groups:
        labels, at = groups[x.name]

        def compare(hit, _):
            some = [(label, y.data[hit & (at == k)]) for k, label in enumerate(labels)]
            some = [(label, values) for label, values in some if len(values)]
            return compare_means([g for _, g in some], [label for label, _ in some], equal_variances)
        return [picture, *over.each(keep, compare)]
    labels, at = groups[y.name]
    if len(labels) != 2:
        count = "1 group" if len(labels) == 1 else f"{len(labels)} groups"
        return [picture, Words(f"{y.name} has {count}, and this analysis needs two. To compare the mean of {x.name} between the "
                               f"groups, put {x.name} on y and {y.name} on x.")]
    return [picture, *over.each(keep, lambda hit, _: logistic(x.data[hit], at[hit] == 1, x.name, y.name, labels))]


class Overlay:
    """The groups that an analysis is done for: those of the overlay column, or all rows together if there is none."""

    def __init__(self, column, included):
        self.column, self.name = column, column and column.name
        self.notes, self.groups = [], [("", included)]  # the label of each group, and its rows
        if column is None:
            return
        levels, codes = column.codes()
        used = np.unique(codes[included & (codes >= 0)])
        if len(used) > MOST_OVERLAID:
            raise StatError(f'"{column.name}" has {len(used):,} groups, and overlay can have {MOST_OVERLAID} in an analysis.')
        labels = _labels(column, levels)
        self.groups = [(labels[k], included & (codes == k)) for k in used]
        left_out = int((included & (codes < 0)).sum())
        if left_out:
            self.notes = [Words(f"{left_out:,} row{' is' if left_out == 1 else 's are'} left out because {column.name} is missing.")]

    def each(self, keep, analyze):
        """Do an analysis for each group, and put the results together.

        analyze is given which rows to use and all the rows of the group. Tables with the same title become one, in which
        the first column says which group a row is about. Words that are the same for every group are given once.
        """
        found = [(label, analyze(keep & group, group)) for label, group in self.groups if (keep & group).any()]
        if self.column is None:
            return found[0][1]
        from .table import Table
        said, tables = [[p.text for p in parts if isinstance(p, Words)] for _, parts in found], {}
        shared = {t for t in said[0] if all(t in texts for texts in said)}
        before = []  # shared words that come before any table, such as what is described
        for p in found[0][1]:
            if not isinstance(p, Words):
                break
            if p.text in shared:
                before.append(p.text)
        own = [Words(f"{label}: {t}") for (label, _), texts in zip(found, said) for t in texts if t not in shared]
        for label, parts in found:
            for t in parts:
                if isinstance(t, OutputTable):
                    columns, rows = tables.setdefault(t.title, (t.columns, []))
                    rows += [(label, *r) for r in t.rows]
        out = []
        for title, (columns, rows) in tables.items():
            first = OutputColumn(Table._clear("overlay", [c.name for c in columns]), "text", self.name)
            out.append(OutputTable(title, (first, *columns), tuple(rows)))
        after = [Words(t) for t in said[0] if t in shared and t not in before]
        return [*map(Words, before), *own, *out, *after]


def _keep(table, overlay, others):
    """The table as it is now, and its overlay. A report keeps this, so its graphs always agree with its numbers."""
    if overlay is not None and not isinstance(overlay, str):
        raise StatError("overlay needs the name of one column.")
    column = None if overlay is None else table.column(overlay)
    if any(column is c for c in others):
        raise StatError(f'overlay must be a different column from those that are analyzed, and "{overlay}" is used for both.')
    table = copy.copy(table)
    table._running = False
    over = Overlay(column, ~table._state.excluded)
    if column is not None:
        table._set(excluded=table._state.excluded | column.missing())
    return table, over


def _labels(column, levels):
    return [v.show(x, column.decimals if column.type == "number" else None) for x in levels]


def _picture(table, x, **settings):
    title = f"{settings['y']} by {x}" if "y" in settings else f"{settings['overlay']} by {x}" if "stacked" in settings else x
    return Picture(table.graph(x, **{**SIZE, **settings}), title)


def _residuals(residuals, x, over):
    """How far each point is from its line, which should show no pattern. Rows without a residual are missing."""
    from .table import Table
    columns = [x.change(formula=None)] + ([over.column.change(formula=None)] if over.column else [])
    title = Table._clear("residual", [c.name for c in columns])
    made = Table("residuals", [*columns, Column(title, "number", residuals)])
    graph = made.graph(x.name, y=title, overlay=over.name, graph_type="points", **SIZE)
    return Picture(graph, f"Residuals by {x.name}", in_window=False)


# ---------------------------------------------------------------- one variable

def describe_amounts(x, missing=0, test_mean=None):
    """Statistics and quantiles of some numbers, and a t test of their mean."""
    n, mean, sd = len(x), stats.compute("mean", x), stats.compute("sd", x)
    error = half = None
    if sd is not None:
        error = sd / math.sqrt(n)
        half = d.t_quantile(0.975, n - 1) * error
    reach = (None, None) if half is None else (mean - half, mean + half)
    out = [OutputTable("Statistics", (COUNT, OutputColumn("missing", "count"), OutputColumn("mean"), SD, STANDARD_ERROR, LOWER, UPPER),
                       ((n, missing, mean, sd, error, *reach),)),
           OutputTable("Quantiles", tuple(OutputColumn(s) for s in ("min", "q1", "median", "q3", "max")),
                       ([float(stats.compute(s, x)) for s in ("min", "q1", "median", "q3", "max")],))]
    if test_mean is None:
        return out
    if not error:
        return [*out, Words("The mean can't be tested, because that needs at least two different values.")]
    t = (mean - test_mean) / error
    return [*out, OutputTable("Test of the mean", (OutputColumn("tested_mean"), OutputColumn("difference"), T, DF, P_VALUE),
                              ((float(test_mean), mean - test_mean, t, n - 1, d.t_two_sided(t, n - 1)),))]


def frequencies(counted, missing=0):
    """How many rows each group has, from a list of (group, count). The intervals are Wilson's."""
    n, rows, z = sum(k for _, k in counted), [], d.NORMAL_975
    for label, k in counted:
        share, spread = k / n, 1 + z * z / n
        middle = (share + z * z / (2 * n)) / spread
        half = z / spread * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))
        low, high = (0.0 if k == 0 else middle - half), (1.0 if k == n else middle + half)
        rows.append((label, k, 100 * share, 100 * low, 100 * high))
    out = [OutputTable("Frequencies", (VALUE, COUNT, OutputColumn("percent", "percent"), OutputColumn("lower", "percent", "lower 95%"),
                                       OutputColumn("upper", "percent", "upper 95%")), tuple(rows))]
    total = f"{n:,} row{'' if n == 1 else 's'} in {len(counted)} group{'' if len(counted) == 1 else 's'}."
    return [*out, Words(total + (f" {missing:,} missing." if missing else ""))]


# ---------------------------------------------------------------- continuous by continuous

def line_of_fit(x, y, x_name="x", y_name="y"):
    """Simple linear regression by least squares."""
    n, fit = len(x), stats.line_of_fit(x, y)
    if fit is None:
        return [Words(f"No line can be fitted, because that needs two rows with different values of {x_name}.")]
    middle, level = x.mean(), y.mean()
    dx, dy = x - middle, y - level
    sxx, syy = float(dx @ dx), float(dy @ dy)
    left = dy - fit["slope"] * dx
    sse, df = float(left @ left), n - 2
    exact = sse <= 1e-24 * syy or not syy  # what is left is only rounding
    r2, s = fit["r_squared"], None if n < 3 else 0.0 if exact else math.sqrt(sse / df)
    r = None if r2 is None else math.copysign(math.sqrt(max(r2, 0)), fit["slope"])
    summary = OutputTable("Fit", (
        COUNT, OutputColumn("correlation", "share"), OutputColumn("r_squared", "share", "R squared"),
        OutputColumn("adjusted_r_squared", "share", "adjusted R squared"), OutputColumn("residual_sd")),
        ((n, r, r2, None if r2 is None or n < 3 else 1 - (1 - r2) * (n - 1) / df, s),))
    rows = []
    for name, value, error in (("Intercept", fit["intercept"], s and s * math.sqrt(1 / n + middle * middle / sxx)),
                               (x_name, fit["slope"], s and s / math.sqrt(sxx))):
        if not error:
            rows.append((name, value, *[None] * 5))
            continue
        half, t = d.t_quantile(0.975, df) * error, value / error
        rows.append((name, value, error, t, d.t_two_sided(t, df), value - half, value + half))
    out = [Words(equation(y_name, fit["intercept"], fit["slope"], x_name)), summary,
           OutputTable("Estimates", (OutputColumn("term", "text"), OutputColumn("estimate"), STANDARD_ERROR, T, P_VALUE, LOWER, UPPER),
                       tuple(rows))]
    if n < 3:
        out.insert(1, Words("There are only two rows, so the line can't be tested."))
    elif exact:
        out.insert(1, Words("Every point is on the line, so there is nothing to test it against."))
    return out


def equation(y, intercept, slope, x):
    from .draw import show_number
    return f"{y} = {show_number(intercept)} {'-' if slope < 0 else '+'} {show_number(abs(slope))} × {x}"


# ---------------------------------------------------------------- continuous by groups

def compare_means(groups, labels, equal_variances=False):
    """Compare the means of groups. groups holds an array of values for each label.

    With equal variances: analysis of variance and the Tukey-Kramer method. Without: Welch's test and the Games-Howell
    method. For two groups both come to the t test, the pooled one or Welch's.
    """
    n = [len(g) for g in groups]
    mean = [float(g.mean()) for g in groups]
    sd = [stats.compute("sd", g) for g in groups]
    total, k = sum(n), len(groups)
    rows = []
    for label, size, m, s in zip(labels, n, mean, sd):
        if s is None:
            rows.append((label, size, m, *[None] * 4))
            continue
        error = s / math.sqrt(size)
        half = d.t_quantile(0.975, size - 1) * error
        rows.append((label, size, m, s, error, m - half, m + half))
    group = OutputColumn("group", "text")
    out = [OutputTable("Means", (group, COUNT, OutputColumn("mean"), SD, STANDARD_ERROR, LOWER, UPPER), tuple(rows))]
    if k < 2:
        return [*out, Words("There is only one group, so there is nothing to compare.")]
    within = sum((size - 1) * s * s for size, s in zip(n, sd) if s)
    if equal_variances:
        df = total - k
        if not within:
            return [*out, Words("The means can't be compared, because the values don't vary inside the groups.")]
        grand = sum(size * m for size, m in zip(n, mean)) / total
        between = sum(size * (m - grand) ** 2 for size, m in zip(n, mean))
        square = within / df
        f = between / (k - 1) / square
        out.append(OutputTable("Analysis of variance", (
            OutputColumn("source", "text"), DF, OutputColumn("sum_of_squares"), OutputColumn("mean_square"), F, P_VALUE), (
                       ("Between groups", k - 1, between, between / (k - 1), f, d.f_upper(f, k - 1, df)),
                       ("Within groups", df, within, square, None, None), ("Total", total - 1, between + within, None, None, None))))
    else:
        flat = [label for label, s in zip(labels, sd) if not s]
        if flat:
            return [*out, Words(f"The means can't be compared, because the values don't vary in {_listed(flat)}. Every group needs at "
                                "least two different values, unless the groups are taken to have equal variances.")]
        w = [size / (s * s) for size, s in zip(n, sd)]
        whole = sum(w)
        middle = sum(a * m for a, m in zip(w, mean)) / whole
        uneven = sum((1 - a / whole) ** 2 / (size - 1) for a, size in zip(w, n))
        f = sum(a * (m - middle) ** 2 for a, m in zip(w, mean)) / (k - 1) / (1 + 2 * (k - 2) / (k * k - 1) * uneven)
        df = (k * k - 1) / (3 * uneven)
        out.append(OutputTable("Test of equal means", (
            F, OutputColumn("df_between", "df"), OutputColumn("df_within", "df"), P_VALUE),
            ((f, k - 1, df, d.f_upper(f, k - 1, df)),)))
    if k > MOST_COMPARED:
        return [*out, Words(f"Every pair of groups is compared only when there are up to {MOST_COMPARED} groups.")]
    pairs = []
    for i in range(k):
        for j in range(i + 1, k):
            if equal_variances:
                error, df = math.sqrt(square * (1 / n[i] + 1 / n[j])), total - k
            else:
                a, b = sd[i] ** 2 / n[i], sd[j] ** 2 / n[j]
                error, df = math.sqrt(a + b), (a + b) ** 2 / (a * a / (n[i] - 1) + b * b / (n[j] - 1))
            difference = mean[i] - mean[j]
            t = difference / error
            if k == 2:
                p, half = d.t_two_sided(t, df), d.t_quantile(0.975, df) * error
            else:
                p = d.studentized_range_upper(abs(t) * math.sqrt(2), k, df)
                half = d.studentized_range_quantile(0.95, k, df) * error / math.sqrt(2)
            pairs.append((labels[i], labels[j], difference, error, t, df, p, difference - half, difference + half))
    out.append(OutputTable("Differences between means", (
        group, OutputColumn("other_group", "text", "minus"), OutputColumn("difference"), STANDARD_ERROR, T, DF, P_VALUE, LOWER, UPPER),
        tuple(pairs)))
    ways = {(True, True): "The t test takes the groups to have equal variances.",
            (True, False): "Welch's t test, which lets the variances of the groups differ.",
            (False, True): "The groups are taken to have equal variances. The p values and intervals allow for comparing every pair "
                           "(Tukey-Kramer method).",
            (False, False): "Welch's test, which lets the variances of the groups differ. The p values and intervals allow for comparing "
                            "every pair (Games-Howell method)."}
    return [*out, Words(ways[k == 2, bool(equal_variances)])]


def _listed(names):
    names = [str(x) for x in names]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if len(names) < 6 else f"{len(names)} of the groups"


# ---------------------------------------------------------------- groups by groups

def cross_table(counts, rows, across, row_name="x", column_name="y"):
    """Counts and row percents of two columns of groups, with tests that the columns are independent."""
    from .table import Table
    used = counts.sum(axis=1) > 0
    rows, counts = [label for label, some in zip(rows, used) if some], counts[used]
    by_row, by_column, n = counts.sum(axis=1), counts.sum(axis=0), int(counts.sum())
    names = [row_name]
    for label in across:
        names.append(Table._clear(label or "(empty)", names))

    def columns(format, last):
        return (OutputColumn(names[0], "text", names[0]), *(OutputColumn(x, format, x) for x in names[1:]),
                OutputColumn(Table._clear(last, names), "count"))
    out = [Words(f"Each row is a group of {row_name}, and each column a group of {column_name}."),
           OutputTable("Counts", columns("count", "total"), (
               *((label, *map(int, r), int(t)) for label, r, t in zip(rows, counts, by_row)), ("total", *map(int, by_column), n))),
           OutputTable("Percents of each row", columns("percent", "count"), (
               *((label, *(100 * r / t).tolist(), int(t)) for label, r, t in zip(rows, counts, by_row)),
               ("all rows", *(100 * by_column / n).tolist(), n)))]
    counts = counts[:, by_column > 0]  # a group that nobody is in, which is only shown for comparison, can't be tested
    by_column = by_column[by_column > 0]
    if min(counts.shape) < 2:
        return [*out, Words("There is only one group in one of the columns, so there is nothing to test.")]
    expected = np.outer(by_row, by_column) / n
    chi, df = float(((counts - expected) ** 2 / expected).sum()), (counts.shape[0] - 1) * (counts.shape[1] - 1)
    tests = [("Chi-square (Pearson)", chi, df, d.chi_square_upper(chi, df))]
    if counts.shape == (2, 2):
        tests.append(("Fisher's exact test", None, None, fisher(counts)))
    out.append(OutputTable("Tests of independence", (
        OutputColumn("test", "text"), OutputColumn("chi_square", "statistic"), DF, P_VALUE), tuple(tests)))
    low = int((expected < 5).sum())
    if low:
        out.append(Words(f"{low} of the {expected.size} expected counts {'is' if low == 1 else 'are'} below 5, so the chi-square "
                         f"test may be misleading.{' Prefer the exact test.' if counts.shape == (2, 2) else ''}"))
    return out


def fisher(counts):
    """The two-sided p value of Fisher's exact test: all tables that are no more likely than this one."""
    (a, b), (c, e) = counts.tolist()
    row, column, n = a + b, a + c, a + b + c + e

    def choose(top, k):
        return math.lgamma(top + 1) - math.lgamma(k + 1) - math.lgamma(top - k + 1)
    places = range(max(0, column - (n - row)), min(row, column) + 1)
    logs = np.array([choose(row, k) + choose(n - row, column - k) for k in places]) - choose(n, column)
    seen = logs[a - places[0]]
    return min(1.0, float(np.exp(logs[logs <= seen + 1e-7]).sum()))


# ---------------------------------------------------------------- two groups by continuous

def logistic(x, second, x_name="x", y_name="y", labels=("0", "1")):
    """Logistic regression with one predictor, fitted by maximum likelihood. second says which rows are in the second group."""
    n, ones = len(x), int(second.sum())
    about = Words(f"This describes the chance that {y_name} is {labels[1]} rather than {labels[0]}.")
    if ones in (0, n):
        return [Words(f"No curve can be fitted, because {y_name} is always {labels[1 if ones else 0]}.")]
    if x.min() == x.max():
        return [Words(f"No curve can be fitted, because {x_name} has only one value.")]
    a, b = x[~second], x[second]
    if a.max() <= b.min() or b.max() <= a.min():
        return [about, Words(f"No curve can be fitted, because a single value of {x_name} separates {labels[0]} from {labels[1]}, "
                             "or nearly does.")]
    middle, scale = float(x.mean()), float(x.std())
    z, y = (x - middle) / scale, second.astype(float)

    def fit_at(beta):
        eta = beta[0] + beta[1] * z
        return eta, float((y * eta - np.logaddexp(0, eta)).sum())
    beta = np.array([math.log(ones / (n - ones)), 0.0])
    eta, likelihood = fit_at(beta)
    empty = likelihood
    for _ in range(100):
        p = 1 / (1 + np.exp(-eta))
        w = p * (1 - p)
        information = np.array([[w.sum(), w @ z], [w @ z, w @ (z * z)]])
        step = np.linalg.solve(information, [(y - p).sum(), (y - p) @ z])
        new_eta, new = fit_at(beta + step)
        while new < likelihood - 1e-9 * abs(likelihood) and np.abs(step).max() > 1e-12:
            step /= 2
            new_eta, new = fit_at(beta + step)
        beta, eta, likelihood = beta + step, new_eta, new
        if np.abs(step).max() < 1e-10:
            break
    p = 1 / (1 + np.exp(-eta))
    w = p * (1 - p)
    spread = np.linalg.inv(np.array([[w.sum(), w @ z], [w @ z, w @ (z * z)]]))
    slope, slope_error = beta[1] / scale, math.sqrt(spread[1, 1]) / scale
    back = np.array([1, -middle / scale])  # from the scaled column to the column itself
    intercept, intercept_error = float(back @ beta), math.sqrt(back @ spread @ back)
    rows = [(name, e, s, e / s, d.normal_two_sided(e / s), e - d.NORMAL_975 * s, e + d.NORMAL_975 * s)
            for name, e, s in (("Intercept", intercept, intercept_error), (x_name, float(slope), slope_error))]
    chi = max(0.0, 2 * (likelihood - empty))
    ratio = [_power(slope), _power(rows[1][5]), _power(rows[1][6])]
    return [about,
            OutputTable("Test of the model", (COUNT, OutputColumn("chi_square", "statistic"), DF, P_VALUE),
                        ((n, chi, 1, d.chi_square_upper(chi, 1)),)),
            OutputTable("Estimates", (OutputColumn("term", "text"), OutputColumn("estimate"), STANDARD_ERROR,
                                      OutputColumn("z", "statistic"), P_VALUE, LOWER, UPPER), tuple(rows)),
            OutputTable("Odds ratio", (OutputColumn("for_each", "text"), OutputColumn("odds_ratio"), LOWER, UPPER),
                        ((f"1 more {x_name}", *ratio),)),
            Words("The estimates are on the scale of the logarithm of the odds. The test of the model is a likelihood ratio test.")]


def _power(x):
    return math.exp(x) if x < 700 else None
