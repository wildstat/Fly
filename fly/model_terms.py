"""The terms of a model, and the columns of numbers that stand for them: the model matrix.

    Factor   one column of the data: amounts, or groups
    Terms    which factors a model has, by themselves, squared and multiplied together

A term is a tuple of factor names: ("a",) is a by itself, ("a", "b") an interaction, ("a", "a") a square and () the
intercept. Nothing here knows about data tables, or needs a response, so a design can be looked at before it is run.

Inside the model matrix, every factor is coded so that the numbers are of a similar size:

    amounts   (value - center) / scale. With the middle and half the range of a design, this runs from -1 to 1
    groups    one column fewer than there are groups, which are 1 for their own group, -1 for the last one and 0 otherwise,
              so that what groups do adds up to 0
"""

import itertools
import math
from dataclasses import dataclass

import numpy as np

COMPARISONS = ("mean", "first")


@dataclass(frozen=True)
class Factor:
    """One column of the data. levels holds the labels of its groups, and is None for amounts."""

    name: str
    levels: tuple | None = None
    center: float = 0.0
    scale: float = 1.0

    @classmethod
    def of_amounts(cls, name, values):
        """A continuous factor that is measured from about its mean, rounded so that it is easy to read."""
        mean, low, high = float(values.mean()), float(values.min()), float(values.max())
        if low == high:
            return cls(name, None, low)
        center = round(mean, min(300, 2 - math.floor(math.log10(high - low))))
        return cls(name, None, center, max(high - center, center - low))

    @property
    def width(self):
        """How many columns of the matrix it has by itself."""
        return 1 if self.levels is None else len(self.levels) - 1

    def coded(self, values):
        """Its columns of the matrix. values holds numbers, or for groups the position of each row's group in levels."""
        if self.levels is None:
            return ((np.asarray(values, float) - self.center) / self.scale)[:, None]
        return np.vstack([np.eye(self.width), -np.ones(self.width)])[np.asarray(values, int)]

    def away(self):
        """How its distance from the center is written, such as (age - 40)."""
        if not self.center:
            return self.name
        return f"({self.name} {'-' if self.center > 0 else '+'} {abs(self.center):.15g})"


def choose_terms(names, interactions=(), squares=()):
    """The terms of a model: each factor by itself, then squares, then pairs, in the order of the names."""
    place = {n: i for i, n in enumerate(names)}
    pairs = {tuple(sorted(p, key=place.get)) for p in interactions}
    return ((), *((n,) for n in names), *((n, n) for n in names if n in squares),
            *sorted(pairs, key=lambda p: [place[n] for n in p]))


def _products(a, b):
    """Every column of a times every column of b."""
    return (a[:, :, None] * b[:, None, :]).reshape(len(a), -1)


class Terms:
    """The factors and terms of a model, and where each term is in the matrix."""

    def __init__(self, factors, terms):
        self.factors, self.terms = {f.name: f for f in factors}, tuple(terms)
        self.places, at = {}, 0
        for term in self.terms:
            width = math.prod(self.factors[n].width for n in term)
            self.places[term] = slice(at, at + width)
            at += width
        self.width = at

    def matrix(self, data):
        """The model matrix, with a row for each row of data: a dictionary of the values of each factor."""
        count = len(next(iter(data.values()))) if data else 1
        coded, out = {n: f.coded(data[n]) for n, f in self.factors.items()}, np.empty((count, self.width))
        for term, place in self.places.items():
            part = np.ones((count, 1))
            for n in term:
                part = _products(part, coded[n])
            out[:, place] = part
        return out

    def name(self, term):
        if not term:
            return "Intercept"
        return f"{term[0]}²" if len(term) == 2 and term[0] == term[1] else " × ".join(term)

    def split(self, term):
        """The names of the factors of a term that are groups, and of those that are amounts."""
        grouped = [n for n in term if self.factors[n].levels is not None]
        return tuple(grouped), tuple(n for n in term if n not in grouped)

    def _effect(self, grouped, amounts, cell):
        """The weights that give what one combination of groups does to the slope of some amounts, or to the level."""
        out = np.zeros(self.width)
        part = np.ones((1, 1))
        for n in grouped:
            part = _products(part, self.factors[n].coded([cell[n]]))
        term = next(t for t in self.terms if self.split(t) == (grouped, amounts))
        out[self.places[term]] = part[0]
        return out

    def _in_cell(self, amounts, cell):
        """The same, added up over every term with these amounts, whatever its groups."""
        return sum((self._effect(g, a, cell) for g, a in map(self.split, self.terms) if a == amounts), np.zeros(self.width))

    def effects(self, compare_with="mean"):
        """What is reported about each term, in the units of the data, as (term, label, weights).

        The weights times the estimates of the model matrix's columns give the effect. Groups are compared with the mean of
        all groups, each counted equally, or with the first group.
        """
        out, first = [], {n: 0 for n, f in self.factors.items() if f.levels is not None}
        for term in self.terms:
            grouped, amounts = self.split(term)
            unit = math.prod(self.factors[n].scale for n in amounts)
            start = 1 if compare_with == "first" else 0
            for cell in itertools.product(*(range(start, len(self.factors[n].levels)) for n in grouped)):
                if compare_with == "mean":
                    weights = self._effect(grouped, amounts, dict(zip(grouped, cell)))
                else:  # differences between cells, or differences of differences
                    weights = np.zeros(self.width)
                    for changed in itertools.product((False, True), repeat=len(grouped)):
                        at = {**first, **{n: c for n, c, yes in zip(grouped, cell, changed) if yes}}
                        weights += (-1) ** (len(grouped) - sum(changed)) * self._in_cell(amounts, at)
                if not term:  # the height where amounts that stand by themselves are 0
                    for n, f in self.factors.items():
                        if f.levels is None and (n,) in self.places:
                            slope = self._in_cell((n,), first) if compare_with == "first" else self._effect((), (n,), {})
                            weights = weights - slope * f.center / f.scale
                labels = {n: f"{n}: {self.factors[n].levels[c]}" for n, c in zip(grouped, cell)}
                out.append((term, self._label(term, labels), weights / unit))
        return out

    def _label(self, term, labels):
        if len(term) < 2:
            return labels.get(term[0], term[0]) if term else "Intercept"
        if term[0] == term[1]:
            return f"{self.factors[term[0]].away()}²"
        return " × ".join(labels.get(n) or self.factors[n].away() for n in term)


# ---------------------------------------------------------------- least squares

def independent(columns, tolerance=1e-7):
    """Which columns are not made from the ones before them, as positions."""
    kept, whole = [], np.zeros((len(columns), min(columns.shape)))
    for j, column in enumerate(columns.T):
        size = float(np.linalg.norm(column))
        left, basis = column, whole[:, :len(kept)]
        for _ in range(2):  # twice, so that rounding leaves nothing behind
            left = left - basis @ (basis.T @ left)
        length = float(np.linalg.norm(left))
        if length > tolerance * size and len(kept) < whole.shape[1]:
            whole[:, len(kept)] = left / length
            kept.append(j)
    return kept


class LeastSquares:
    """A linear model fitted by least squares. The first column of the matrix must be the intercept.

    Some columns may be made from others. Then those effects that the rows can't tell apart have no estimate, and
    can_estimate says which do. Nothing is left out silently.
    """

    def __init__(self, matrix, y):
        self.count, self.width = matrix.shape
        middle = float(y.mean())  # taken off first, so that large numbers lose nothing
        # everything but the residuals can be worked out from this small triangle, however many rows there are
        small = np.linalg.qr(np.column_stack([matrix, y - middle]), mode="r")
        self._columns, self._y = small[:, :-1], small[:, -1]
        self.kept = independent(self._columns)
        self.rank = len(self.kept)
        q, self._triangle = np.linalg.qr(self._columns[:, self.kept])
        self._reached = q @ (q.T @ self._y)
        self.estimates = np.zeros(self.width)
        self.estimates[self.kept] = np.linalg.solve(self._triangle, q.T @ self._y)
        dropped = [j for j in range(self.width) if j not in set(self.kept)]
        self.alike = np.zeros((self.width, len(dropped)))  # changes of the estimates that change nothing that is fitted
        self.alike[self.kept] = -np.linalg.solve(self._triangle, q.T @ self._columns[:, dropped])
        self.alike[dropped, range(len(dropped))] = 1
        away = y - middle
        self.residuals = away - matrix @ self.estimates
        self.predicted = y - self.residuals
        self.estimates[0] += middle
        self.total, self.left = float(away @ away), float(self.residuals @ self.residuals)
        self.explained = float(self._reached @ self._reached)
        self.df = self.count - self.rank
        self.exact = self.left <= 1e-22 * self.total or not self.total  # what is left is only rounding
        self.variance = self.left / self.df if self.df and not self.exact else None

    def can_estimate(self, weights):
        """Do the rows give a single answer for the estimates times these weights?"""
        weights = np.atleast_2d(weights)
        sizes = np.linalg.norm(weights, axis=1)[:, None] * np.linalg.norm(self.alike, axis=0)
        return (np.abs(weights @ self.alike) <= 1e-7 * sizes).all(axis=1)

    def spread(self, weights):
        """The variance of the estimates times some weights, as a share of the variance around the model."""
        half = np.linalg.solve(self._triangle.T, np.atleast_2d(weights)[:, self.kept].T)
        return (half ** 2).sum(axis=0)

    def without(self, place):
        """What some columns add to all the others: (degrees of freedom, sum of squares)."""
        if self.rank == self.width:  # quicker than fitting the model again without them
            rows = np.linalg.solve(self._triangle.T, np.eye(self.width)[:, place])
            part = self.estimates[place]
            return len(part), float(part @ np.linalg.solve(rows.T @ rows, part)) if len(part) else 0.0
        rest = self._columns[:, [j for j in range(self.width) if not place.start <= j < place.stop]]
        basis = np.linalg.qr(rest[:, independent(rest)])[0]
        return self.rank - basis.shape[1], float(((self._reached - basis @ (basis.T @ self._y)) ** 2).sum())

    def inflation(self, places):
        """The variance inflation factor of each term, which has to come after the intercept.

        For a term with several columns this is the generalized factor of Fox and Monette (1992), brought to the scale of one
        column by the root of its number of columns. None if some columns are made from others.
        """
        if self.rank < self.width:
            return [None] * len(places)
        columns = self._columns[1:, 1:]  # without the first row, each column is taken from its mean
        columns = columns / np.linalg.norm(columns, axis=0)
        like = columns.T @ columns
        whole, out = np.linalg.slogdet(like)[1], []
        for place in places:
            own = np.zeros(len(like), bool)
            own[place.start - 1:place.stop - 1] = True
            if not own.any():
                out.append(None)
                continue
            parts = np.linalg.slogdet(like[own][:, own])[1] + (np.linalg.slogdet(like[~own][:, ~own])[1] if (~own).any() else 0)
            out.append(math.exp((parts - whole) / own.sum()))
        return out
