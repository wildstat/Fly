"""Curves through points, and contours around them: polynomials, a smoothing spline, the bivariate normal and a kernel density.

These functions take plain arrays. What they find is drawn by graph.py and put in tables by analysis.py.
"""

import math

import numpy as np

CONTOURS = (50, 75, 90, 95)  # percent of the rows that each contour is meant to hold
MOST_KNOTS = 150  # of a smoothing spline. With this many different values of x or fewer, it is exact


class Curve:
    """A fitted curve: where it was fitted, its value at any x, and what is left over."""

    def __init__(self, x, y, value, parameters, estimates=None, errors=None, center=0.0, band=None):
        self.value, self.parameters, self.center, self.band = value, parameters, center, band
        self.estimates, self.errors = estimates, errors
        self.count, self.low, self.high = len(x), float(x.min()), float(x.max())
        self.residuals = y - value(x)
        total, left = float(((y - y.mean()) ** 2).sum()), float(self.residuals @ self.residuals)
        self.exact = left <= 1e-22 * total or not total  # what is left is only rounding
        df = self.count - parameters
        self.r_squared = 1 - left / total if total else None
        self.adjusted = 1 - left / df / (total / (self.count - 1)) if total and df > 1e-6 else None
        self.residual_sd = None if df <= 1e-6 else 0.0 if self.exact else math.sqrt(left / df)


def polynomial(x, y, degree, center):
    """Least squares with powers of x - center. None if there are too few different values of x."""
    if len(np.unique(x)) <= degree:
        return None
    away = x - center
    scale = float(np.abs(away).max())
    powers = np.arange(degree + 1)

    def design(at):
        return ((at - center) / scale)[:, None] ** powers
    q, r = np.linalg.qr(design(x))
    middle = float(y.mean())  # taken off first, so that large numbers lose nothing
    scaled = np.linalg.solve(r, q.T @ (y - middle))
    inverse = np.linalg.inv(r)

    def value(at):
        return middle + design(np.asarray(at, float)) @ scaled
    left, df = y - value(x), len(x) - degree - 1
    sd = math.sqrt(float(left @ left) / df) if df > 0 else None
    errors = None if sd is None else sd * np.sqrt((inverse ** 2).sum(axis=1)) / scale ** powers

    def band(at):
        """The standard error of the curve at some x."""
        return sd * np.sqrt(((design(np.asarray(at, float)) @ inverse) ** 2).sum(axis=1))
    estimates = scaled / scale ** powers
    estimates[0] += middle
    return Curve(x, y, value, degree + 1, estimates, errors, center, band if sd is not None else None)


def smoothing_spline(x, y):
    """A natural cubic smoothing spline. How smooth it is comes from generalized cross-validation.

    The curve uses at most half as many parameters as x has different values, so that it can't just join up a few points.
    It has a knot at every different x, or at some of them, if there are very many or some are very close together.
    None if x has fewer than 4 different values.
    """
    places, at, counts = np.unique(x, return_inverse=True, return_counts=True)
    if len(places) < 4:
        return None
    start, reach = places[0], places[-1] - places[0]
    middle = float(y.mean())
    level = np.bincount(at, y - middle) / counts
    u = (places - start) / reach
    knots = u if len(u) <= MOST_KNOTS else u[np.unique(np.linspace(0, len(u) - 1, MOST_KNOTS).round().astype(int))]
    kept = [0.0]  # places too close together for knots of their own share one
    for place in knots[1:]:
        if place - kept[-1] > 1e-4:
            kept.append(float(place))
    knots = np.array(kept)
    k, h = len(knots), np.diff(knots)
    if k < 4:
        return None
    # the curve is described by its values at the knots. bend gives its second derivatives there from those values
    q, r = np.zeros((k, k - 2)), np.zeros((k - 2, k - 2))
    inner = np.arange(k - 2)
    q[inner, inner], q[inner + 1, inner], q[inner + 2, inner] = 1 / h[:-1], -1 / h[:-1] - 1 / h[1:], 1 / h[1:]
    r[inner, inner] = (h[:-1] + h[1:]) / 3
    r[inner[:-1], inner[1:]] = r[inner[1:], inner[:-1]] = h[1:-1] / 6
    inside = np.linalg.solve(r, q.T)
    bend = np.vstack([np.zeros(k), inside, np.zeros(k)])

    def design(v):
        j = np.clip(np.searchsorted(knots, v, side="right") - 1, 0, k - 2)
        a, b, row = v - knots[j], knots[j + 1] - v, np.arange(len(v))
        out = -(a * b / 6)[:, None] * ((1 + a / h[j])[:, None] * bend[j + 1] + (1 + b / h[j])[:, None] * bend[j])
        out[row, j] += b / h[j]
        out[row, j + 1] += a / h[j]
        return out
    basis = design(u)
    root = np.linalg.cholesky(basis.T @ (basis * counts[:, None]))
    half = np.linalg.solve(root, q @ inside)
    rough, turn = np.linalg.eigh(np.linalg.solve(root, half.T))
    rough = np.where(np.arange(k) < 2, 0, np.maximum(rough, 0))  # straight lines are not rough at all
    seen = turn.T @ np.linalg.solve(root, basis.T @ (counts * level))
    total, n = float(((y - middle) ** 2).sum()), len(x)
    beyond = max(total - float(seen @ seen), 0)  # what no curve with these knots can reach

    def score(log_penalty):
        shrink = 1 / (1 + math.exp(log_penalty) * rough)
        free = n - shrink.sum()
        return (beyond + float((((1 - shrink) * seen) ** 2).sum())) / free ** 2 if free > 1e-3 else math.inf
    low, high = math.log(1e-3 / rough[-1]), math.log(1e6 / max(rough[2], 1e-9 * rough[-1]))
    grid = np.linspace(low, high, 200)
    most = max(3, len(places) / 2)
    grid = grid[[float((1 / (1 + math.exp(p) * rough)).sum()) <= most for p in grid]]
    best = int(np.argmin([score(p) for p in grid]))
    low, high = grid[max(best - 1, 0)], grid[min(best + 1, len(grid) - 1)]
    golden = (math.sqrt(5) - 1) / 2
    for _ in range(60):
        a, b = high - golden * (high - low), low + golden * (high - low)
        low, high = (low, b) if score(a) < score(b) else (a, high)
    shrink = 1 / (1 + math.exp((low + high) / 2) * rough)
    values = np.linalg.solve(root.T, turn @ (shrink * seen))
    return Curve(x, y, lambda v: middle + design((np.asarray(v, float) - start) / reach) @ values, float(shrink.sum()))


# ---------------------------------------------------------------- contours

def bivariate_normal(x, y):
    """The bivariate normal distribution of some points, with an ellipse for each percent. None if they are all on a line."""
    if len(x) < 3 or x.min() == x.max() or y.min() == y.max():
        return None
    mx, my, sx, sy = (float(t) for t in (x.mean(), y.mean(), x.std(ddof=1), y.std(ddof=1)))
    u, w = (x - mx) / sx, (y - my) / sy
    r = float(u @ w) / (len(x) - 1)
    if 1 - r * r < 1e-12:
        return None
    distance = (u * u - 2 * r * u * w + w * w) / (1 - r * r)
    turn, contours, inside = np.linspace(0, 2 * math.pi, 121), {}, {}
    for percent in CONTOURS:
        limit = -2 * math.log(1 - percent / 100)  # of the chi-square distribution with 2 degrees of freedom
        a, b = math.sqrt(limit) * np.cos(turn), math.sqrt(limit) * np.sin(turn)
        contours[percent] = [(mx + sx * a, my + sy * (r * a + math.sqrt(1 - r * r) * b))]
        inside[percent] = int((distance <= limit).sum())
    return {"means": (mx, my), "sds": (sx, sy), "correlation": r, "contours": contours, "inside": inside}


def bandwidth(x):
    """The usual width of the small curves of a kernel density in two directions, by the normal reference rule."""
    q1, q3 = np.quantile(x, [0.25, 0.75])
    sd = float(x.std(ddof=1))
    return 1.06 * (min(sd, float(q3 - q1) / 1.34) or sd) * len(x) ** -0.2


def kernel_density(x, y):
    """A kernel density of some points, with contours that hold each percent of them. None if x or y never changes."""
    if len(x) < 5 or x.min() == x.max() or y.min() == y.max():
        return None
    widths, grids, shares, smooth = (bandwidth(x), bandwidth(y)), [], [], []
    for values, width in zip((x, y), widths):
        low, high = values.min() - 3.5 * width, values.max() + 3.5 * width
        size = int(np.clip(4 * (high - low) / width, 40, 300))
        grid = np.linspace(low, high, size)
        spot = (values - low) / (high - low) * (size - 1)
        at = np.minimum(spot.astype(int), size - 2)
        grids.append(grid)
        shares.append((at, spot - at))
        smooth.append(np.exp(-0.5 * ((grid[:, None] - grid) / width) ** 2) / (width * math.sqrt(2 * math.pi)))
    # each point is shared between the four corners of its place on the grid, and the grid is then smoothed
    (i, a), (j, b) = shares
    corners = [(i, j, (1 - a) * (1 - b)), (i + 1, j, a * (1 - b)), (i, j + 1, (1 - a) * b), (i + 1, j + 1, a * b)]
    held = np.zeros((len(grids[0]), len(grids[1])))
    for p, q, weight in corners:
        np.add.at(held, (p, q), weight / len(x))
    density = smooth[0] @ held @ smooth[1].T
    at_points = sum(density[p, q] * weight for p, q, weight in corners)
    levels = {percent: float(np.quantile(at_points, 1 - percent / 100)) for percent in CONTOURS}
    return {"bandwidths": widths, "grids": grids, "density": density,
            "contours": {percent: contour(*grids, density, level) for percent, level in levels.items()}}


def contour(xs, ys, heights, level):
    """The lines along which a surface has some height, as a list of (x, y). heights has a row for each x."""
    above = heights > level
    joins = {}  # the places where the line crosses an edge of the grid, and those it goes on to

    def join(a, b):
        joins.setdefault(a, []).append(b)
        joins.setdefault(b, []).append(a)
    square = above[:-1, :-1] + 2 * above[1:, :-1] + 4 * above[1:, 1:] + 8 * above[:-1, 1:]
    for i, j in zip(*np.nonzero((square > 0) & (square < 15))):
        i, j = int(i), int(j)
        # an edge is named by its first corner and its direction
        edges = {"low": (i, j, 0), "right": (i + 1, j, 1), "high": (i, j + 1, 0), "left": (i, j, 1)}
        corners = (above[i, j], above[i + 1, j], above[i + 1, j + 1], above[i, j + 1])
        crossed = [edges[e] for e, a, b in (("low", 0, 1), ("right", 1, 2), ("high", 2, 3), ("left", 3, 0)) if corners[a] != corners[b]]
        if len(crossed) == 4 and (heights[i:i + 2, j:j + 2].mean() > level) != corners[0]:  # which way the two lines turn
            crossed = [crossed[3], *crossed[:3]]
        for a, b in zip(crossed[::2], crossed[1::2]):
            join(a, b)

    def place(edge):
        i, j, along_y = edge
        p, q = heights[i, j], heights[i + (not along_y), j + along_y]
        share = (level - p) / (q - p)
        return (xs[i], ys[j] + share * (ys[j + 1] - ys[j])) if along_y else (xs[i] + share * (xs[i + 1] - xs[i]), ys[j])
    out = []
    while joins:
        start = next((e for e, to in joins.items() if len(to) == 1), next(iter(joins)))
        line, here = [start], start
        while here in joins:
            to = joins[here]
            after = to.pop()
            if not to:
                del joins[here]
            joins[after].remove(here)
            if not joins[after]:
                del joins[after]
            line.append(after)
            here = after
        x, y = zip(*map(place, line))
        out.append((np.array(x), np.array(y)))
    return out
