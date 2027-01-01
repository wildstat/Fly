"""Linear regression: one continuous column explained by several others.

model_terms.py holds the model and the least squares. This file takes the columns of a data table, and gives the report.
"""

import itertools
import math
from statistics import NormalDist

import numpy as np

from . import distributions as d
from . import values as v
from .analysis import (
    COUNT,
    DF,
    GROUPS_HINT,
    LOWER,
    MOST_LEVELS,
    P_VALUE,
    STANDARD_ERROR,
    UPPER,
    F,
    T,
    _labels,
    _listed,
)
from .column import Column
from .errors import StatError, choose, suggest
from .graph import Added
from .model_terms import COMPARISONS, Factor, LeastSquares, Terms, choose_terms
from .report import Heading, OutputColumn, OutputTable, Picture, Report, Words

MOST_COLUMNS = 300  # of the model matrix
MOST_NUMBERS = 50_000_000  # in the model matrix, which is 400 MB
MOST_PREDICTIONS = 1000
MUCH_INFLATION = 10
SIZE = {"width": 280, "height": 250, "title": ""}


class LinearModel:
    """A linear model of the columns of a table, fitted to its included rows with no missing values."""

    def __init__(self, table, y, x, interactions=None, squares=None):
        self.y, self.x = _response(table, y), [table.column(n) for n in _list(x, "x")]
        names = [c.name for c in self.x]
        if not names:
            raise StatError("Choose at least one column for x.")
        if len(set(names)) < len(names):
            raise StatError("The same name appears twice in x.")
        if self.y.name in names:
            raise StatError(f'x and y must be different columns, and "{self.y.name}" is on both.')
        for c in self.x:
            if c.type == "date" and c.measure == "continuous":
                raise StatError(f'"{c.name}" holds dates, which can\'t be analyzed as amounts. Make a column of numbers from it with '
                                "a formula, or treat it as ordinal.")
        self.amounts = [c.name for c in self.x if c.measure == "continuous"]
        self.pairs, self.squared = _pairs(interactions, names), self._squares(squares, names)

        included = ~table._state.excluded
        self.used = included & ~np.any([c.missing() for c in (self.y, *self.x)], axis=0)
        self.left_out = int(included.sum() - self.used.sum())
        if not self.used.any():
            raise StatError("There are no rows to analyze. Every row is excluded or has a missing value.")
        factors, self._data, self._known, self._levels = [], {}, ~np.any([c.missing() for c in self.x], axis=0), {}
        for c in self.x:
            if c.name in self.amounts:
                factors.append(Factor.of_amounts(c.name, c.data[self.used]))
                self._data[c.name] = c.data
                continue
            levels, codes = c.codes()
            found = np.unique(codes[self.used])
            if len(found) > MOST_LEVELS:
                hint = " " + GROUPS_HINT if c.type != "text" else ""
                raise StatError(f'"{c.name}" has {len(found):,} different values, and up to {MOST_LEVELS} groups can be analyzed.{hint}')
            labels = _labels(c, levels)
            factors.append(Factor(c.name, tuple(labels[i] for i in found)))
            self._levels[c.name] = [levels[i] for i in found]
            place = np.full(len(levels) + 1, -1)  # the last place is for a missing value
            place[found] = np.arange(len(found))
            self._data[c.name] = place[codes]
            self._known &= self._data[c.name] >= 0  # a group with no row in the model can't be predicted
        self.terms = Terms(factors, choose_terms(names, self.pairs, self.squared))
        rows = int(self.used.sum())
        if self.terms.width > MOST_COLUMNS:
            raise StatError(f"This model has {self.terms.width:,} parameters, and a linear model can have {MOST_COLUMNS}. Use fewer "
                            "interactions, or columns with fewer groups.")
        if self.terms.width * rows > MOST_NUMBERS:
            raise StatError(f"This model is too large: {rows:,} rows with {self.terms.width} parameters. Use fewer terms, or fewer rows.")
        self.fit = LeastSquares(self.terms.matrix({n: x[self.used] for n, x in self._data.items()}), self.y.data[self.used].astype(float))

    def _squares(self, squares, names):
        if squares == "all":
            return list(self.amounts)
        squares = _list(squares, "squares")
        for n in squares:
            _in_model(n, names, "squares")
            if n not in self.amounts:
                raise StatError(f'"{n}" is treated as groups, which have no square. Only a continuous column does.')
        return squares

    @property
    def parameters(self):
        return self.fit.rank

    def predicted_rows(self):
        """The prediction and residual of every row of the table that has values for x, also if it was excluded."""
        predicted, residuals = np.full(len(self.used), np.nan), np.full(len(self.used), np.nan)
        rows = np.flatnonzero(self._known)
        for some in np.array_split(rows, max(1, len(rows) * self.terms.width // 5_000_000)):
            if len(some):
                matrix = self.terms.matrix({n: x[some] for n, x in self._data.items()})
                predicted[some] = np.where(self.fit.can_estimate(matrix), matrix @ self.fit.estimates, np.nan)
        residuals[rows] = self.y.data[rows] - predicted[rows]
        return predicted, residuals

    # ------------------------------------------------------------ the parts of the report

    def parts(self, compare_with="mean", predict=None):
        fit, out = self.fit, [Heading(self.y.name)]
        if self.left_out:
            out.append(Words(f"{self.left_out:,} row{' is' if self.left_out == 1 else 's are'} left out because of a missing value."))
        if not fit.total:
            return [*out, Words(f"There is nothing to explain, because {self.y.name} has the same value in every row.")]
        out += self._problems()
        if not fit.df:
            out.append(Words("There are only as many rows as parameters, so the model goes through every point and can't be tested."))
        elif fit.exact:
            out.append(Words("Every point is exactly on the model, so there is nothing to test it against."))
        out += self._pictures()
        out += [*self._summary(), *self._tests(), *self._estimates(compare_with)]
        return out + (self._predictions(predict) if predict else [])

    def _problems(self):
        """Words about the effects that these rows can't tell apart."""
        out, terms = [], self.terms
        for n, f in terms.factors.items():
            if f.levels is not None and len(f.levels) == 1:
                out.append(Words(f"{n} is always {f.levels[0]} in these rows, so it explains nothing."))
        owner = [t for t, place in terms.places.items() for _ in range(place.stop - place.start)]
        said, constant = {}, []
        for change in self.fit.alike.T:
            involved = [t for t in terms.terms if (np.abs(change[terms.places[t]]) > 1e-6).any()]
            last = owner[int(np.flatnonzero(change)[-1])]  # the column that was found to be made from those before it
            others = [terms.name(t) for t in involved if t != last and t]
            if not others and len(last) == 1 and last[0] in self.amounts:
                constant.append(last[0])
            else:
                said.setdefault(terms.name(last), {}).update(dict.fromkeys(others))
        out += [Words(f"{n} has the same value in every row, so its effect can't be estimated.") for n in constant]
        if terms.width > self.fit.count:
            out.append(Words(f"The model has {terms.width} parameters and there are only {self.fit.count} rows, so they can't all be "
                             "estimated. Use fewer terms."))
        if len(said) > 5:
            out.append(Words(f"{len(said)} terms can't be fully told apart from others. These are the first five."))
        for name, others in list(said.items())[:5]:
            if others:
                out.append(Words(f"These rows can't fully tell {name} apart from {_all(others)}."))
            else:
                out.append(Words(f"These rows have too few different values to estimate all of {name}."))
        for term in terms.terms:
            grouped, amounts = terms.split(term)
            if len(grouped) == 2:
                a, b = (terms.factors[n].levels for n in grouped)
                seen = np.zeros((len(a), len(b)), bool)
                seen[tuple(self._data[n][self.used] for n in grouped)] = True
                empty = [f"{a[i]} with {b[j]}" for i, j in np.argwhere(~seen)]
                if empty:
                    more = f", and {len(empty) - 5} more" if len(empty) > 5 else ""
                    out.append(Words(f"No rows have these combinations of {grouped[0]} and {grouped[1]}: {', '.join(empty[:5])}{more}."))
        if self.fit.rank < terms.width:
            out.append(Words("Effects that can't be told apart have empty places below. The fit isn't affected."))
        return out

    def _pictures(self):
        from .table import Table
        fit, name = self.fit, self.y.name
        columns = {"Actual": self.y.data[self.used].astype(float), "Predicted": fit.predicted}
        testable, usual = fit.df and not fit.exact, NormalDist()
        if testable:
            shift = 3 / 8 if fit.count <= 10 else 1 / 2
            places = np.array([usual.inv_cdf((i + shift) / (fit.count - 1 + 2 * shift)) for i in range(fit.count)])
            order = np.argsort(np.argsort(fit.residuals, kind="stable"), kind="stable")
            columns |= {"Residual": fit.residuals, "Normal": places[order]}
        table = Table("model", [Column(k, "number", np.array(x)) for k, x in columns.items()])

        def draw(x, y, line, title, x_title, y_title):
            graph = table.graph(x, y=y, graph_type="points", x_title=x_title, y_title=y_title, **SIZE)
            graph.origin = None  # the table that it shows is not open
            graph.added = Added("", [], lambda plot: [{"panel": 0, "group": None, "kind": 0, **dict(zip("xy", line(plot)))}])
            return Picture(graph, title, in_window=False)

        def same(plot):
            reach = np.array([max(plot.x.low, plot.y.low), min(plot.x.high, plot.y.high)])
            return reach, reach

        def flat(plot):
            return np.array([plot.x.low, plot.x.high]), np.zeros(2)

        def through_quartiles(plot):
            (a, b), (low, high) = (usual.inv_cdf(p) for p in (.25, .75)), np.quantile(fit.residuals, [.25, .75])
            slope = (high - low) / (b - a)
            x = np.array([plot.x.low, plot.x.high])
            if slope:  # the line stays within the points
                ends = np.sort((np.array([plot.y.low, plot.y.high]) - low) / slope + a)
                x = np.array([max(x[0], ends[0]), min(x[1], ends[1])])
            return x, low + slope * (x - a)
        out = [draw("Predicted", "Actual", same, "Actual against predicted values", f"predicted {name}", name)]
        if testable:
            out += [draw("Predicted", "Residual", flat, "Residuals against predicted values", f"predicted {name}", "residual"),
                    draw("Normal", "Residual", through_quartiles, "Normal plot of the residuals", "normal quantile", "residual")]
        return out

    def _summary(self):
        fit, n, k = self.fit, self.fit.count, self.fit.rank
        sd = aicc = adjusted = None
        if fit.df:
            sd = math.sqrt(fit.left / fit.df) if fit.variance else 0.0
            adjusted = 1 - fit.left / fit.df / (fit.total / (n - 1))
        if fit.variance and n - k - 2 > 0:  # the sd is a parameter as well
            aicc = n * (math.log(2 * math.pi * fit.left / n) + 1) + 2 * (k + 1) * n / (n - k - 2)
        out = [OutputTable("Fit", (COUNT, OutputColumn("left_out", "count"), OutputColumn("parameters", "df"),
                                   OutputColumn("r_squared", "share", "R squared"),
                                   OutputColumn("adjusted_r_squared", "share", "adjusted R squared"), OutputColumn("residual_sd"),
                                   OutputColumn("aicc", "statistic", "AICc")),
                           ((n, self.left_out, k, 1 - fit.left / fit.total, adjusted, sd, aicc),))]
        if k > 1 and fit.df:
            model = fit.explained / (k - 1)
            f = model / fit.variance if fit.variance else None
            out.append(OutputTable("Analysis of variance", (
                OutputColumn("source", "text"), DF, OutputColumn("sum_of_squares"), OutputColumn("mean_square"), F, P_VALUE), (
                    ("Model", k - 1, fit.explained, model, f, None if f is None else d.f_upper(f, k - 1, fit.df)),
                    ("Residual", fit.df, fit.left, fit.left / fit.df, None, None),
                    ("Total", n - 1, fit.total, None, None, None))))
        return out

    def _tests(self):
        fit, rows, terms = self.fit, [], [t for t in self.terms.terms if t and self.terms.places[t].stop > self.terms.places[t].start]
        if not terms:
            return []
        inflation = fit.inflation([self.terms.places[t] for t in terms])
        part, none = [], []
        for term, much in zip(terms, inflation):
            place = self.terms.places[term]
            df, squares = fit.without(place)
            if df < place.stop - place.start:
                (part if df else none).append(self.terms.name(term))
            f = squares / df / fit.variance if df and fit.variance else None
            rows.append((self.terms.name(term), df, squares if df else None, f, None if f is None else d.f_upper(f, df, fit.df), much))
        out = [OutputTable("Test of each term", (OutputColumn("term", "text"), DF, OutputColumn("sum_of_squares"), F, P_VALUE,
                                                 OutputColumn("variance_inflation", "statistic")), tuple(rows)),
               Words("Each term is tested with all the other terms in the model (type III sums of squares).")]
        if none:
            out.append(Words(f"{_all(none)} can't be tested, because the other terms already explain everything that "
                             f"{'it does' if len(none) == 1 else 'they do'}."))
        if part:
            out.append(Words(f"The test of {_all(part)} covers only the part that the other terms can't explain, so it has fewer "
                             "degrees of freedom."))
        high = [r[0] for r in rows if r[-1] is not None and r[-1] > MUCH_INFLATION]
        if high:
            out.append(Words(f"{_all(high)} overlap{'s' if len(high) == 1 else ''} so much with other terms that the estimates are "
                             f"unreliable: the variance inflation is above {MUCH_INFLATION}. The predictions are not affected."))
        return out

    def _estimates(self, compare_with):
        fit, rows = self.fit, []
        effects = [e for e in self.terms.effects(compare_with) if not e[0] or self.terms.places[e[0]].stop > self.terms.places[e[0]].start]
        weights = np.array([e[2] for e in effects])
        known, spread = fit.can_estimate(weights), fit.spread(weights)
        for (_, label, w), able, share in zip(effects, known, spread):
            if not able:
                rows.append((label, *[None] * 6))
                continue
            value = float(w @ fit.estimates)
            rows.append((label, value, *self._reach(value, share)))
        out = [OutputTable("Estimates", (OutputColumn("term", "text"), OutputColumn("estimate"), STANDARD_ERROR, T, P_VALUE, LOWER, UPPER),
                           tuple(rows))]
        groups = [f for f in self.terms.factors.values() if f.levels is not None and len(f.levels) > 1]
        if groups and compare_with == "mean":
            out.append(Words("Groups are compared with the mean of all the groups of their column, each group counted equally."))
        elif groups:
            out.append(Words("Groups are compared with the first group of their column: "
                             + ", ".join(f"{f.levels[0]} for {f.name}" for f in groups) + "."))
        centered = [f.away() for n, f in self.terms.factors.items() if n in self.amounts and f.center
                    and any(len(t) == 2 and n in t for t in self.terms.terms)]
        if centered:
            out.append(Words("In interactions and squares, a continuous column is measured from about its mean, as shown. So the "
                             "estimates of the other terms are for rows near the mean."))
        return out

    def _reach(self, value, share):
        """The standard error, t, p value and interval of an estimate."""
        fit = self.fit
        if not fit.variance or not share:
            return [None] * 5
        error = math.sqrt(fit.variance * share)
        half, t = d.t_quantile(0.975, fit.df) * error, value / error
        return error, t, d.t_two_sided(t, fit.df), value - half, value + half

    # ------------------------------------------------------------ predictions

    def _predictions(self, predict):
        if not isinstance(predict, dict):
            raise StatError('predict needs a value for each column, such as {"age": 40, "sex": "female"}.')
        for n in predict:
            _in_model(n, [c.name for c in self.x], "predict")
        given, usual, outside = [], [], []
        for c in self.x:
            f = self.terms.factors[c.name]
            values = predict.get(c.name)
            values = list(values) if isinstance(values, (list, tuple, range, np.ndarray)) else [] if values is None else [values]
            if c.name in self.amounts:
                if not values:
                    usual.append(f"{c.name} is {f.center:.15g}, about its mean")
                found = [f.center] if not values else [_amount(x, c.name) for x in values]
                low, high = float(c.data[self.used].min()), float(c.data[self.used].max())
                if any(not low <= x <= high for x in found if values):
                    outside.append(c.name)
            else:
                found = [self._group(x, c) for x in values] if values else list(range(len(f.levels)))
            given.append(list(dict.fromkeys(found)))
        if math.prod(map(len, given)) > MOST_PREDICTIONS:
            raise StatError(f"These values make {math.prod(map(len, given)):,} combinations, and up to {MOST_PREDICTIONS:,} can be "
                            "predicted.")
        rows = list(itertools.product(*given))
        names = [c.name for c in self.x]
        matrix = self.terms.matrix({n: np.array(x) for n, x in zip(names, zip(*rows))})
        able, spread, out = self.fit.can_estimate(matrix), self.fit.spread(matrix), []
        half = d.t_quantile(0.975, self.fit.df) if self.fit.variance else None
        for row, weights, yes, share in zip(rows, matrix, able, spread):
            shown = [x if n in self.amounts else self.terms.factors[n].levels[x] for n, x in zip(names, row)]
            value = float(weights @ self.fit.estimates) if yes else None
            reach = [None] * 4
            if yes and half is not None:
                mean, single = (half * math.sqrt(self.fit.variance * (more + share)) for more in (0, 1))
                reach = [value - mean, value + mean, value - single, value + single]
            out.append((*shown, value, *reach))
        from .table import Table
        results = []
        for name, heading in (("predicted", f"predicted {self.y.name}"), ("mean_lower", "mean: lower 95%"),
                              ("mean_upper", "mean: upper 95%"), ("single_lower", "one row: lower 95%"),
                              ("single_upper", "one row: upper 95%")):
            results.append(OutputColumn(Table._clear(name, names), "number", heading))
        columns = [OutputColumn(n, "number" if n in self.amounts else "text", n) for n in names]
        parts = [OutputTable("Predictions", (*columns, *results), tuple(out))]
        if half is not None:
            parts.append(Words("The interval of the mean is for the average of many rows with these values, and that of one row for a "
                               "single new row."))
        if usual:
            parts.append(Words(f"No value was given for some columns: {'; '.join(usual)}."))
        if outside:
            parts.append(Words(f"Some values of {_all(outside)} are outside the data, where the model may not hold."))
        if not able.all():
            parts.append(Words("Predictions that these rows can't settle are empty."))
        return parts

    def _group(self, value, column):
        levels, labels = self._levels[column.name], self.terms.factors[column.name].levels
        try:
            stored = v.to_python(v.to_stored(value, column.type))
        except StatError:
            stored = None
        if stored is not None and stored in levels:
            return levels.index(stored)
        if str(value) in labels:
            return labels.index(str(value))
        raise StatError(f'"{v.show(value) if not isinstance(value, str) else value}" is not a group of "{column.name}" in the rows of this '
                        f"model.{suggest(str(value), labels)}")


def _amount(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)) or not math.isfinite(value):
        raise StatError(f'The values of "{name}" in predict must be numbers.')
    return float(value)


def _response(table, y):
    if not isinstance(y, str):
        if not isinstance(y, (list, tuple)) or len(y) != 1:
            raise StatError("y needs the name of one column.")
        y = y[0]
    c = table.column(y)
    if c.measure != "continuous" or c.type != "number":
        what = "dates" if c.type == "date" and c.measure == "continuous" else "groups"
        raise StatError(f'A linear model explains amounts, and "{c.name}" holds {what}. Choose a continuous column of numbers for y.')
    return c


def _list(names, what):
    names = [] if names is None else [names] if isinstance(names, str) else names
    if not isinstance(names, (list, tuple)) or not all(isinstance(n, str) for n in names):
        raise StatError(f"{what} needs the name of a column, or a list of names.")
    return list(names)


def _in_model(name, names, where):
    if name not in names:
        raise StatError(f'"{name}" is in {where} but not in x. Add it to x, because a model keeps every column by itself as well.'
                        f"{suggest(str(name), names)}")


def _pairs(interactions, names):
    """The pairs of columns in the setting interactions: "all", one pair or a list of pairs."""
    if interactions == "all":
        return list(itertools.combinations(names, 2))
    problem = StatError('interactions needs pairs of columns, such as {{"dose", "age"}, {"dose", "sex"}}, or "all".')
    if interactions is None:
        return []
    if not isinstance(interactions, (list, tuple)):
        raise problem
    if interactions and all(isinstance(n, str) for n in interactions):
        interactions = [interactions]
    out = []
    for pair in interactions:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(isinstance(n, str) for n in pair):
            raise problem
        for n in pair:
            _in_model(n, names, "interactions")
        if pair[0] == pair[1]:
            raise StatError(f'"{pair[0]}" can\'t interact with itself. Put it in squares instead.')
        if tuple(pair) not in out and tuple(pair[::-1]) not in out:
            out.append(tuple(pair))
    return out


def _all(names):
    names = list(names)
    return _listed(names) if len(names) < 6 else f"{', '.join(names[:5])} and {len(names) - 5} more"


def linear_model(table, y, x, interactions, squares, compare_groups_with, predict):
    """The report of a linear model."""
    choose(compare_groups_with, COMPARISONS, "way to compare groups")
    model = LinearModel(table, y, x, interactions, squares)
    settings = {"y": model.y.name, "x": [c.name for c in model.x],
                "interactions": "all" if interactions == "all" else [list(p) for p in model.pairs],
                "squares": "all" if squares == "all" else model.squared, "compare_groups_with": compare_groups_with,
                "predict": predict or None}
    return Report(f"Linear model of {table.name}", model.parts(compare_groups_with, predict), table=table,
                  analysis=("linear_model", settings))
