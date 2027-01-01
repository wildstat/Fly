"""Evaluation of an experimental design: which effects its runs can tell apart, and how precisely.

It uses only the settings of the factors, never a response. All numbers are for coded factors: a continuous factor runs from -1 at
its low to 1 at its high.

    Effects           the matrix of the effects of interest, and how they are correlated
    DesignEvaluation  the evaluation of the columns of a data table, and the parts of its report
    CorrelationGraph  the correlation of every pair of effects as colored squares
"""

import itertools
import math

import numpy as np

from . import draw
from .analysis import GROUPS_HINT, MOST_LEVELS, _labels, _listed
from .errors import StatError
from .linear_model import _all, _in_model, _list, _pairs
from .model_terms import Factor, LeastSquares, Terms, choose_terms
from .report import OutputColumn, OutputTable, Picture, Report, Words

MOST_COLUMNS = 1000  # of the matrix of all effects
MOST_LISTED = 100  # rows of a long list
MOST_DRAWN = 150  # effects in the graph
MOST_NAMED = 40  # effects in the graph with a name each
ALIKE = 1 - 1e-7  # a correlation this close to 1 is 1
KINDS = {"main": "main effects", "pair": "interactions", "square": "squares", "block": "blocks"}


class Effects:
    """The effects of interest and their correlations.

    The correlation of two effects with one column each is the ordinary one. An effect of three groups or more has several columns.
    Then it is the largest correlation that any combination of its columns has with the other effect, the first canonical
    correlation (Hotelling, 1936). It doesn't depend on how the groups are coded, and has no sign.
    """

    def __init__(self, matrix, places):
        """places holds where the columns of each effect are."""
        self.single = [p.stop - p.start == 1 for p in places]
        parts = []
        for p in places:
            part = matrix[:, p] - matrix[:, p].mean(axis=0)
            size = np.linalg.norm(part, axis=0)
            part = part[:, size > 1e-9 * np.linalg.norm(matrix[:, p], axis=0)]
            if part.shape[1] > 1:
                u, s, _ = np.linalg.svd(part, full_matrices=False)
                part = u[:, s > 1e-9 * s[0]]
            elif part.shape[1]:
                part = part / np.linalg.norm(part)
            parts.append(part)
        self.constant = [part.shape[1] == 0 for part in parts]  # it never changes, like the intercept
        ends = np.cumsum([0, *(part.shape[1] for part in parts)])
        whole = np.hstack(parts) if parts else np.empty((len(matrix), 0))
        like = whole.T @ whole
        n = len(places)
        first = np.minimum(ends[:-1], max(whole.shape[1] - 1, 0))
        self.correlations = like[np.ix_(first, first)] if whole.shape[1] else np.zeros((n, n))
        for i in (i for i in range(n) if not self.single[i] and not self.constant[i]):
            for j in range(n):
                block = like[ends[i]:ends[i + 1], ends[j]:ends[j + 1]]
                size = 0.0 if not block.size else 1.0 if i == j else float(np.linalg.norm(block, 2))
                self.correlations[i, j] = self.correlations[j, i] = size
        gone = np.array(self.constant, bool)
        self.correlations[gone] = self.correlations[:, gone] = 0
        self.correlations[np.abs(self.correlations) < 1e-7] = 0
        self.correlations = np.clip(self.correlations, -1, 1)

    def alike(self):
        """Groups of effects that can't be told apart, as lists of positions.

        Effects of one column that are the same are in one group. Each effect of several columns has a group of its own, with all
        that lie within it or overlap it completely in some direction.
        """
        same = np.abs(self.correlations) >= ALIKE
        out, done = [], set()
        for i in range(len(same)):
            if self.constant[i] or i in done:
                continue
            others = [int(j) for j in np.flatnonzero(same[i]) if j != i and (self.single[j] or not self.single[i])]
            others = [j for j in others if self.single[i] or self.single[j] or j > i]
            if others:
                out.append([i, *others])
            if self.single[i]:
                done.update(others)
        return out


class DesignEvaluation:
    def __init__(self, table, factors=None, interactions=None, squares=None, block=None, response=None, high_correlation=0.5):
        if isinstance(high_correlation, bool) or not isinstance(high_correlation, (int, float)) or not 0 < high_correlation <= 1:
            raise StatError("high_correlation must be above 0 and at most 1, such as 0.5.")
        self.limit, self.remembered = float(high_correlation), table.design
        coding = {n: f for n, f in (table.design or {"factors": {}})["factors"].items() if "low" in f}
        if factors is None:
            if table.design is None:
                raise StatError(f'"{table.name}" was not made as a design in Fly, so choose the columns that are factors.')
            factors, block = list(table.design["factors"]), block or table.design["block"]
            interactions = table.design["interactions"] if interactions is None else interactions
            squares = table.design["squares"] if squares is None else squares
        if isinstance(factors, dict):
            given = {n: _reach(x, n) for n, x in factors.items() if x is not None}
            coding, factors = {**coding, **given}, list(factors)
        names = _list(factors, "factors")
        if not names:
            raise StatError("Choose at least one factor.")
        self.columns = [table.column(n) for n in names]
        if len(set(names)) < len(names):
            raise StatError("The same name appears twice in factors.")
        self.block = table.column(block) if block else None
        self.response = table.column(response) if response else None
        for c, what in ((self.block, "block"), (self.response, "response")):
            if c is not None and c.name in names:
                raise StatError(f'"{c.name}" is in factors and is also the {what}. It can be only one of them.')
        if self.block is not None and self.block is self.response:
            raise StatError("The block and the response must be different columns.")

        needed = [c for c in (*self.columns, self.block, self.response) if c is not None]
        included = ~table._state.excluded
        self.used = included & ~np.any([c.missing() for c in needed], axis=0)
        self.left_out, self.count = int(included.sum() - self.used.sum()), int(self.used.sum())
        if not self.count:
            raise StatError("There are no runs to evaluate. Every row is excluded or has a missing value.")
        self.data, self.grouped, made = {}, [], []
        for c in self.columns:
            made.append(self._factor(c, c.measure != "continuous", coding.get(c.name)))
        self.model_factors = {f.name: f for f in made}
        self.bent = [n for n in names if n not in self.grouped and len(np.unique(self.data[n])) > 2]
        self.names = names
        self.squared, self.pairs = self._squares(squares), _pairs(interactions, names)
        if self.block is not None:
            made.insert(0, self._factor(self.block, True, None))
        self._arrange(made)

    def _factor(self, c, groups, coding):
        """A factor coded for the model. Two groups are -1 and 1, so that they look like the low and high of an amount."""
        if not groups:
            if c.type == "date":
                raise StatError(f'"{c.name}" holds dates, which can\'t be a factor. Make a column of numbers from it with a formula.')
            self.data[c.name] = c.data[self.used]
            low, high = (coding["low"], coding["high"]) if coding else (float(self.data[c.name].min()), float(self.data[c.name].max()))
            return Factor(c.name, None, (low + high) / 2, (high - low) / 2 or 1.0)
        levels, codes = c.codes()
        found, places = np.unique(codes[self.used], return_inverse=True)
        if len(found) > MOST_LEVELS:
            raise StatError(f'"{c.name}" has {len(found):,} different values, and up to {MOST_LEVELS} groups can be evaluated.'
                            + (f" {GROUPS_HINT}" if c.type != "text" else ""))
        labels = _labels(c, levels)
        self.data[c.name] = places.reshape(-1)
        self.grouped.append(c.name)
        if len(found) <= 2:
            return Factor(c.name, None, 0.5 if len(found) == 2 else 0.0, 0.5)
        return Factor(c.name, tuple(labels[i] for i in found))

    def _squares(self, squares):
        if squares == "all":
            return list(self.bent)
        squares = _list(squares, "squares")
        for n in squares:
            _in_model(n, self.names, "squares")
            if n in self.grouped:
                raise StatError(f'"{n}" is treated as groups, which have no square. Only a continuous factor does.')
            if n not in self.bent:
                raise StatError(f'"{n}" has fewer than three different settings, so its square can\'t be in the model.')
        return squares

    def _arrange(self, factors):
        """Put the terms of the model first, then the effects outside it."""
        own = [f.name for f in factors]
        inside = choose_terms(own, self.pairs, self.squared)
        rest = [t for t in choose_terms(self.names, itertools.combinations(self.names, 2), self.bent) if t and t not in inside]
        self.terms = Terms(factors, inside)
        if self.terms.width > MOST_COLUMNS:
            raise StatError(f"This model has {self.terms.width:,} parameters, and up to {MOST_COLUMNS:,} can be evaluated. Use fewer "
                            "interactions.")
        whole = Terms(factors, (*inside, *rest))
        self.too_many = whole.width > MOST_COLUMNS
        if self.too_many:
            whole, rest = self.terms, []
        self.outside, self.whole = rest, whole
        self.matrix = whole.matrix(self.data)
        self.fit = LeastSquares(self.matrix[:, :self.terms.width], np.zeros(self.count))
        block = own[0] if self.block is not None else None
        order = {"block": 0, "main": 1, "square": 2, "pair": 3}
        found = [(t, "block" if t == (block,) else "main" if len(t) == 1 else "square" if t[0] == t[1] else "pair")
                 for t in whole.terms if t and whole.places[t].stop > whole.places[t].start]
        found.sort(key=lambda x: (order[x[1]], [own.index(n) for n in x[0]]))
        self.effect_terms, self.kinds = [t for t, _ in found], [k for _, k in found]
        self.labels = [whole.name(t) for t in self.effect_terms]
        self.effects = Effects(self.matrix, [whole.places[t] for t in self.effect_terms])

    # ------------------------------------------------------------ the parts of the report

    def parts(self):
        out = self._design() if self.remembered else []
        if self.left_out:
            out.append(Words(f"{self.left_out:,} row{' is' if self.left_out == 1 else 's are'} left out because of a missing value."))
        out += [*self._factors(), *self._runs(), *self._alike(), *self._correlated(), *self._estimates(), *self._bias()]
        return out + self._predictions()

    def _design(self):
        """How the design was made."""
        d = self.remembered
        rows = [("Type", d["type"] + (f", {d['fraction']} of all combinations" if "fraction" in d else ""))]
        made = f"{d['runs']:,}"
        if d["replicates"] > 1:
            made += f", with {d['replicates']} replicates"
        rows.append(("Runs", made))
        if d["center_points"]:
            rows.append(("Center points", f"{d['center_points']}{' in each block' if d['blocks'] > 1 else ''}"
                         + (" for each combination of groups" if any("levels" in f for f in d["factors"].values()) else "")))
        if d["blocks"] > 1:
            rows.append(("Blocks", str(d["blocks"])))
        words = []
        if "resolution" in d:
            from .designs import CLEAR, NUMERALS
            rows.append(("Resolution", NUMERALS[d["resolution"]]))
            rows.append(("Generators", ", ".join(f"{k} = {' × '.join(x)}" for k, x in d["generators"])))
            words.append(f"Resolution {NUMERALS[d['resolution']]}: {CLEAR[min(d['resolution'], 5)]}")
        if "axial_distance" in d:
            rows.append(("Runs in the cube", str(d["cube_runs"])))
            rows.append(("Axial points", f"{d['axial_distance']:.4g} from the center, where the low and high are at 1"))
        if d["mixed_with_blocks"]:
            shown = sorted((" × ".join(x) for x in d["mixed_with_blocks"]), key=lambda x: (x.count("×"), x))
            rows.append(("Mixed up with blocks", _all(shown)))
        out = [OutputTable("Design", (OutputColumn("property", "text", ""), OutputColumn("value", "text", "")), tuple(rows))]
        out += map(Words, words)
        if self.count != d["runs"]:
            out.append(Words(f"The design was made with {d['runs']:,} runs, and {self.count:,} are used here. Everything below is worked "
                             "out from the runs that are used."))
        return out

    def _factors(self):
        rows = []
        for c in self.columns:
            f, settings = self.model_factors[c.name], len(np.unique(self.data[c.name]))
            if c.name in self.grouped:
                levels, codes = c.codes()
                labels = _labels(c, levels)
                rows.append((c.name, None, None, settings, _all(labels[i] for i in np.unique(codes[self.used]))))
            else:
                x = self.data[c.name]
                low, high, unit = f.center - f.scale, f.center + f.scale, f" {c.units}" if c.units else ""
                if settings == 1:
                    low = high = f.center
                found = np.unique(x)
                shown = ", ".join(draw.show_number(v) for v in found) if len(found) <= 7 else \
                    f"{draw.show_number(found[0])} to {draw.show_number(found[-1])}"
                rows.append((c.name, low, high, settings, shown + unit))
        out = [OutputTable("Factors", (OutputColumn("factor", "text"), OutputColumn("low", "number", "low (-1)"),
                                       OutputColumn("high", "number", "high (1)"), OutputColumn("different_settings", "count"),
                                       OutputColumn("settings", "text")), tuple(rows))]
        flat = [n for n in self.names if n not in self.grouped and n not in self.bent]
        if flat:
            out.append(Words(f"{_all(flat)} {'has' if len(flat) == 1 else 'have'} fewer than three settings, so these runs can't show if "
                             f"{'its' if len(flat) == 1 else 'their'} effect bends."))
        return out

    def _runs(self):
        fit = self.fit
        places = [self.data[c.name] for c in (*self.columns, self.block) if c is not None]
        different = len(np.unique(np.column_stack(places), axis=0))
        repeats = min(self.count - different, fit.df)
        out = [OutputTable("Runs", (OutputColumn("runs", "count"), OutputColumn("different_runs", "count"),
                                    OutputColumn("parameters", "df", "parameters of the model"),
                                    OutputColumn("can_be_estimated", "df", "that can be estimated together"),
                                    OutputColumn("error_df", "df", "left to estimate error"),
                                    OutputColumn("repeat_df", "df", "of those, from repeats")),
                           ((self.count, different, self.terms.width, fit.rank, fit.df, repeats),))]
        out.append(Words(f"The model: {self._model()}."))
        if self.terms.width > self.count:
            out.append(Words(f"This design is supersaturated for the model: it has more parameters ({self.terms.width}) than runs "
                             f"({self.count}). The effects can't all be estimated together, so a model with fewer of them has to be "
                             "chosen when there are results."))
        elif fit.rank < self.terms.width:
            out.append(Words("These runs can't estimate every effect in the model. Those that can't be estimated have empty places below."))
        elif not fit.df:
            out.append(Words("There are only as many runs as parameters, so nothing is left to estimate error. Add replicates or center "
                             "points, or plan to leave out effects."))
        return out

    def _model(self):
        """The terms of the model in words."""
        names = [] if self.block is None else ["the blocks"]
        names.append("all main effects" if len(self.names) > 1 else f"the main effect of {self.names[0]}")
        every = len(self.names) * (len(self.names) - 1) // 2
        if self.pairs:
            names.append("all interactions of two factors" if len(self.pairs) == every > 1 else _all(" × ".join(p) for p in self.pairs))
        if self.squared:
            names.append("all squares" if self.squared == self.bent and len(self.bent) > 1 else _all(f"{n}²" for n in self.squared))
        return _listed(names)

    def _alike(self):
        out, constant = [], [n for n, gone in zip(self.labels, self.effects.constant) if gone]
        if self.too_many:
            out.append(Words("There are too many possible effects to look at, so only those in the model are shown here."))
        if constant:
            out.append(Words(f"{_all(constant)} never change{'s' if len(constant) == 1 else ''} in these runs, so "
                             f"{'its' if len(constant) == 1 else 'their'} effect can't be seen."))
        groups = self.effects.alike()
        if not groups:
            return [*out, Words("No two effects of the kinds looked at here are completely mixed up with each other.")]
        rows = [(self.labels[i], ", ".join(self.labels[j] for j in others)) for i, *others in groups]
        out.append(OutputTable("Effects that can't be told apart", (OutputColumn("effect", "text"), OutputColumn(
            "mixed_up_with", "text", "can't be told apart from")), tuple(rows[:MOST_LISTED])))
        out.append(Words(f"{self.labels[groups[0][0]]} can't be told apart from {self.labels[groups[0][1]]}: these runs would give the "
                         "same results whichever of them is real. This is called aliasing. Main effects, interactions of two factors and "
                         "squares are looked at, whether they are in the model or not."))
        return out + _more(len(rows), "groups")

    def _correlated(self):
        size, kinds, n = np.abs(self.effects.correlations), np.array(self.kinds), len(self.labels)
        if n < 2:
            return []
        rows, above, usable = [], np.triu(np.ones((n, n), bool), 1), ~np.array(self.effects.constant, bool)
        above &= usable[:, None] & usable[None, :]
        present = [k for k in ("main", "pair", "square", "block") if (kinds[usable] == k).any()]
        for a, b in itertools.combinations_with_replacement(present, 2):
            both = above & ((kinds[:, None] == a) & (kinds[None, :] == b) | (kinds[:, None] == b) & (kinds[None, :] == a))
            found = size[both]
            if len(found):
                rows.append((KINDS[a], KINDS[b], len(found), float(found.mean()), float(found.max()),
                             int((found >= self.limit - 1e-9).sum())))
        out = [OutputTable("Correlations between effects", (
            OutputColumn("effects", "text"), OutputColumn("with", "text"), OutputColumn("pairs", "count"),
            OutputColumn("average_size", "statistic"), OutputColumn("largest_size", "statistic"),
            OutputColumn("high", "count", f"pairs of {self.limit:g} or more")), tuple(rows))]
        shown = [i for i in range(n) if usable[i]]
        if len(shown) > MOST_DRAWN:
            inside = set(self.terms.terms)
            shown = [i for i in shown if self.effect_terms[i] in inside]
        if 2 <= len(shown) <= MOST_DRAWN:
            what = "Correlations of the effects" + (" in the model" if len(shown) < usable.sum() else "")
            graph = CorrelationGraph([self.labels[i] for i in shown], [self.kinds[i] for i in shown], size[np.ix_(shown, shown)])
            out.append(Picture(graph, what, in_window=False))
        pairs = np.argwhere(above & (size >= self.limit - 1e-9) & (size < ALIKE))
        if not len(pairs):
            out.append(Words(f"Apart from effects that can't be told apart at all, no pair has a correlation of {self.limit:g} or more."
                             if (size[above] >= ALIKE).any() else f"No pair of effects has a correlation of {self.limit:g} or more."))
            return out
        order = np.argsort([-round(size[i, j], 9) for i, j in pairs], kind="stable")[:MOST_LISTED]
        out.append(OutputTable("Highly correlated effects", (
            OutputColumn("effect", "text"), OutputColumn("with", "text"), OutputColumn("correlation", "statistic")),
            tuple((self.labels[i], self.labels[j], float(self.effects.correlations[i, j])) for i, j in pairs[order])))
        out += _more(len(pairs), "pairs")
        out.append(Words("The nearer a correlation is to 1 or -1, the harder it is to say which of the two effects is real. Effects that "
                         "can't be told apart at all are in the list above this one."
                         if (size[above] >= ALIKE).any() else
                         "The nearer a correlation is to 1 or -1, the harder it is to say which of the two effects is real."))
        if any(not x for x in self.effects.single):
            out.append(Words("For a factor with three or more groups, the correlation is the largest that any comparison of its groups "
                             "has, and has no sign."))
        return out

    def _estimates(self):
        by_term = {}
        for term, _, w in self.terms.effects():
            unit = math.prod(self.terms.factors[n].scale for n in self.terms.split(term)[1])
            by_term.setdefault(term, []).append(w * unit if term else np.eye(self.terms.width)[0])
        # what gives the effects of a term from the estimates: one row, or one for each group of a factor with several
        self.weights = {t: np.array(w) for t, w in by_term.items()}
        shown = [t for t in self.terms.terms if t and self.terms.places[t].stop > self.terms.places[t].start]
        inflation, rows = self.fit.inflation([self.terms.places[t] for t in shown]), []
        for term, much in zip(((), *shown), (None, *inflation)):
            weights = self.weights[term]
            able = self.fit.can_estimate(weights).all()
            error = math.sqrt(float(self.fit.spread(weights).max())) if able else None
            rows.append((self.terms.name(term), error, much))
        return [OutputTable("Precision of the estimates", (
            OutputColumn("term", "text"), OutputColumn("relative_standard_error", "statistic"),
            OutputColumn("variance_inflation", "statistic")), tuple(rows)),
            Words("Multiply the relative standard error by the standard deviation of a single run to get the standard error of an effect. "
                  "The effect is the change in the response when a continuous factor goes from its middle to its high. The variance "
                  "inflation is 1 when an effect is not correlated with any other in the model.")]

    def _bias(self):
        """The alias matrix: what the effects outside the model add to the estimates of those in it."""
        if not self.outside:
            return []
        x1, x2 = self.matrix[:, :self.terms.width], self.matrix[:, self.terms.width:]
        found = np.linalg.lstsq(x1, x2, rcond=1e-9)[0]
        rows = []
        for term, weights in self.weights.items():
            if self.block is not None and term == (self.block.name,) or not self.fit.can_estimate(weights).all():
                continue
            given = weights @ found
            for other in self.outside:
                place = self.whole.places[other]
                part = given[:, place.start - self.terms.width:place.stop - self.terms.width]
                if part.size and np.abs(part).max() > 5e-4:
                    amount = float(part[0, 0]) if part.size == 1 else float(np.abs(part).max())
                    rows.append((self.terms.name(term), self.whole.name(other), amount))
        if not rows:
            return [Words("Interactions and squares that are not in the model don't bias any estimate.")]
        shown = sorted(sorted(range(len(rows)), key=lambda i: -round(abs(rows[i][2]), 9))[:MOST_LISTED])
        out = [OutputTable("Bias from effects outside the model", (
            OutputColumn("term", "text"), OutputColumn("outside", "text", "effect outside the model"), OutputColumn("bias", "statistic")),
            tuple(rows[i] for i in shown)), *_more(len(rows), "effects")]
        return [*out, Words("If the effect outside the model is real, the estimate of the term is off by this many times its size. This is "
                            "the alias matrix.")]

    def _predictions(self):
        """The variance of the predicted mean, as a share of the variance of a single run."""
        if self.fit.rank < self.terms.width:
            return []
        inverse = np.linalg.pinv(np.linalg.qr(self.matrix[:, :self.terms.width], mode="r"))
        spread = inverse @ inverse.T
        free = {n: f for n, f in self.terms.factors.items() if self.block is None or n != self.block.name}
        # The average over the whole region: each entry of the moment matrix is a product over the factors
        columns = []  # for each column of the matrix, its columns of each factor
        for term in self.terms.terms:
            choices = [range(self.terms.factors[n].width) if self.terms.factors[n].levels else (None,) for n in term]
            for c in itertools.product(*choices):
                one = {}
                for n, k in zip(term, c):
                    one.setdefault(n, []).append(k)
                columns.append(one)
        width = self.terms.width
        moments = np.ones((width, width))
        for i in range(width):
            for j in range(i, width):
                moments[i, j] = moments[j, i] = math.prod(
                    self._moment(n, columns[i].get(n, []), columns[j].get(n, [])) for n in {*columns[i], *columns[j]})
        average = float((spread * moments).sum())
        grids = [(0.0,) if n not in free else (-1, 1) if n in self.grouped and f.levels is None else
                 (-1, 0, 1) if f.levels is None else range(len(f.levels)) for n, f in self.terms.factors.items()]
        rows, center = [], [n for n in self.names if n not in self.grouped]
        if center:
            at = np.array([math.prod(self._moment(n, c.get(n, []), []) if n in self.grouped or n not in free else float(not c.get(n))
                                     for n in c) for c in columns], float)
            where = "At the center" + (", averaged over the groups" if len(center) < len(self.names) else "")
            rows.append((where, float(at @ spread @ at)))
        rows.append(("Average from the low to the high of every factor", average))
        if math.prod(map(len, grids)) * width <= 2_000_000:
            points = np.array(list(itertools.product(*grids)), float)
            data = {}
            for k, (n, f) in enumerate(self.terms.factors.items()):
                if n in free:
                    data[n] = points[:, k].astype(int) if f.levels else points[:, k] * f.scale + f.center
                else:
                    data[n] = np.zeros(len(points), int) if f.levels else np.full(len(points), f.center)
            matrix = self.terms.matrix(data)
            if self.block is not None:
                matrix[:, self.terms.places[(self.block.name,)]] = 0  # the average of the blocks
            largest = float(np.einsum("ij,jk,ik->i", matrix, spread, matrix).max())
            rows.append(("Largest at any combination of low, middle and high", largest))
        return [OutputTable("Relative variance of the predictions", (
            OutputColumn("where", "text"), OutputColumn("relative_variance", "statistic")), tuple(rows)),
            Words("This is the variance of the predicted mean, as a share of the variance of a single run. Below 1, the prediction is more "
                  "precise than one run there would be.")]

    def _moment(self, name, a, b):
        """The average of a product of columns of one factor over its settings, each counted equally."""
        f, powers = self.terms.factors[name], [*a, *b]
        if self.block is not None and name == self.block.name:
            return 0.0 if powers else 1.0  # predictions are for the average of the blocks
        if f.levels is not None:
            coded = f.coded(np.arange(len(f.levels)))
            return float(np.prod([coded[:, k] for k in powers], axis=0).mean()) if powers else 1.0
        if len(powers) % 2:
            return 0.0
        return 1.0 if name in self.grouped else 1 / (len(powers) + 1)


def _reach(value, name):
    """The low and high of a factor, from a list of its settings. Groups have none."""
    if not isinstance(value, (list, tuple, range, np.ndarray)) or len(value) < 2:
        raise StatError(f'factors needs the low and high of "{name}", such as {{"{name}": {{150, 200}}}}.')
    if all(isinstance(x, str) for x in value):
        return {}
    if any(isinstance(x, (bool, str)) or x is None or not math.isfinite(x) for x in value) or min(value) == max(value):
        raise StatError(f'The low and high of "{name}" must be two different numbers.')
    return {"low": float(min(value)), "high": float(max(value))}


def _more(count, what):
    return [Words(f"There are {count:,} {what}, and these are the {MOST_LISTED} largest." if what != "groups" else
                  f"There are {count:,} groups, and these are the first {MOST_LISTED}.")] if count > MOST_LISTED else []


# ---------------------------------------------------------------- the graph

class CorrelationGraph:
    """The size of the correlation of every pair of effects, as a triangle of colored squares."""

    origin = None  # no line of a script makes it by itself

    def __init__(self, labels, kinds, sizes):
        self.labels, self.kinds, self.sizes = labels, kinds, sizes

    def svg(self, dark=False):
        look, n = draw.COLORS[bool(dark)], len(self.labels)
        named = n <= MOST_NAMED
        side = max(4, min(26, 620 // n))
        room = min(210, max(draw.text_width(x) for x in self.labels) + 12) if named else 96
        sections = [(k, len(list(x))) for k, x in itertools.groupby(self.kinds)]
        left, top = room, 8
        size = side * n
        bottom = room if named else 24
        stops = [look["grid"], *look["counts"]]
        out = []
        for i in range(n):
            j = 0
            while j < i:  # neighbours of the same color are one shape, which keeps the picture small
                shade, k = round(self.sizes[i, j] * 20), j + 1
                while k < i and round(self.sizes[i, k] * 20) == shade:
                    k += 1
                out.append(draw.tag("rect", x=float(left + j * side), y=float(top + i * side), width=float((k - j) * side),
                                    height=float(side), fill=draw.blend(stops, shade / 20)))
                j = k
            out.append(draw.tag("rect", x=float(left + i * side), y=float(top + i * side), width=float(side), height=float(side),
                                fill=look["axis"], fill_opacity=.45))
        if side >= 7:
            lines = "".join(f"M{left} {top + i * side}H{left + min(i + 1, n) * side}" for i in range(1, n)) + \
                "".join(f"M{left + i * side} {top + max(i - 1, 0) * side}V{top + size}" for i in range(1, n))
            out.append(draw.tag("path", d=lines, stroke=look["surface"], stroke_width=1, fill="none"))
            for i, j in zip(*np.nonzero(np.tril(self.sizes, -1) >= ALIKE)):  # a cross, so that color is not the only sign
                x, y, r = left + (j + .5) * side, top + (i + .5) * side, side * .2
                out.append(draw.tag("path", d=f"M{x - r:.1f} {y - r:.1f}l{2 * r:.1f} {2 * r:.1f}M{x + r:.1f} {y - r:.1f}l{-2 * r:.1f} "
                                    f"{2 * r:.1f}", stroke=look["surface"], stroke_width=1.5, fill="none"))
        at = 0
        for kind, count in sections:
            if at:
                out.append(draw.tag("path", d=f"M{left} {top + at * side}H{left + at * side}V{top + size}", stroke=look["ink"],
                                    stroke_width=1, fill="none"))
            if not named and count * side >= 12:
                name = KINDS[kind].capitalize()
                out.append(draw.write(left - 8, top + (at + count / 2) * side + 4, name, fill=look["ink"], anchor="end"))
                if count * side >= draw.text_width(name):
                    out.append(draw.write(left + (at + count / 2) * side, top + size + 16, name, fill=look["ink"]))
            at += count
        if named:
            for i, label in enumerate(self.labels):
                text, place = draw.shorten(label, room - 10), (i + .5) * side
                out.append(draw.write(left - 6, top + place + 4, text, fill=look["ink"], anchor="end"))
                out.append(draw.write(left + place + 4, top + size + 8, text, fill=look["ink"], anchor="end", turn=-90))
        # the key stands in the empty half above the squares, or beside them if there is little room
        wide, key = 120, max(left + size - 120, left + 5.5 * side + 10)
        for i in range(21):
            out.append(draw.tag("rect", x=float(key + i * wide / 21), y=float(top + 18), width=wide / 21 + .5, height=10.0,
                                fill=draw.blend(stops, i / 20)))
        out.append(draw.write(key, top + 11, "Size of the correlation", fill=look["ink"], anchor="start"))
        out += [draw.write(key + x * wide, top + 41, t, fill=look["quiet"], anchor=a) for x, t, a in
                ((0, "0", "start"), (.5, "0.5", "middle"), (1, "1", "end"))]
        if side >= 7 and (np.tril(self.sizes, -1) >= ALIKE).any():
            out.append(draw.write(key, top + 57, "×  can't be told apart", fill=look["quiet"], anchor="start"))
        width, height = math.ceil(max(left + size, key + wide) + 8), math.ceil(top + size + bottom)
        title = draw.tag("title", draw.clean("Correlations of the effects"))
        back = draw.tag("rect", width=width, height=height, fill=look["surface"])
        return draw.tag("svg", title + back + "".join(out), xmlns="http://www.w3.org/2000/svg", width=width, height=height,
                        viewBox=f"0 0 {width} {height}", font_family=draw.FONT, role="img")


def evaluate_design(table, factors, interactions, squares, block, response, high_correlation):
    """The report of the evaluation of a design."""
    found = DesignEvaluation(table, factors, interactions, squares, block, response, high_correlation)
    every = len(found.names) * (len(found.names) - 1) // 2
    settings = {"factors": found.names,
                "interactions": "all" if every > 1 and len(found.pairs) == every else [list(p) for p in found.pairs],
                "squares": found.squared, "block": found.block.name if found.block else None,
                "response": found.response.name if found.response else None, "high_correlation": found.limit}
    return Report(f"Evaluation of {table.name}", found.parts(), table=table, analysis=("evaluate_design", settings))
