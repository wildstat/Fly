"""Graphs. A graph is a table and some settings; it is drawn afresh from the table each time it is needed.

Drawing has two steps. First the data become marks (rectangles, lines, points) in the units of the
data. Then, once every mark is known, the axes are chosen and the marks are written as SVG.
"""

import math
import tempfile
import webbrowser
from pathlib import Path

import numpy as np

from . import draw, stats
from . import formula as fx
from . import values as v
from .commands import Command
from .errors import StatError, choose

GRAPH_TYPES = {
    "points": "One point for each row",
    "line_of_fit": "Points, with the least squares line and the 95% confidence band for its mean",
    "smooth_curve": "Points, with a smooth curve (loess: local straight lines, each through the nearest two thirds of the points)",
    "line": "A line joining the statistic of y at each x",
    "bars": "A bar for each group: its number of rows, or a statistic of the other column",
    "histogram": "How many rows fall in each range of values",
    "box_plot": "The median, the quartiles, and lines to the last values within 1.5 box lengths",
    "heatmap": "Darker colors where more rows share the same x and y",
}
STATISTICS = ("mean", "median", "sum", "min", "max")
SIZES = (200, 4000)
MOST_GROUPS, MOST_PANELS = 200, 12
MOST_POINTS_TO_FIND = 50_000


def day_numbers(data):
    """Dates as days from 1970, with missing as NaN."""
    return np.where(np.isnat(data), np.nan, data.astype("datetime64[s]").astype(np.int64) / 86400)


def literal(value, type):
    """A value as it is written in a condition."""
    return v.show(value) if type == "number" else fx.quote_text(v.show(value))


def both(*conditions):
    """Join conditions, any of which may be empty."""
    return " and ".join(c for c in conditions if c)


class Graph:
    """A graph of a table. Make one with table.graph(...). It follows its table when the data change."""

    def __init__(self, table, settings):
        self.table, self.settings, self.origin = table, settings, None
        self.type = Drawing(self).type  # finds any mistake in the settings now

    @property
    def code(self):
        """The line of Fly code that makes this graph."""
        return self.origin

    def save(self, path):
        """Save the graph as a picture, replacing any file already there.

        path: Where to save. The name must end in .svg, a format that stays sharp at any size and that web
            browsers and most word processors can show.
        """
        if not isinstance(path, (str, Path)) or not str(path).lower().endswith(".svg"):
            raise StatError("Graphs are saved as .svg pictures, so the file name must end in .svg.")
        picture = self.svg()
        try:
            Path(path).expanduser().write_text(picture, encoding="utf-8")
        except OSError as e:
            raise StatError(f'Can\'t save "{path}": {e.strerror}.') from None
        self.table._record(f"{self.origin}.save({fx.quote_text(str(path))})")
        return self

    def show(self):
        """Show the graph in your web browser."""
        with tempfile.NamedTemporaryFile("w", suffix=".svg", prefix="fly-graph-", delete=False, encoding="utf-8") as f:
            f.write(self.svg())
        webbrowser.open(Path(f.name).as_uri())
        return self

    def svg(self):
        """The picture, as SVG text."""
        return Drawing(self).picture()

    def describe(self):
        """The picture and the facts about it, for other programs."""
        d = Drawing(self)
        return {"svg": d.picture(), "code": self.origin, "graph_type": d.type, "notes": d.notes, "details": d.details}

    _repr_svg_ = svg

    def __repr__(self):
        d = Drawing(self)
        d.picture()
        named = [
            f"{k.replace('_', ' ')} {self.settings[k]}" for k in ("x", "y", "color", "panels_across", "panels_down") if self.settings[k]
        ]
        return "\n".join([f"Graph of {self.table.name}: {d.type.replace('_', ' ')}, {', '.join(named)}", *d.details, *d.notes])


GRAPH_COMMANDS = {name: Command(getattr(Graph, name), "Graphs", "other") for name in ("save", "show")}


class Side:
    """What one axis shows. Places are numbers: the value itself, days for a date, or 0, 1, 2... for groups."""

    def __init__(self, column=None):
        self.column, self.name = column, column.name if column else ""
        self.date = bool(column) and column.type == "date"
        self.kind = "empty" if column is None else "groups" if column.measure != "continuous" else "date" if self.date else "amount"
        self.levels, self.texts, self.places = [], [], None
        self.low, self.high = math.inf, -math.inf
        self.whole = False  # every value is a whole number
        self.zero = False  # bars stand on 0, so there is no gap beside it
        self.title, self.ticks = "", []

    @property
    def measured(self):
        return self.kind in ("amount", "date", "count")

    def text(self, place):
        return draw.day_text(place) if self.date else draw.show_number(place)

    def within(self, low, high):
        """The condition for a range that includes its start but not its end."""
        name = fx.quote_name(self.name)
        low, high = (fx.quote_text(draw.day_text(x)) if self.date else v.show(float(x)) for x in (low, high))
        return f"{name} >= {low} and {name} < {high}"


class Drawing:
    def __init__(self, graph, selection=False, dark=False):
        self.table, self.settings = graph.table, graph.settings
        self.selection, self.dark, self.colors = selection, dark, draw.COLORS[dark]
        self.notes, self.details = [], []
        s = self.settings
        found = {k: self._column(k) for k in ("x", "y", "color", "panels_across", "panels_down")}
        self.x, self.y = Side(found["x"]), Side(found["y"])
        self.color, self.across, self.down = found["color"], found["panels_across"], found["panels_down"]
        if found["x"] is None and found["y"] is None:
            raise StatError("Choose a column for x or y.")
        if found["x"] is found["y"]:
            raise StatError("x and y must be different columns.")
        self.amounts = self.color is not None and self.color.measure == "continuous"  # color shows an amount, not groups
        self.problems = self._problems()
        choose(s["graph_type"], ("auto", *GRAPH_TYPES), "graph type")
        self.type = self._suited() if s["graph_type"] == "auto" else s["graph_type"]
        if self.problems[self.type]:
            raise StatError(self.problems[self.type])
        choose(s["statistic"], STATISTICS, "statistic for a graph")
        self.counting = self.type == "histogram" or self.type == "bars" and "empty" in (self.x.kind, self.y.kind)
        self.stackable = self.type == "bars" and (self.counting or s["statistic"] == "sum")
        if s["stacked"] and self.type == "bars" and not self.stackable:
            raise StatError("Only counts and sums can be stacked, because other statistics don't add up to a total.")
        self.stacked = self.type == "histogram" or self.stackable and bool(s["stacked"])
        self.bin_width = s["bin_width"]
        if self.bin_width != "auto" and (
            isinstance(self.bin_width, bool) or not isinstance(self.bin_width, (int, float)) or not self.bin_width > 0
        ):
            raise StatError('The bin width must be a number above 0, or "auto".')

    def _column(self, setting):
        name = self.settings[setting]
        if name is not None and not isinstance(name, str):
            raise StatError(f"{setting} needs the name of one column.")
        return None if name is None else self.table.column(name)

    def _problems(self):
        """Why each type of graph can't be drawn from these columns. Empty if it can."""
        x, y = self.x, self.y
        kinds, by_groups = (x.kind, y.kind), "The color must be a column of groups for this type of graph."
        out = dict.fromkeys(GRAPH_TYPES, "")
        if y.kind != "amount" or x.kind not in ("amount", "date"):
            out["line_of_fit"] = out["smooth_curve"] = "This needs a continuous column for x and a continuous column of numbers for y."
        if y.kind != "amount" or x.kind == "empty":
            out["line"] = "A line needs a column for x and a continuous column of numbers for y."
        if kinds.count("groups") != 1 or "date" in kinds:
            out["bars"] = "Bars need one column of groups, and nothing or a continuous column of numbers for the other axis."
        if kinds.count("amount") != 1 or "date" in kinds:
            out["box_plot"] = "A box plot needs one continuous column of numbers, and nothing or a column of groups for the other axis."
        if "empty" not in kinds or "groups" in kinds:
            out["histogram"] = "A histogram needs one continuous column, on x or y, and nothing on the other."
        if "empty" in kinds:
            out["heatmap"] = "A heatmap needs a column for x and a column for y."
        elif self.color is not None:
            out["heatmap"] = "A heatmap uses color to show counts, so take the color column away first."
        for name in ("bars", "box_plot", "histogram"):
            if self.amounts and not out[name]:
                out[name] = by_groups
        return out

    def _suited(self):
        kinds = {self.x.kind, self.y.kind}
        wanted = (
            ("histogram", "bars")
            if "empty" in kinds
            else ("box_plot",)
            if kinds == {"groups", "amount"}
            else ("heatmap",)
            if kinds == {"groups"}
            else ()
        )
        return next((t for t in wanted if not self.problems[t]), "points")

    # ------------------------------------------------------------ choosing the rows and groups

    def _prepare(self):
        used = [c for c in (self.x.column, self.y.column, self.across, self.down) if c is not None]
        included = ~self.table._state.excluded
        keep = included & ~np.any([c.missing() for c in used], axis=0)
        self.rows = np.flatnonzero(keep)
        left_out = int(included.sum()) - len(self.rows)
        if not len(self.rows):
            raise StatError("There are no rows to draw. Every row is excluded or has a missing value.")
        if left_out:
            self.notes.append(f"{left_out:,} row{' is' if left_out == 1 else 's are'} left out because of a missing value.")
        for side in (self.x, self.y):
            self._place(side)
        self.picked = self.table._state.selected[self.rows] if self.selection else np.zeros(len(self.rows), bool)
        self.fading = bool(self.picked.any())
        self._group()
        self.panels = []
        for row, down, below in self._panel_groups(self.down, "panels_down"):
            for col, across, beside in self._panel_groups(self.across, "panels_across"):
                self.panels.append({"row": row, "col": col, "hit": down & across, "rows": both(beside, below), "marks": []})

    def _place(self, side):
        c = side.column
        if side.kind == "groups":
            levels, codes = c.codes()
            used, side.places = np.unique(codes[self.rows], return_inverse=True)
            if len(used) > MOST_GROUPS:
                hint = " Treat it as continuous instead." if c.type != "text" else ""
                raise StatError(f'"{c.name}" has {len(used):,} groups, and an axis can show {MOST_GROUPS}.{hint}')
            side.levels = [literal(levels[i], c.type) for i in used]
            side.texts = [v.show(levels[i], c.decimals if c.type == "number" else None) for i in used]
            side.low, side.high = -0.5, len(used) - 0.5
        elif side.kind == "empty":
            side.places = np.zeros(len(self.rows))
            side.low, side.high = -0.5, 0.5
        else:
            side.places = (day_numbers(c.data) if side.date else c.data)[self.rows].astype(float)
        side.places = side.places.astype(float)
        side.whole = side.kind == "amount" and bool(np.all(side.places == np.floor(side.places)))

    def _group(self):
        """Give every row a color group. Colors belong to a value, so they stay the same when rows are excluded."""
        n, first = len(self.rows), self.colors["groups"][0]
        self.group = np.zeros(n, int)
        self.groups = [{"label": "", "fill": first, "shape": 0, "rows": ""}]
        self.shades = None
        if self.color is None:
            return
        name = fx.quote_name(self.color.name)
        if self.amounts:
            data = (day_numbers(self.color.data) if self.color.type == "date" else self.color.data)[self.rows].astype(float)
            known = data[~np.isnan(data)]
            if not len(known):
                raise StatError(f'"{self.color.name}" has no values to color by.')
            self.shade_low, self.shade_high = float(known.min()), float(known.max())
            self.shades = (data - self.shade_low) / ((self.shade_high - self.shade_low) or 1)
            return
        levels, codes = self.color.codes()
        codes = codes[self.rows]
        named = len(levels) if len(levels) <= 8 else 7
        spot = np.where(codes < 0, named + 1, np.minimum(codes, named))
        self.groups = []
        for k in np.unique(spot):
            if k < named:
                one = {
                    "label": v.show(levels[k], self.color.decimals if self.color.type == "number" else None),
                    "fill": self.colors["groups"][k],
                    "shape": int(k),
                    "rows": f"{name} = {literal(levels[k], self.color.type)}",
                }
            elif k == named:
                listed = ", ".join(literal(x, self.color.type) for x in levels[:named])
                one = {
                    "label": f"{len(levels) - named} others",
                    "fill": self.colors["other"],
                    "shape": 0,
                    "rows": f"{name} not in ({listed})",
                }
                self.notes.append(f'Color shows the first {named} of the {len(levels)} groups in "{self.color.name}". The others are gray.')
            else:
                one = {"label": "missing", "fill": self.colors["other"], "shape": 7, "rows": f"is_missing({name})"}
            self.group[spot == k] = len(self.groups)
            self.groups.append(one)

    def _panel_groups(self, column, setting):
        """(number, which rows, condition) for each panel along one direction."""
        self.panel_texts = getattr(self, "panel_texts", {})
        self.panel_texts[setting] = [""]
        if column is None:
            return [(0, np.ones(len(self.rows), bool), "")]
        levels, codes = column.codes()
        codes = codes[self.rows]
        used = np.unique(codes)
        if len(used) > MOST_PANELS:
            raise StatError(
                f'"{column.name}" has {len(used):,} different values, and there can be {MOST_PANELS} panels in a row or column.'
            )
        self.panel_texts[setting] = [v.show(levels[k], column.decimals if column.type == "number" else None) for k in used]
        return [(i, codes == k, f"{fx.quote_name(column.name)} = {literal(levels[k], column.type)}") for i, k in enumerate(used)]

    # ------------------------------------------------------------ turning the data into marks

    def _reach(self, side, *places):
        for p in places:
            side.low, side.high = min(side.low, float(np.min(p))), max(side.high, float(np.max(p)))

    def _build(self):
        # base is the axis that bars and boxes stand on, and tall the one that they measure
        turned = {"bars": self.y.kind == "groups", "histogram": self.y.measured, "box_plot": self.x.kind == "amount"}.get(self.type, False)
        self.base, self.tall = (self.y, self.x) if turned else (self.x, self.y)
        self.turned = turned
        if self.counting:
            self.tall.kind, self.tall.title = "count", "count"
            self.tall.low, self.tall.high = math.inf, -math.inf
        # groups of the same color as their axis have nothing to stand side by side with
        same = self.color is not None and self.color is self.base.column
        self.beside = len(self.groups) if not (same or self.stacked) else 1
        getattr(self, f"_build_{self.type}")()
        for side in (self.x, self.y):
            if side.kind in ("amount", "date", "count"):
                if side.high == side.low:
                    side.low, side.high = (side.low - 0.5, side.high + 0.5) if side.kind != "count" else (0, 1)
                gap = (side.high - side.low) * 0.04
                at_zero = side.zero and self.type in ("bars", "histogram")
                side.low, side.high = (
                    side.low if at_zero and side.low == 0 else side.low - gap,
                    side.high if at_zero and side.high == 0 else side.high + gap,
                )

    def _rectangle(self, panel, base, tall, group=None, **more):
        """A bar, given its reach along the axis it stands on and the axis it measures."""
        (x0, x1), (y0, y1) = (tall, base) if self.turned else (base, tall)
        panel["marks"].append(
            {
                "shape": "rectangle",
                "x0": x0,
                "x1": x1,
                "y0": y0,
                "y1": y1,
                "fill": self.groups[group]["fill"] if group is not None else None,
                **more,
            }
        )

    def _slot(self, group, width):
        """Where a color group stands beside the others, as (start, end) from the middle of its place."""
        if self.beside == 1:
            return -width / 2, width / 2
        one = width / self.beside
        return -width / 2 + group * one, -width / 2 + (group + 1) * one

    def _add_points(self, panel, hit, offset=None):
        at = np.flatnonzero(hit)
        x, y = self.x.places[at], self.y.places[at]
        # points that share a place on an axis of groups are spread out, always in the same way for the same row
        spread = (((self.rows[at] + 1) * 0.6180339887498949) % 1 - 0.5) * 0.5
        both_groups = not self.x.measured and not self.y.measured
        if not self.x.measured:
            x = x + (spread if offset is None else offset)
        if not self.y.measured:
            y = y + ((((self.rows[at] + 1) * 0.7548776662466927) % 1 - 0.5) * 0.5 if both_groups else spread if offset is None else offset)
        for side, places in ((self.x, x), (self.y, y)):
            if side.measured and len(places):
                self._reach(side, places)
        panel.setdefault("points", []).append((x, y, at))

    def _build_points(self):
        for p in self.panels:
            self._add_points(p, p["hit"])

    def _lines(self, panel):
        """Each color group's rows, or all of them together when the color shows an amount."""
        for g, group in enumerate(self.groups):
            hit = panel["hit"] & (self.group == g)
            if hit.any():
                yield group, hit, self.colors["ink"] if self.amounts else group["fill"], both(panel["rows"], group["rows"])

    def _where(self, panel, group):
        return [
            t for t in (self.panel_texts["panels_down"][panel["row"]], self.panel_texts["panels_across"][panel["col"]], group["label"]) if t
        ]

    def _build_line_of_fit(self):
        self._build_points()
        for p in self.panels:
            for group, hit, color, rows in self._lines(p):
                x, y = self.x.places[hit], self.y.places[hit]
                fit, label = stats.line_of_fit(x, y), ", ".join(self._where(p, group))
                lead = f"{label}: " if label else ""
                if fit is None:
                    self.notes.append(f"{lead}no line, because it needs two rows with different values of {self.x.name}.")
                    continue
                at = np.linspace(x.min(), x.max(), 60)
                line = fit["intercept"] + fit["slope"] * at
                if fit["band"] is not None:
                    half = fit["band"](at)
                    self._reach(self.y, line - half, line + half)
                    p["marks"].append(
                        {
                            "shape": "area",
                            "x": np.concatenate([at, at[::-1]]),
                            "y": np.concatenate([line - half, (line + half)[::-1]]),
                            "fill": color,
                        }
                    )
                number = draw.show_number
                if self.x.date:
                    said = f"{self.y.name} changes by {number(fit['slope'])} for each day of {self.x.name}"
                else:
                    sign = "-" if fit["slope"] < 0 else "+"
                    said = f"{self.y.name} = {number(fit['intercept'])} {sign} {number(abs(fit['slope']))} × {self.x.name}"
                quality = "" if fit["r_squared"] is None else f", R² {fit['r_squared']:.3f}"
                self.details.append(f"{lead}{said}{quality}, {fit['count']:,} rows")
                p["marks"].append(
                    {"shape": "line", "x": at[[0, -1]], "y": line[[0, -1]], "stroke": color, "tip": self.details[-1], "rows": rows}
                )

    def _build_smooth_curve(self):
        self._build_points()
        for p in self.panels:
            for group, hit, color, rows in self._lines(p):
                x, y = self.x.places[hit], self.y.places[hit]
                label = ", ".join(self._where(p, group))
                if x.min() == x.max():
                    self.notes.append(
                        f"{label + ': ' if label else ''}no curve, because it needs two rows with different values of {self.x.name}."
                    )
                    continue
                at = np.linspace(x.min(), x.max(), 100)
                curve = stats.smooth_curve(x, y, at)
                self._reach(self.y, curve)
                p["marks"].append(
                    {
                        "shape": "line",
                        "x": at,
                        "y": curve,
                        "stroke": color,
                        "tip": "Smooth curve" + (f"\n{label}" if label else ""),
                        "rows": rows,
                    }
                )

    def _statistic(self, codes, n, side, hit):
        """The chosen statistic of one axis for each of n groups."""
        if n == len(codes):  # one value each, so every statistic is that value
            out = np.empty(n)
            out[codes] = side.places[hit]
            return out
        return np.array(stats.grouped(self.settings["statistic"], side.places[hit], np.zeros(len(codes), bool), codes, n), float)

    def _build_line(self):
        self.y.title = f"{self.settings['statistic']} of {self._heading(self.y)}"
        for p in self.panels:
            for group, hit, color, rows in self._lines(p):
                at, codes = np.unique(self.x.places[hit], return_inverse=True)
                values = self._statistic(codes, len(at), self.y, hit)
                if self.x.measured:
                    self._reach(self.x, at)
                self._reach(self.y, values)
                where = self._where(p, group)
                if len(at) > 1:
                    p["marks"].append({"shape": "line", "x": at, "y": values, "stroke": color, "tip": "\n".join(where), "rows": rows})
                if len(at) <= 60:
                    for a, value, count in zip(at, values, np.bincount(codes)):
                        spot = self.x.text(a) if self.x.measured else self.x.texts[int(a)]
                        shown = spot if self.x.measured else self.x.levels[int(a)]
                        shown = fx.quote_text(shown) if self.x.date and self.x.measured else v.show(float(a)) if self.x.measured else shown
                        p["marks"].append(
                            {
                                "shape": "dot",
                                "x": a,
                                "y": value,
                                "fill": color,
                                "rows": both(f"{fx.quote_name(self.x.name)} = {shown}", rows),
                                "tip": "\n".join(
                                    [
                                        f"{self.settings['statistic']} {draw.show_number(value)}",
                                        f"{self.x.name}: {spot}",
                                        *where,
                                        f"{count:,} row{'' if count == 1 else 's'}",
                                    ]
                                ),
                            }
                        )

    def _build_bars(self):
        base, tall = self.base, self.tall
        tall.zero = True
        self._reach(tall, 0)
        if not self.counting:
            tall.title = f"{self.settings['statistic']} of {self._heading(tall)}"
        n = len(base.levels)
        for p in self.panels:
            up, below = np.zeros(n), np.zeros(n)
            for g, group in enumerate(self.groups):
                hit = p["hit"] & (self.group == g)
                if not hit.any():
                    continue
                present, codes = np.unique(base.places[hit].astype(int), return_inverse=True)
                counts, chosen = np.bincount(codes), np.bincount(codes, weights=self.picked[hit])
                values = counts.astype(float) if self.counting else self._statistic(codes, len(present), tall, hit)
                for k, count, some, value in zip(present, counts, chosen, values):
                    start = 0.0
                    if self.stacked:
                        pile = up if value >= 0 else below
                        start = pile[k]
                        pile[k] += value
                    self._reach(tall, start + value)
                    a, b = self._slot(g, 0.8)
                    name = "rows" if self.counting else f"{self.settings['statistic']} of {tall.name}"
                    tip = [
                        f"{draw.show_number(value)} {name}" if self.counting else f"{name} {draw.show_number(value)}",
                        f"{base.name}: {base.texts[k]}",
                    ]
                    tip += self._where(p, group) + ([] if self.counting else [f"{count:,} row{'' if count == 1 else 's'}"])
                    self._rectangle(
                        p,
                        (k + a, k + b),
                        (start, start + value),
                        g,
                        tip="\n".join(tip),
                        part=some / count,
                        counted=self.counting,
                        rows=both(f"{fx.quote_name(base.name)} = {base.levels[k]}", p["rows"], group["rows"]),
                    )

    def _bins(self, side, width="auto", most=60):
        """Ranges of equal width with round edges, and the range each row falls in."""
        x = side.places
        low, high = float(x.min()), float(x.max())
        if width == "auto":
            q1, q3 = np.quantile(x, [0.25, 0.75])
            rough = 2 * (q3 - q1) / len(x) ** (1 / 3) or (high - low) / 10 or 1
            rough = max(rough, (high - low) / min(most, 50))
            days = (1 / 24, 0.25, 1, 7, 14, 28, 91, 182, 364)
            width = next((d for d in days if d >= rough * 0.99), None) if side.date else None
            width = width or draw.round_step(rough / 1.4)
            if not side.date and side.kind == "amount" and width < 1 and np.all(x == np.floor(x)):
                width = 1.0
        if (high - low) / width > 1000:
            raise StatError(f"A bin width of {draw.show_number(width)} would make more than 1,000 bars. Choose a larger one.")
        first = math.floor(low / width + 1e-9)
        places = max(0, 9 - math.floor(math.log10(width)))
        edges = np.array([round(i * width, places) + 0.0 for i in range(first - 1, math.floor(high / width + 1e-9) + 3)])
        spot = np.searchsorted(edges, x, side="right") - 1
        start, end = spot.min(), spot.max()
        return width, edges[start : end + 2], spot - start

    def _build_histogram(self):
        base, tall = self.base, self.tall
        self.bin_width, edges, spots = self._bins(base, self.bin_width)
        tall.zero = True
        self._reach(tall, 0)
        self._reach(base, edges)
        for p in self.panels:
            pile = np.zeros(len(edges) - 1)
            for g, group in enumerate(self.groups):
                hit = p["hit"] & (self.group == g)
                counts, chosen = np.bincount(spots[hit], minlength=len(pile)), np.bincount(spots[hit], self.picked[hit], len(pile))
                for k in np.flatnonzero(counts):
                    tip = [
                        f"{counts[k]:,} row{'' if counts[k] == 1 else 's'}",
                        f"{base.name}: {base.text(edges[k])} up to {base.text(edges[k + 1])}",
                    ]
                    self._rectangle(
                        p,
                        (edges[k], edges[k + 1]),
                        (pile[k], pile[k] + counts[k]),
                        g,
                        tip="\n".join(tip + self._where(p, group)),
                        part=chosen[k] / counts[k],
                        counted=True,
                        rows=both(base.within(edges[k], edges[k + 1]), p["rows"], group["rows"]),
                    )
                pile += counts
            self._reach(tall, pile)

    def _build_box_plot(self):
        base, tall = self.base, self.tall
        for p in self.panels:
            for g, group in enumerate(self.groups):
                hit = p["hit"] & (self.group == g)
                for k in np.unique(base.places[hit]).astype(int):
                    mine = hit & (base.places == k)
                    b = stats.box(tall.places[mine])
                    a, z = self._slot(g, 0.7)
                    inset = (z - a) * 0.08
                    a, z = k + a + inset, k + z - inset
                    middle, quarter = (a + z) / 2, (z - a) / 4
                    number, rows = draw.show_number, both(p["rows"], group["rows"])
                    tip = [
                        f"median {number(b['median'])}",
                        f"quartiles {number(b['q1'])} and {number(b['q3'])}",
                        f"lines to {number(b['low'])} and {number(b['high'])}",
                    ]
                    if base.column is not None:
                        rows = both(f"{fx.quote_name(base.name)} = {base.levels[k]}", rows)
                        tip.append(f"{base.name}: {base.texts[k]}")
                    tip = "\n".join(tip + self._where(p, group) + [f"{b['count']:,} row{'' if b['count'] == 1 else 's'}"])
                    for (u0, u1), (w0, w1) in (
                        ((middle, middle), (b["low"], b["q1"])),
                        ((middle, middle), (b["q3"], b["high"])),
                        ((middle - quarter, middle + quarter), (b["low"], b["low"])),
                        ((middle - quarter, middle + quarter), (b["high"], b["high"])),
                        ((a, z), (b["median"], b["median"])),
                    ):
                        u, w = np.array([u0, u1]), np.array([w0, w1])
                        p["marks"].append(
                            {
                                "shape": "line",
                                "x": w if self.turned else u,
                                "y": u if self.turned else w,
                                "stroke": group["fill"],
                                "over": w0 == w1 == b["median"] and (u0, u1) == (a, z),
                            }
                        )
                    self._rectangle(p, (a, z), (b["q1"], b["q3"]), g, tip=tip, rows=rows, outlined=True)
                    values = tall.places[mine]
                    self._reach(tall, values)
                    beyond = mine & ((tall.places < b["low"]) | (tall.places > b["high"]))
                    if beyond.any():
                        self._add_points(p, beyond, middle - k)

    def _build_heatmap(self):
        sides = []
        for side in (self.x, self.y):
            if side.measured:
                _, edges, spots = self._bins(side, most=25)
                self._reach(side, edges)
                sides.append(
                    (
                        edges[:-1],
                        edges[1:],
                        spots,
                        [side.within(a, b) for a, b in zip(edges, edges[1:])],
                        [f"{side.text(a)} up to {side.text(b)}" for a, b in zip(edges, edges[1:])],
                    )
                )
            else:
                k = np.arange(len(side.levels))
                sides.append(
                    (k - 0.5, k + 0.5, side.places.astype(int), [f"{fx.quote_name(side.name)} = {x}" for x in side.levels], side.texts)
                )
        (x0, x1, xs, x_rows, x_texts), (y0, y1, ys, y_rows, y_texts) = sides
        cells = []
        for p in self.panels:
            cell = xs[p["hit"]] * len(y0) + ys[p["hit"]]
            found, codes = np.unique(cell, return_inverse=True)
            for where, count, some in zip(found, np.bincount(codes), np.bincount(codes, self.picked[p["hit"]])):
                cells.append((p, *divmod(int(where), len(y0)), int(count), some))
        self.most = max(c[3] for c in cells)
        for p, i, j, count, some in cells:
            tip = [
                f"{count:,} row{'' if count == 1 else 's'}",
                f"{self.x.name}: {x_texts[i]}",
                f"{self.y.name}: {y_texts[j]}",
            ] + self._where(p, {"label": ""})
            p["marks"].append(
                {
                    "shape": "rectangle",
                    "x0": x0[i],
                    "x1": x1[i],
                    "y0": y0[j],
                    "y1": y1[j],
                    "tip": "\n".join(tip),
                    "part": some / count,
                    "fill": draw.blend(self.colors["counts"], count / self.most),
                    "rows": both(x_rows[i], y_rows[j], p["rows"]),
                }
            )

    # ------------------------------------------------------------ drawing the marks

    @staticmethod
    def _heading(side):
        c = side.column
        return "" if c is None else f"{c.name} ({c.units})" if c.units else c.name

    def _title(self, setting, usual):
        given = self.settings[setting]
        return usual if given is None else str(given)

    def picture(self):
        """The whole graph as SVG text. Also sets notes, details, spots (where the points are) and frames (where the panels are)."""
        self.notes, self.details = [], []
        self._prepare()
        self._build()
        s, c, x, y = self.settings, self.colors, self.x, self.y
        width, height, out = s["width"], s["height"], []
        whole = self._title("title", " by ".join(t for t in (y.name, x.name) if t))
        x_title, y_title = self._title("x_title", x.title or self._heading(x)), self._title("y_title", y.title or self._heading(y))
        rows, cols = len(self.panel_texts["panels_down"]), len(self.panel_texts["panels_across"])

        legend, legend_wide = self._legend()
        top = 12 + (24 if whole else 0) + (34 if self.across is not None else 0)
        right = 14 + (34 if self.down is not None else 0) + (legend_wide + 14 if legend else 0)
        gap = 8
        tall = (height - top - 48 - gap * (rows - 1)) / rows
        y_ticks = self._ticks(y, max(2, int(tall / 38)))
        y_room = min(140, max([draw.text_width(t) for _, t in y_ticks], default=0))
        left = 10 + (20 if y_title else 0) + (y_room + 8 if y_ticks else 0)
        wide = (width - left - right - gap * (cols - 1)) / cols
        most = max(2, int(wide / 60))
        x_ticks = self._ticks(x, most)
        while x.measured and most > 1 and max([draw.text_width(t) for _, t in x_ticks], default=0) + 10 > wide / max(len(x_ticks), 1):
            most -= 1
            x_ticks = self._ticks(x, most)
        band = wide / max(len(x.texts), 1)
        longest = max([draw.text_width(t) for _, t in x_ticks], default=0)
        slant = not x.measured and longest + 6 > band
        x_room = min(90, longest * 0.75 + 12) if slant else 16 if x_ticks else 0
        bottom = 10 + x_room + (20 if x_title else 0)
        tall = (height - top - bottom - gap * (rows - 1)) / rows
        if wide < 30 or tall < 30:
            raise StatError("There is not enough room for this many panels. Make the graph larger, or use fewer panels.")

        out.append(draw.tag("rect", x=0, y=0, width=width, height=height, fill=c["surface"]))
        if whole:
            out.append(draw.write(left, 24, draw.shorten(whole, width - left - 14, 14), 14, c["ink"], "start", bold=True))
        middle = left + (wide * cols + gap * (cols - 1)) / 2
        centre = top + (tall * rows + gap * (rows - 1)) / 2
        if x_title:
            out.append(draw.write(middle, height - 9, draw.shorten(x_title, width - 20, 12), 12, c["quiet"]))
        if y_title:
            out.append(draw.write(18, centre, draw.shorten(y_title, height - 20, 12), 12, c["quiet"], turn=-90))
        if self.across is not None:
            out.append(draw.write(middle, top - 23, draw.shorten(self._heading_of(self.across), width - 20, 12), 12, c["quiet"]))
            for i, t in enumerate(self.panel_texts["panels_across"]):
                out.append(draw.write(left + i * (wide + gap) + wide / 2, top - 6, draw.shorten(t, wide), 11, c["ink"], bold=True))
        if self.down is not None:
            edge = left + wide * cols + gap * (cols - 1)
            out.append(draw.write(edge + 30, centre, draw.shorten(self._heading_of(self.down), height - 20, 12), 12, c["quiet"], turn=90))
            for i, t in enumerate(self.panel_texts["panels_down"]):
                out.append(
                    draw.write(edge + 10, top + i * (tall + gap) + tall / 2, draw.shorten(t, tall), 11, c["ink"], turn=90, bold=True)
                )

        self.frames, self.spots = [], []
        total = len(self.rows)
        self.radius = 4 if total <= 500 else 3 if total <= 5000 else 1.5
        for number, p in enumerate(self.panels):
            a, b = left + p["col"] * (wide + gap), top + p["row"] * (tall + gap)
            self._frame(
                out,
                p,
                a,
                b,
                wide,
                tall,
                x_ticks if p["row"] == rows - 1 else [],
                y_ticks if p["col"] == 0 else [],
                x_ticks,
                y_ticks,
                slant,
                band,
                y_room,
                f"panel-{number}",
            )
        if legend:
            out.append(draw.tag("g", legend(12 + (24 if whole else 0)), transform=f"translate({width - legend_wide - 10:.1f} 0)"))
        said = f"{self.type.replace('_', ' ')}: {whole or ' by '.join(t for t in (y.name, x.name) if t)}, {total:,} rows"
        return draw.tag(
            "svg",
            "".join(out),
            xmlns="http://www.w3.org/2000/svg",
            width=width,
            height=height,
            viewBox=f"0 0 {width} {height}",
            font_family=draw.FONT,
            role="img",
            aria_label=said,
        )

    @staticmethod
    def _heading_of(column):
        return column.name + (f" ({column.units})" if column.units else "")

    def _ticks(self, side, most):
        if side.kind == "empty":
            return []
        if side.kind == "groups":
            return list(enumerate(side.texts))
        if side.date:
            return draw.date_ticks(side.low, side.high, most)
        found = draw.number_ticks(side.low, side.high, most)
        return [t for t in found if t[0] == int(t[0])] if side.kind == "count" or side.whole else found

    def _frame(self, out, p, a, b, wide, tall, x_shown, y_shown, x_ticks, y_ticks, slant, band, y_room, name):
        x, y, c = self.x, self.y, self.colors
        flip = y.kind == "groups"  # the first group goes at the top

        def across(place):
            return a + (np.asarray(place) - x.low) / (x.high - x.low) * wide

        def upward(place):
            share = (np.asarray(place) - y.low) / (y.high - y.low)
            return b + (share if flip else 1 - share) * tall

        if x.measured:
            out += [draw.tag("path", d=f"M{across(t):.1f} {b:.1f}v{tall:.1f}", stroke=c["grid"]) for t, _ in x_ticks]
        if y.measured:
            out += [draw.tag("path", d=f"M{a:.1f} {upward(t):.1f}h{wide:.1f}", stroke=c["grid"]) for t, _ in y_ticks]
        marks = sorted(
            p["marks"], key=lambda m: (m["shape"] != "area", m["shape"] == "line" and not self.type == "box_plot", m["shape"] == "dot")
        )
        inside, points = [], []
        for px, py, at in p.get("points", []):
            points += self._points(across(px), upward(py), at)
            self.spots.append((across(px), upward(py), self.rows[at] + 1))
        under = [m for m in marks if m["shape"] == "rectangle"]
        for m in under:
            inside += self._bar(m, across, upward)
        inside += points
        for m in marks:
            if m["shape"] == "area":
                inside.append(draw.tag("path", d=draw.path(across(m["x"]), upward(m["y"]), True), fill=m["fill"], fill_opacity=0.15))
            elif m["shape"] == "line":
                d = draw.path(across(m["x"]), upward(m["y"]))
                box = self.type == "box_plot"
                inside.append(
                    draw.tag(
                        "path",
                        d=d,
                        fill="none",
                        stroke=m["stroke"],
                        stroke_width=(3 if m.get("over") else 1.5) if box else 2,
                        stroke_linejoin="round",
                        stroke_linecap="butt" if box else "round",
                    )
                )
                if self.selection and m.get("tip"):
                    inside.append(
                        draw.tag("path", d=d, fill="none", stroke="transparent", stroke_width=14, data_tip=m["tip"], data_rows=m["rows"])
                    )
            elif m["shape"] == "dot":
                inside.append(
                    draw.tag(
                        "circle",
                        cx=float(across(m["x"])),
                        cy=float(upward(m["y"])),
                        r=4,
                        fill=m["fill"],
                        stroke=c["surface"],
                        stroke_width=1.5,
                        **self._live(m),
                    )
                )
        out.append(draw.tag("defs", draw.tag("clipPath", draw.tag("rect", x=a - 5, y=b - 5, width=wide + 10, height=tall + 10), id=name)))
        out.append(draw.tag("g", "".join(inside), clip_path=f"url(#{name})"))
        out.append(draw.tag("path", d=f"M{a:.1f} {b:.1f}v{tall:.1f}h{wide:.1f}", fill="none", stroke=c["axis"]))

        last = -math.inf
        for t, label in x_shown:
            at = float(across(t))
            if at - last < (13 if slant else 0):
                continue
            last = at
            if slant:
                out.append(draw.write(at + 4, b + tall + 13, draw.shorten(label, 100), 11, c["quiet"], "end", turn=-45))
            else:
                out.append(draw.write(at, b + tall + 16, label, 11, c["quiet"]))
        last = math.inf if not flip else -math.inf
        for t, label in y_shown:
            at = float(upward(t))
            if abs(at - last) < 12:
                continue
            last = at
            out.append(draw.write(a - 7, at + 4, draw.shorten(label, y_room + 1), 11, c["quiet"], "end"))
        self.frames.append({"left": a, "top": b, "width": wide, "height": tall, "rows": p["rows"]})

    def _live(self, mark):
        """What the window needs to know about a mark. A saved picture has none of this."""
        return {"data_tip": mark["tip"], "data_rows": mark["rows"]} if self.selection and mark.get("tip") else {}

    def _bar(self, m, across, upward):
        xs, ys = sorted((float(across(m["x0"])), float(across(m["x1"])))), sorted((float(upward(m["y0"])), float(upward(m["y1"]))))
        gap = 0.5 if xs[1] - xs[0] > 3 and ys[1] - ys[0] > 1.5 else 0
        x0, x1, y0, y1 = xs[0] + gap, xs[1] - gap, ys[0] + (gap if self.type != "bars" else 0), ys[1]
        place = {"x": x0, "y": y0, "width": max(x1 - x0, 0.5), "height": max(y1 - y0, 0.5)}
        if m.get("outlined"):
            solid = draw.tag("rect", **place, fill=self.colors["surface"])
            return [
                solid,
                draw.tag("rect", **place, fill=m["fill"], fill_opacity=0.25, stroke=m["fill"], stroke_width=1.5, **self._live(m)),
            ]
        part = m.get("part", 0)
        if not self.fading:
            return [draw.tag("rect", **place, fill=m["fill"], **self._live(m))]
        if not m.get("counted"):  # a statistic or a cell is bright if any of its rows are selected
            return [draw.tag("rect", **place, fill=m["fill"], fill_opacity=None if part else 0.3, **self._live(m))]
        bright = dict(place)
        if self.turned:
            bright["width"] *= part
        else:
            bright["height"] *= part
            bright["y"] += place["height"] * (1 - part)
        return [
            draw.tag("rect", **place, fill=m["fill"], fill_opacity=0.3, **self._live(m)),
            draw.tag("rect", **bright, fill=m["fill"], pointer_events="none") if part else "",
        ]

    def _points(self, xs, ys, at):
        """The points, as one path for each look."""
        looks = []
        if self.shades is not None:
            steps = np.where(np.isnan(self.shades[at]), -1, np.minimum((np.nan_to_num(self.shades[at]) * 16).astype(int), 15))
            for k in np.unique(steps):
                looks.append((steps == k, self.colors["other"] if k < 0 else draw.blend(self.colors["amounts"], k / 15), 0))
        else:
            looks = [(self.group[at] == g, group["fill"], group["shape"]) for g, group in enumerate(self.groups)]
        picked, small, out = self.picked[at], self.radius < 3, []
        usual = 0.85 if len(self.rows) <= 500 else 0.6 if len(self.rows) <= 5000 else 0.4
        for bright in (False, True):
            for hit, fill, shape in looks:
                hit = hit & (picked == bright)
                if not hit.any():
                    continue
                opacity = 1 if bright else usual * (0.25 if self.fading else 1)
                if small:
                    d = "".join(f"M{px:.1f} {py:.1f}h0" for px, py in zip(xs[hit].tolist(), ys[hit].tolist()))
                    out.append(
                        draw.tag("path", d=d, stroke=fill, stroke_width=3, stroke_linecap="round", stroke_opacity=opacity, fill="none")
                    )
                else:
                    d = draw.symbols(xs[hit].tolist(), ys[hit].tolist(), self.radius, shape)
                    out.append(draw.tag("path", d=d, fill=fill, fill_opacity=opacity))
        return out

    def _legend(self):
        """A function that draws the legend at a height, and its width."""
        c = self.colors
        if self.type == "heatmap" or self.amounts:
            if self.type == "heatmap":
                title, stops, low, high = "count", c["counts"], "0", draw.show_number(self.most)
            else:
                title, stops = self._heading_of(self.color), c["amounts"]
                low, high = (
                    (draw.day_text(x) if self.color.type == "date" else draw.show_number(x)) for x in (self.shade_low, self.shade_high)
                )

            def scale(top):
                steps = [
                    draw.tag("rect", x=0, y=float(top + 14 + i * 5), width=14, height=5.5, fill=draw.blend(stops, 1 - i / 23))
                    for i in range(24)
                ]
                return "".join(
                    [
                        draw.write(0, top + 4, draw.shorten(title, 130), 11, c["quiet"], "start"),
                        *steps,
                        draw.write(20, top + 23, high, 11, c["ink"], "start"),
                        draw.write(20, top + 134, low, 11, c["ink"], "start"),
                    ]
                )

            return scale, min(130, max(draw.text_width(title), 22 + max(draw.text_width(low), draw.text_width(high))))
        if self.color is None:
            return None, 0
        title = self._heading_of(self.color)

        def names(top):
            out = [draw.write(0, top + 4, draw.shorten(title, 140), 11, c["quiet"], "start")]
            for i, g in enumerate(self.groups):
                at = top + 22 + i * 18
                if self.type in ("bars", "histogram", "box_plot"):
                    key = draw.tag("rect", x=0, y=float(at - 5), width=10, height=10, rx=2, fill=g["fill"])
                elif self.type == "line":
                    key = draw.tag("path", d=f"M0 {at}h12", stroke=g["fill"], stroke_width=2.5)
                else:
                    key = draw.tag("path", d=draw.symbols([5], [at], 4.5, g["shape"] if self.radius >= 3 else 0), fill=g["fill"])
                more = {"data_rows": g["rows"], "data_tip": f"{g['label']}\nClick to select its rows"} if self.selection else {}
                hold = draw.tag("rect", x=-4, y=float(at - 9), width=150, height=18, fill="transparent", **more)
                out += [key, draw.write(17, at + 4, draw.shorten(g["label"], 125), 11, c["ink"], "start", pointer_events="none"), hold]
            return "".join(out)

        return names, min(142, max([draw.text_width(title)] + [17 + draw.text_width(g["label"]) for g in self.groups]))

    # ------------------------------------------------------------ what the window needs

    def for_window(self):
        """The picture, and all the window needs to answer the pointer and draw its buttons."""
        svg, total = self.picture(), sum(len(at) for _, _, at in self.spots)
        spots = {"x": [], "y": [], "row": []}
        if total <= MOST_POINTS_TO_FIND:
            for px, py, at in self.spots:
                spots["x"] += np.round(px, 1).tolist()
                spots["y"] += np.round(py, 1).tolist()
                spots["row"] += at.tolist()
        axes = {}
        for key, side in (("x", self.x), ("y", self.y)):
            ranged = side.measured and side.kind != "count" and not (self.type in ("bars", "line") and side is self.tall)
            axes[key] = {
                "kind": "groups" if side.kind == "groups" else "range" if ranged else "none",
                "name": fx.quote_name(side.name) if side.name else "",
                "low": side.low,
                "high": side.high,
                "levels": side.levels,
                "date": side.date,
                "down": key == "y" and side.kind != "groups",
            }
        return {
            "svg": svg,
            "graph_type": self.type,
            "problems": self.problems,
            "notes": self.notes,
            "details": self.details,
            "spots": spots,
            "frames": self.frames,
            "axes": axes,
            "stackable": self.stackable,
            "stacked": self.stacked,
            "bin_width": self.bin_width if self.type == "histogram" else None,
            "uses_statistic": self.type == "line" or self.type == "bars" and not self.counting,
        }
