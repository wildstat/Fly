"""Graphs. A graph is a table and some settings; it is drawn afresh from the table each time it is needed.

A Drawing holds one Plot, or one for each pair of columns when they are to be drawn separately. The plots
of a drawing know nothing of each other: each has its own axes.

A plot is drawn in two steps. First the data become marks (rectangles, lines, points) in the units of the
data. Then, once every mark is known, the axes are chosen and the marks are written as SVG.

Two things can set a row apart. Its group (a pair of columns, and a level of overlay) decides which line, bar
or box it belongs to. Its color decides only how that is colored.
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
from .png import USUAL_DOTS, png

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
SCALES = ("linear", "log")
LIMITS = ("x_min", "x_max", "y_min", "y_max")
MOST_GROUPS, MOST_PANELS = 200, 12
MOST_OVERLAYS, MOST_TOGETHER, MOST_SEPARATE = 100, 8, 36  # groups of overlay, pairs of columns in one graph, separate graphs
FILLED = ("bars", "histogram", "box_plot")  # types drawn with rectangles, which have no shape or dashes to tell them apart
MOST_POINTS_TO_FIND = 50_000
BARS_NEED_0 = "Bars start at 0, so the limits of the {} axis must leave room for it."
STILL_USED = {  # what is worked out from rows that the limits leave out of sight
    "line_of_fit": " The line is still fitted to them.",
    "smooth_curve": " The curve is still fitted to them.",
    "box_plot": " The boxes still count them.",
}
LEFT_OUT = {  # what is worked out without the rows that a log scale can't show
    "line_of_fit": " The line is fitted without them.",
    "smooth_curve": " The curve is fitted without them.",
    "box_plot": " The boxes are worked out without them.",
}


def day_numbers(data):
    """Dates as days from 1970, with missing as NaN."""
    return np.where(np.isnat(data), np.nan, data.astype("datetime64[s]").astype(np.int64) / 86400)


def literal(value, type):
    """A value as it is written in a condition."""
    return v.show(value) if type == "number" else fx.quote_text(v.show(value))


def both(*conditions):
    """Join conditions, any of which may be empty."""
    return " and ".join(c for c in conditions if c)


def names_of(setting):
    """The columns in a setting that takes one, several or none, as a list."""
    return [] if setting is None else list(setting) if isinstance(setting, (list, tuple)) else [setting]


def how_many(n):
    return f"{n:,} row{'' if n == 1 else 's'}"


class Graph:
    """A graph of a table. Make one with table.graph(...). It follows its table when the data change."""

    def __init__(self, table, settings):
        self.table, self.settings, self.origin = table, settings, None
        self.added, self.side = None, None  # what an analysis draws on the graph and beside it. See Added
        self.type = Drawing(self).type  # finds any mistake in the settings now

    @property
    def code(self):
        """The line of Fly code that makes this graph."""
        return self.origin

    def save(self, path, dots_per_inch=None):
        """Save the graph as a picture, replacing any file already there.

        path: Where to save. The name must end in .png, which nearly every program can show, or in .svg, which stays
            sharp at any size and which web browsers and most word processors can show.
        dots_per_inch: How finely a .png picture is drawn, from 50 to 1200. Left out, it is 300, which suits print. An inch
            is 96 of the graph's width, so a graph 800 wide then has 2,500 dots across. A .svg picture has no dots.
        """
        ending = str(path).lower()[-4:] if isinstance(path, (str, Path)) else ""
        if ending not in (".png", ".svg"):
            raise StatError("Graphs are saved as .png or .svg pictures, so the file name must end in .png or .svg.")
        if ending == ".svg" and dots_per_inch is not None:
            raise StatError("A .svg picture has no dots, so leave dots_per_inch out, or save a .png.")
        picture = self.svg().encode("utf-8") if ending == ".svg" else self.png(USUAL_DOTS if dots_per_inch is None else dots_per_inch)
        try:
            Path(path).expanduser().write_bytes(picture)
        except OSError as e:
            raise StatError(f'Can\'t save "{path}": {e.strerror}.') from None
        dots = "" if dots_per_inch is None else f", dots_per_inch: {v.show(dots_per_inch)}"
        self.table._record(f"{self.origin}.save({fx.quote_text(str(path))}{dots})")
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

    def png(self, dots_per_inch=USUAL_DOTS):
        """The picture, as the bytes of a PNG file."""
        return png(self.svg(), self.settings["width"], self.settings["height"], dots_per_inch)

    def describe(self):
        """The picture and the facts about it, for other programs."""
        d = Drawing(self)
        return {"svg": d.picture(), "code": self.origin, "graph_type": d.type, "notes": d.notes, "details": d.details}

    _repr_svg_ = svg

    def __repr__(self):
        d = Drawing(self)
        d.picture()
        places = ("x", "y", "overlay", "color", "panels_across", "panels_down")
        named = [f"{k.replace('_', ' ')} {' and '.join(names_of(self.settings[k]))}" for k in places if self.settings[k]]
        return "\n".join([f"Graph of {self.table.name}: {d.type.replace('_', ' ')}, {', '.join(named)}", *d.details, *d.notes])


GRAPH_COMMANDS = {name: Command(getattr(Graph, name), "Graphs", "other") for name in ("save", "show")}


class Added:
    """Curves that an analysis has fitted, to be drawn on a graph or on a panel beside it.

    kinds names the kinds of curve, such as "Normal", which the legend explains. draw is given the plot once its axes are
    known, and gives a list of lines: {"panel": 0, "group": 0, "kind": 0, "x": ..., "y": ..., "text": ""}. A line has the
    color of its group if there are groups, and dashes for its kind. Otherwise its color shows its kind.
    """

    def __init__(self, title, kinds, draw, wide=0):
        self.title, self.kinds, self.draw, self.wide = title, kinds, draw, wide

    def look(self, plot, group, kind):
        """The color and dashes of a line."""
        if group is None:
            return plot.colors["groups"][1:][kind % 7], kind // 7
        return plot.groups[group]["fill"], kind % 8

    def legend(self, plot, grouped):
        """A part of the legend, as Plot.legend gives them."""
        def names(top):
            out = [draw.write(0, top + 4, self.title, 11, plot.colors["quiet"], "start")]
            for i, name in enumerate(self.kinds):
                at, (fill, dash) = top + 22 + i * 18, self.look(plot, None, i)
                if grouped:
                    fill, dash = plot.colors["quiet"], i % 8
                out += [draw.tag("path", d=f"M0 {at}h24", stroke=fill, stroke_width=2, stroke_dasharray=draw.DASHES[dash]),
                        draw.write(28, at + 4, name, 11, plot.colors["ink"], "start")]
            return "".join(out)
        return "added", names, max(draw.text_width(self.title), *(28 + draw.text_width(k) for k in self.kinds)), 22 + 18 * len(self.kinds)


class Side:
    """What one axis shows. Places are numbers: the value itself, days for a date, or 0, 1, 2... for groups."""

    def __init__(self, axis, columns):
        self.axis, self.columns = axis, columns
        self.name = ", ".join(c.name for c in columns)
        kinds = {"groups" if c.measure != "continuous" else "date" if c.type == "date" else "amount" for c in columns}
        if len(columns) > 1 and (len(kinds) > 1 or "groups" in kinds):
            raise StatError(
                f"{self.name} can't share the {axis} axis of one graph. Only continuous columns can, and not dates with numbers. "
                "Take one off, or draw a graph for each (separate: true)."
            )
        self.kind = kinds.pop() if kinds else "empty"
        self.date = self.kind == "date"
        self.levels, self.texts, self.places = [], [], None
        self.low, self.high = math.inf, -math.inf
        self.whole = False  # every value is a whole number
        self.zero = False  # bars stand on 0, so there is no gap beside it
        self.title, self.ticks = "", []
        self.log = False
        self.limits = (None, None)  # the smallest and largest value to show, where they were given

    def limit(self, low, high, scale):
        """Take the limits and the scale that were asked for."""
        axis = self.axis
        choose(scale, SCALES, "scale for an axis")
        if scale == "log" and self.kind != "amount":
            what = {"empty": "nothing", "date": "dates", "groups": "groups"}[self.kind]
            raise StatError(f"A log scale needs a continuous column of numbers, and the {axis} axis has {what}. Make it linear.")
        self.log = scale == "log"
        if low is None and high is None:
            return
        if self.kind == "groups":
            raise StatError(f"Limits need a continuous column, and the {axis} axis has groups. Take its limits away.")
        found = []
        for name, value in ((f"{axis}_min", low), (f"{axis}_max", high)):
            if value is not None and self.date:
                try:
                    value = float(day_numbers(np.array([v.to_stored(value, "date")]))[0])
                except StatError as e:
                    raise StatError(f"{name}: {e}") from None
                if math.isnan(value):
                    value = None
            elif value is not None:
                if isinstance(value, (bool, str)) or not isinstance(value, (int, float, np.number)) or not math.isfinite(value):
                    raise StatError(f"{name} must be a number, such as 10 or 2.5.")
                value = float(value)
                if self.log and value <= 0:
                    raise StatError(f"{name} must be above 0, because a log scale can't show zero and negative values.")
            found.append(value)
        low, high = self.limits = tuple(found)
        if low is not None and high is not None and low >= high:
            raise StatError(f"{axis}_min must be below {axis}_max.")
        if self.kind == "empty" and not self.holds_0:  # only the count of bars can be there
            raise StatError(BARS_NEED_0.format(axis))

    @property
    def holds_0(self):
        """Whether the limits leave room for 0, where bars start."""
        low, high = self.limits
        return (low is None or low <= 0) and (high is None or high > 0)

    @property
    def limited(self):
        return self.limits != (None, None)

    def units(self, places):
        """Places as they are spaced on the axis: their logarithms on a log scale."""
        return np.log10(places) if self.log else np.asarray(places)

    def values(self, units):
        """The places that some units stand for."""
        return 10.0 ** np.asarray(units) if self.log else units

    def within_limits(self, places):
        return (places >= self.low) & (places <= self.high) if self.limited else np.ones(len(places), bool)

    def finish(self):
        """Settle where the axis starts and ends, once everything on it is known. Returns whether limits cut something off."""
        reached = self.low, self.high
        if not self.measured:
            return False
        if not math.isfinite(self.low):
            raise StatError(f"Nothing is above 0 on the {self.axis} axis, so it can't have a log scale.")
        low, high = (float(x) for x in self.units(reached))
        if low == high:
            low, high = (low - 0.5, high + 0.5) if self.kind != "count" else (0, 1)
        gap = (high - low) * 0.04
        self.low = float(self.values(low if self.zero and low == 0 else low - gap))
        self.high = float(self.values(high if self.zero and high == 0 else high + gap))
        smallest, largest = self.limits
        self.low = self.low if smallest is None else smallest
        self.high = self.high if largest is None else largest
        if self.low >= self.high:
            given, where, at = ("min", "below", self.low) if self.limits[1] is None else ("max", "above", self.high)
            raise StatError(f"{self.axis}_{given} is {self.text(at)}, and everything on the {self.axis} axis is {where} that.")
        return self.limited and (reached[0] < self.low or reached[1] > self.high)

    @property
    def measured(self):
        return self.kind in ("amount", "date", "count")

    @property
    def heading(self):
        return ", ".join(heading(c) for c in self.columns)

    def text(self, place):
        return draw.day_text(place) if self.date else draw.show_number(place)

    def within(self, low, high, name):
        """The condition for a range that includes its start but not its end."""
        name = fx.quote_name(name)
        low, high = (fx.quote_text(draw.day_text(x)) if self.date else v.show(float(x)) for x in (low, high))
        return f"{name} >= {low} and {name} < {high}"


def heading(column):
    return f"{column.name} ({column.units})" if column.units else column.name


def label(column, level):
    return v.show(level, column.decimals if column.type == "number" else None)


class Plot:
    """One graph: the columns that share its axes, its marks and its picture."""

    def __init__(self, table, settings, x, y, selection=False, dark=False, number=0):
        self.table, self.settings, self.number = table, settings, number
        self.selection, self.dark, self.colors = selection, dark, draw.COLORS[dark]
        self.notes, self.details = [], []
        self.added = None
        s = settings
        self.x, self.y = Side("x", x), Side("y", y)
        self.x.limit(s["x_min"], s["x_max"], s["x_scale"])
        self.y.limit(s["y_min"], s["y_max"], s["y_scale"])
        self.pairs = [(a, b) for b in y or [None] for a in x or [None]]
        if len(self.pairs) > MOST_TOGETHER:
            raise StatError(
                f"One graph can show {MOST_TOGETHER} pairs of columns, and these make {len(self.pairs)}. "
                "Choose fewer, or draw a graph for each (separate: true)."
            )
        self.overlay, self.color, self.across, self.down = (
            None if s[k] is None else table.column(s[k]) for k in ("overlay", "color", "panels_across", "panels_down")
        )
        self.colored = self.color is not None and self.color is not self.overlay  # color shows something of its own
        self.amounts = self.color is not None and self.colored and self.color.measure == "continuous"
        self.problems = self._problems()
        choose(s["graph_type"], ("auto", *GRAPH_TYPES), "graph type")
        self.type = self._suited() if s["graph_type"] == "auto" else s["graph_type"]
        if self.problems[self.type]:
            raise StatError(self.problems[self.type])
        choose(s["statistic"], STATISTICS, "statistic for a graph")
        for side in (self.x, self.y):
            if side.kind == "empty" and side.limited and self.type not in ("bars", "histogram"):
                raise StatError(f"The {side.axis} axis has nothing on it, so it has no limits. Take its limits away.")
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

    @property
    def name(self):
        return " by ".join(t for t in (self.y.name, self.x.name) if t)

    def _problems(self):
        """Why each type of graph can't be drawn from these columns. Empty if it can."""
        x, y = self.x, self.y
        kinds = (x.kind, y.kind)
        out = dict.fromkeys(GRAPH_TYPES, "")
        if y.kind != "amount" or x.kind not in ("amount", "date"):
            out["line_of_fit"] = out["smooth_curve"] = "This needs a continuous column for x and a continuous column of numbers for y."
        if y.kind != "amount" or x.kind == "empty":
            out["line"] = "A line needs a column for x and a continuous column of numbers for y."
        if kinds.count("groups") != 1 or "date" in kinds:
            out["bars"] = "Bars need one column of groups, and nothing or a continuous column of numbers for the other axis."
        else:
            tall = x if y.kind == "groups" else y
            if tall.log:
                out["bars"] = f"Bars start at 0, which a log scale can't show. Choose a linear scale for the {tall.axis} axis."
            elif not tall.holds_0:
                out["bars"] = BARS_NEED_0.format(tall.axis)
        if kinds.count("amount") != 1 or "date" in kinds:
            out["box_plot"] = "A box plot needs one continuous column of numbers, and nothing or a column of groups for the other axis."
        if "empty" not in kinds or "groups" in kinds:
            out["histogram"] = "A histogram needs one continuous column, on x or y, and nothing on the other."
        if "empty" in kinds:
            out["heatmap"] = "A heatmap needs a column for x and a column for y."
        elif len(self.pairs) > 1:
            out["heatmap"] = "A heatmap shows one column on each axis. Draw a graph for each instead (separate: true)."
        elif self.color is not None:
            out["heatmap"] = "A heatmap uses color to show counts, so take the color column away first."
        elif self.overlay is not None:
            out["heatmap"] = "A heatmap can't show groups on top of each other, so take the overlay column away, or use it for panels."
        return out

    def log_problem(self, side):
        """Why an axis can't have a log scale. Empty if it can."""
        if side.kind != "amount":
            return f"A log scale needs a continuous column of numbers on the {side.axis} axis."
        if self.type == "bars":
            return "Bars start at 0, which a log scale can't show."
        return ""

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
        """List what is drawn: every row, once for each pair of columns that it has values for."""
        included = ~self.table._state.excluded
        rows, pair = [], []
        for i, columns in enumerate(self.pairs):
            used = [c for c in (*columns, self.across, self.down) if c is not None]
            keep = np.flatnonzero(included & ~np.any([c.missing() for c in used], axis=0))
            left_out = int(included.sum()) - len(keep)
            if left_out:
                lead = f"{self._pair_name(i)}: " if len(self.pairs) > 1 else ""
                self.notes.append(f"{lead}{left_out:,} row{' is' if left_out == 1 else 's are'} left out because of a missing value.")
            keep = self._above_0(columns, keep, f"{self._pair_name(i)}: " if len(self.pairs) > 1 else "")
            rows.append(keep)
            pair.append(np.full(len(keep), i))
        self.rows, self.pair = np.concatenate(rows), np.concatenate(pair)
        if not len(self.rows):
            why = "is excluded or has a missing value"
            if self.x.log or self.y.log:
                why = "is excluded, has a missing value, or is zero or negative, which a log scale can't show"
            raise StatError(f"There are no rows to draw. Every row {why}.")
        for which, side in enumerate((self.x, self.y)):
            self._place(side, which)
        self.picked = self.table._state.selected[self.rows] if self.selection else np.zeros(len(self.rows), bool)
        self.fading = bool(self.picked.any())
        self._group()
        self._tint()
        self.panels = []
        for row, down, below in self._panel_groups(self.down, "panels_down"):
            for col, across, beside in self._panel_groups(self.across, "panels_across"):
                self.panels.append({"row": row, "col": col, "hit": down & across, "rows": both(beside, below), "marks": []})

    def _above_0(self, columns, keep, lead):
        """The rows that a log scale can show, with a note about the others. The values that a line averages all count."""
        sides = [(c, side) for c, side in zip(columns, (self.x, self.y)) if side.log and not (self.type == "line" and side is self.y)]
        low = {c.name: c.data[keep] <= 0 for c, _ in sides}
        names = [name for name, hit in low.items() if hit.any()]
        if not names:
            return keep
        out = np.any(list(low.values()), axis=0)
        n = int(out.sum())
        self.notes.append(
            f"{lead}{n:,} row{' is' if n == 1 else 's are'} left out because {' or '.join(names)} is zero or negative, "
            f"which a log scale can't show.{LEFT_OUT.get(self.type, '')}"
        )
        return keep[~out]

    def _pair_name(self, i):
        """What tells one pair of columns from the others: the column that differs, or both."""
        x, y = self.pairs[i]
        shown = [c.name for c, side in ((y, self.y), (x, self.x)) if len(side.columns) > 1]
        return " by ".join(shown)

    def _place(self, side, which):
        if side.kind == "groups":
            c = side.columns[0]
            levels, codes = c.codes()
            used, side.places = np.unique(codes[self.rows], return_inverse=True)
            if len(used) > MOST_GROUPS:
                hint = " Treat it as continuous instead." if c.type != "text" else ""
                raise StatError(f'"{c.name}" has {len(used):,} groups, and an axis can show {MOST_GROUPS}.{hint}')
            side.levels = [literal(levels[i], c.type) for i in used]
            side.texts = [label(c, levels[i]) for i in used]
            side.low, side.high = -0.5, len(used) - 0.5
        elif side.kind == "empty":
            side.places = np.zeros(len(self.rows))
            side.low, side.high = -0.5, 0.5
        else:
            places = []
            for i, columns in enumerate(self.pairs):
                data = columns[which].data
                places.append((day_numbers(data) if side.date else data)[self.rows[self.pair == i]])
            side.places = np.concatenate(places)
        side.places = side.places.astype(float)
        side.whole = side.kind == "amount" and bool(np.all(side.places == np.floor(side.places)))

    def _levels(self, column):
        """The groups of a column that has a look for each: which one each row is in, and what each is called.

        Looks belong to a value, so they stay the same when rows are excluded. The first eight have looks of
        their own. If there are more, the first seven do.
        """
        levels, codes = column.codes()
        codes = codes[self.rows]
        name, named = fx.quote_name(column.name), len(levels) if len(levels) <= 8 else 7
        used, spot = np.unique(np.where(codes < 0, len(levels), codes), return_inverse=True)
        found = []
        for k in used:
            if k == len(levels):
                found.append(
                    {"label": "missing", "look": 7, "fill": self.colors["other"], "kind": "missing", "rows": f"is_missing({name})"}
                )
            else:
                one = {"label": label(column, levels[k]), "rows": f"{name} = {literal(levels[k], column.type)}"}
                look = (int(k), self.colors["groups"][k], "named") if k < named else (0, self.colors["other"], "other")
                found.append(one | dict(zip(("look", "fill", "kind"), look)))
        rest = None
        if len(levels) > named:
            listed = ", ".join(literal(x, column.type) for x in levels[:named])
            rest = {
                "label": f"{len(levels) - named} others",
                "look": 0,
                "fill": self.colors["other"],
                "kind": "other",
                "total": len(levels),
            }
            rest["rows"] = f"{name} not in {{{listed}}}"
        return found, spot, rest

    @staticmethod
    def _entries(found, rest):
        """The lines of a legend: the groups with looks of their own, then the others as one, then the missing."""
        kinds = {k: [x for x in found if x["kind"] == k] for k in ("named", "other", "missing")}
        return kinds["named"] + ([rest] if kinds["other"] else []) + kinds["missing"]

    def _group(self):
        """Find the group of every row: its pair of columns together with its level of overlay."""
        many = len(self.pairs) > 1
        first = self.colors["groups"][0]
        if self.added:  # paler, so that the curves stand out
            first = draw.blend([first, self.colors["surface"]], 0.5)
        series = [{"label": self._pair_name(i), "look": i, "fill": self.colors["groups"][i], "rows": ""} for i in range(len(self.pairs))]
        levels, spot, rest = [{"label": "", "look": 0, "fill": first, "rows": ""}], np.zeros(len(self.rows), int), None
        if self.overlay is not None:
            levels, spot, rest = self._levels(self.overlay)
            if len(levels) > MOST_OVERLAYS:
                raise StatError(f'"{self.overlay.name}" has {len(levels):,} groups, and overlay can show {MOST_OVERLAYS}.')
        used, self.group = np.unique(self.pair * len(levels) + spot, return_inverse=True)
        # Colors go to the column on color. Without one they go to the pairs of columns, and then to the overlay.
        # Whatever has no colors of its own is told apart by shapes and dashes.
        by_level = not many or self.color is not None and not self.colored
        self.groups = []
        for at, k in enumerate(used):
            pair, level = divmod(int(k), len(levels))
            a, b = (levels[level], series[pair]) if by_level else (series[pair], levels[level])
            alone = not many or self.overlay is None  # one thing to show, so its shapes can follow its colors
            self.groups.append(
                {
                    "pair": pair,
                    "level": level,
                    "slot": pair if self._on_base(self.overlay) else at,
                    "label": levels[level]["label"],
                    "pair_label": series[pair]["label"] if many else "",
                    "fill": a["fill"],
                    "shape": a["look"] if alone else b["look"],
                    "dash": 0 if alone else b["look"],
                    "rows": levels[level]["rows"],
                }
            )
        if self.colored and len(self.groups) > 1:
            for at, g in enumerate(self.groups):
                g["shape"] = g["dash"] = (
                    g["pair"] if many and self.overlay is None else levels[g["level"]]["look"] if not many else at
                ) % 8
        self.keys = []  # what the legend explains, as (what tells the groups apart, title, lines)
        entries = self._entries(levels, rest) if self.overlay is not None else []
        if self.colored:
            if many and self.overlay is not None:
                named = [{"label": f"{g['pair_label']}, {g['label']}", "look": g["shape"], "rows": g["rows"]} for g in self.groups]
                self.keys.append(("shape", f"Columns, {self.overlay.name}", named))
            elif many or entries:
                self.keys.append(("shape", heading(self.overlay) if entries else "Columns", entries or series))
        else:
            if entries:
                self.keys.append(("color" if by_level else "shape", heading(self.overlay), entries))
            if many:
                self.keys.insert(1 if by_level else 0, ("shape" if by_level else "color", "Columns", series))
        if rest and any(x["kind"] == "other" for x in levels):
            self.notes.append(
                f'"{self.overlay.name}" has {rest["total"]} groups. The first 7 have looks of their own, and the others share one.'
            )

    def _on_base(self, column):
        """Whether a column is also the one that bars or boxes stand on."""
        return column is not None and any(column is side.columns[0] for side in (self.x, self.y) if side.kind == "groups")

    def _tint(self):
        """Find the color of every row, when color shows a column of its own."""
        self.tints, self.tint, self.shades, self.mixed = [], None, None, False
        if not self.colored:
            return
        if not self.amounts:
            found, spot, rest = self._levels(self.color)
            self.tints = self._entries(found, rest)
            place = {"named": 0, "other": sum(x["kind"] == "named" for x in found), "missing": len(self.tints) - 1}
            self.tint = np.array([i if x["kind"] == "named" else place[x["kind"]] for i, x in enumerate(found)])[spot]
            self.keys.insert(0, ("color", heading(self.color), self.tints))
            if any(x["kind"] == "other" for x in found):
                self.notes.append(f'Color shows the first 7 of the {rest["total"]} groups in "{self.color.name}". The others are gray.')
            return
        data = (day_numbers(self.color.data) if self.color.type == "date" else self.color.data).astype(float)
        known = data[~self.table._state.excluded & ~np.isnan(data)]  # not only the rows drawn, so separate graphs agree
        if not len(known):
            raise StatError(f'"{self.color.name}" has no values to color by.')
        self.shade_low, self.shade_high = float(known.min()), float(known.max())
        self.shades = (data[self.rows] - self.shade_low) / ((self.shade_high - self.shade_low) or 1)

    def _color_of(self, group, at, line=False):
        """The color of a line, bar or box that stands for some rows, and what its color says."""
        if not self.colored:
            return group["fill"], []
        neutral = self.colors["ink" if line else "other"]
        if self.amounts:
            known = self.shades[at]
            known = known[~np.isnan(known)]
            if not len(known) or line and len(self.groups) == 1:
                return neutral, []
            share = float(known.mean())
            value = self.shade_low + share * (self.shade_high - self.shade_low)
            said = draw.day_text(value) if self.color.type == "date" else draw.show_number(value)
            return draw.blend(self.colors["amounts"], share), [f"mean of {self.color.name}: {said}"]
        tint = self.tint[at]
        if (tint == tint[0]).all():
            one = self.tints[tint[0]]
            return one["fill"], [] if one["label"] == group["label"] else [one["label"]]
        self.mixed = True
        return neutral, []

    def _pieces(self, hit):
        """The rows of a bar that shows counts, split by color so that each color gets its share of the bar."""
        if self.tint is None:
            yield hit, None
            return
        for k, one in enumerate(self.tints):
            some = hit & (self.tint == k)
            if some.any():
                yield some, one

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
        # groups that are also the places on the axis have nothing to stand side by side with
        self.beside = 1 if self.stacked else len({g["slot"] for g in self.groups})
        getattr(self, f"_build_{self.type}")()
        if self.added:
            for line in self.added.draw(self):
                fill, dash = self.added.look(self, line["group"], line["kind"])
                self._reach(self.x, line["x"])
                self._reach(self.y, line["y"])
                self.panels[line["panel"]]["marks"].append(
                    {"shape": "line", "x": line["x"], "y": line["y"], "stroke": fill, "dash": dash, "text": line.get("text")}
                )
        if self.mixed:
            what = {"bars": "bar", "box_plot": "box", "histogram": "bar"}.get(self.type, "line")
            shown = "gray" if self.type in FILLED else "black or white"
            advice = f' Put "{self.color.name}" on overlay as well to split it.' if self.overlay is None else ""
            self.notes.append(f"A {what} whose rows have different colors is {shown}.{advice}")
        cut = [side for side in (self.x, self.y) if side.finish()]
        beyond = np.zeros(len(self.rows), bool)
        for side in cut:
            if self.type in ("bars", "line", "histogram") and side is self.tall:  # it shows what was worked out from the rows
                self.notes.append(f"The limits of the {side.axis} axis cut off part of the {'line' if self.type == 'line' else 'bars'}.")
            else:
                beyond |= ~side.within_limits(side.places)
        if n := len(np.unique(self.rows[beyond])):
            lead = f"{n:,} row{' is' if n == 1 else 's are'} outside the limits of the axes, and not shown."
            self.notes.append(lead + STILL_USED.get(self.type, ""))

    def _rectangle(self, panel, base, tall, fill, **more):
        """A bar, given its reach along the axis it stands on and the axis it measures."""
        (x0, x1), (y0, y1) = (tall, base) if self.turned else (base, tall)
        panel["marks"].append(
            {
                "shape": "rectangle",
                "x0": x0,
                "x1": x1,
                "y0": y0,
                "y1": y1,
                "fill": fill,
                **more,
            }
        )

    def _slot(self, group, width):
        """Where a group stands beside the others, as (start, end) from the middle of its place."""
        if self.beside == 1:
            return -width / 2, width / 2
        one, at = width / self.beside, group["slot"]
        return -width / 2 + at * one, -width / 2 + (at + 1) * one

    def _name(self, side, group):
        """The column of a group on one axis."""
        column = self.pairs[group["pair"]][side is self.y]
        return column.name if column is not None else ""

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
        """Each group with rows in a panel, and the color and condition of its line."""
        for g, group in enumerate(self.groups):
            hit = panel["hit"] & (self.group == g)
            if hit.any():
                fill, said = self._color_of(group, hit, line=True)
                yield group, hit, fill, said, both(panel["rows"], group["rows"])

    def _where(self, panel, group=None):
        """What sets a mark apart from the others, in words."""
        said = [self.panel_texts["panels_down"][panel["row"]], self.panel_texts["panels_across"][panel["col"]]]
        return [t for t in (*said, *((group["pair_label"], group["label"]) if group else ())) if t]

    def _build_line_of_fit(self):
        self._build_points()
        self._say_if_logs("line")
        for p in self.panels:
            for group, hit, color, colored, rows in self._lines(p):
                x, y = self.x.places[hit], self.y.places[hit]
                x, y = self.x.units(x), self.y.units(y)
                fit, label = stats.line_of_fit(x, y), ", ".join(self._where(p, group | {"pair_label": ""}))
                x_name, y_name = self._name(self.x, group), self._name(self.y, group)
                lead = f"{label}: " if label else ""
                if fit is None:
                    self.notes.append(f"{lead}no line, because it needs two rows with different values of {x_name}.")
                    continue
                at = np.linspace(x.min(), x.max(), 60)
                line = fit["intercept"] + fit["slope"] * at
                places, ends = self.x.values(at), self.y.values(line)
                if fit["band"] is not None:
                    half = fit["band"](at)
                    low, high = self.y.values(line - half), self.y.values(line + half)
                    self._reach(self.y, low, high)
                    p["marks"].append(
                        {
                            "shape": "area",
                            "x": np.concatenate([places, places[::-1]]),
                            "y": np.concatenate([low, high[::-1]]),
                            "fill": color,
                        }
                    )
                number = draw.show_number
                x_name, y_name = (f"log10({n})" if side.log else n for n, side in ((x_name, self.x), (y_name, self.y)))
                if self.x.date:
                    said = f"{y_name} changes by {number(fit['slope'])} for each day of {x_name}"
                else:
                    sign = "-" if fit["slope"] < 0 else "+"
                    said = f"{y_name} = {number(fit['intercept'])} {sign} {number(abs(fit['slope']))} × {x_name}"
                quality = "" if fit["r_squared"] is None else f", R² {fit['r_squared']:.3f}"
                self.details.append(f"{lead}{said}{quality}, {fit['count']:,} rows")
                p["marks"].append(
                    {
                        "shape": "line",
                        "x": places[[0, -1]],
                        "y": ends[[0, -1]],
                        "stroke": color,
                        "dash": group["dash"],
                        "tip": "\n".join([self.details[-1], *colored]),
                        "rows": rows,
                    }
                )

    def _say_if_logs(self, what):
        """A note that a line or curve is fitted to logarithms, if it is."""
        names = [c.name for side in (self.y, self.x) if side.log for c in side.columns]
        if names:
            self.notes.append(f"The {what} is fitted to the logarithms of {' and '.join(names)}, because of the log scale.")

    def _build_smooth_curve(self):
        self._build_points()
        self._say_if_logs("curve")
        for p in self.panels:
            for group, hit, color, colored, rows in self._lines(p):
                x, y, x_name = self.x.places[hit], self.y.places[hit], self._name(self.x, group)
                label = ", ".join(self._where(p, group))
                if x.min() == x.max():
                    self.notes.append(
                        f"{label + ': ' if label else ''}no curve, because it needs two rows with different values of {x_name}."
                    )
                    continue
                x, y = self.x.units(x), self.y.units(y)
                at = np.linspace(x.min(), x.max(), 100)
                curve = self.y.values(stats.smooth_curve(x, y, at))
                at = self.x.values(at)
                self._reach(self.y, curve)
                p["marks"].append(
                    {
                        "shape": "line",
                        "x": at,
                        "y": curve,
                        "stroke": color,
                        "dash": group["dash"],
                        "tip": "\n".join(["Smooth curve", *self._where(p, group), *colored]),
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
        self.y.title = f"{self.settings['statistic']} of {self.y.heading}"
        dropped = 0
        for p in self.panels:
            for group, hit, color, colored, rows in self._lines(p):
                at, codes = np.unique(self.x.places[hit], return_inverse=True)
                values, counts = self._statistic(codes, len(at), self.y, hit), np.bincount(codes)
                if self.y.log and (values <= 0).any():
                    shown = values > 0
                    dropped += int((~shown).sum())
                    at, values, counts = at[shown], values[shown], counts[shown]
                    if not len(at):
                        continue
                if self.x.measured:
                    self._reach(self.x, at)
                self._reach(self.y, values)
                where, x_name = self._where(p, group) + colored, self._name(self.x, group)
                if len(at) > 1:
                    p["marks"].append(
                        {
                            "shape": "line",
                            "x": at,
                            "y": values,
                            "stroke": color,
                            "dash": group["dash"],
                            "tip": "\n".join(where),
                            "rows": rows,
                        }
                    )
                if len(at) <= 60:
                    for a, value, count in zip(at, values, counts):
                        spot = self.x.text(a) if self.x.measured else self.x.texts[int(a)]
                        shown = spot if self.x.measured else self.x.levels[int(a)]
                        shown = fx.quote_text(shown) if self.x.date and self.x.measured else v.show(float(a)) if self.x.measured else shown
                        p["marks"].append(
                            {
                                "shape": "dot",
                                "x": a,
                                "y": value,
                                "fill": color,
                                "look": group["shape"],
                                "rows": both(f"{fx.quote_name(x_name)} = {shown}", rows),
                                "tip": "\n".join(
                                    [
                                        f"{self.settings['statistic']} {draw.show_number(value)}",
                                        f"{x_name}: {spot}",
                                        *where,
                                        how_many(count),
                                    ]
                                ),
                            }
                        )

        if dropped:
            what = f"{self.settings['statistic']}{' is' if dropped == 1 else 's are'}"
            self.notes.append(f"{dropped:,} {what} left out because of being zero or negative, which a log scale can't show.")

    def _build_bars(self):
        base, tall = self.base, self.tall
        tall.zero = True
        self._reach(tall, 0)
        if not self.counting:
            tall.title = f"{self.settings['statistic']} of {tall.heading}"
        n = len(base.levels)
        for p in self.panels:
            piles = {}
            for g, group in enumerate(self.groups):
                hit, name = p["hit"] & (self.group == g), self._name(tall, group)
                if not hit.any():
                    continue
                place = 0 if self.stacked else group["slot"]
                for some, one in self._pieces(hit) if self.counting else [(hit, None)]:
                    at = np.flatnonzero(some)
                    present, codes = np.unique(base.places[at].astype(int), return_inverse=True)
                    counts, chosen = np.bincount(codes), np.bincount(codes, weights=self.picked[at])
                    values = counts.astype(float) if self.counting else self._statistic(codes, len(present), tall, at)
                    members = np.split(at[np.argsort(codes, kind="stable")], np.cumsum(counts)[:-1])
                    for k, count, picked, value, mine in zip(present, counts, chosen, values, members):
                        start = 0.0
                        if self.stacked or self.counting:
                            pile = piles.setdefault((place, value >= 0), np.zeros(n))
                            start = pile[k]
                            pile[k] += value
                        self._reach(tall, start + value)
                        a, b = self._slot(group, 0.8)
                        fill, said = self._color_of(group, mine)
                        tip = [how_many(count) if self.counting else f"{self.settings['statistic']} of {name} {draw.show_number(value)}"]
                        tip += [f"{base.name}: {base.texts[k]}", *self._where(p, group | ({"pair_label": ""} if name else {})), *said]
                        self._rectangle(
                            p,
                            (k + a, k + b),
                            (start, start + value),
                            fill,
                            tip="\n".join(tip + ([] if self.counting else [how_many(count)])),
                            part=picked / count,
                            counted=self.counting,
                            rows=both(
                                f"{fx.quote_name(base.name)} = {base.levels[k]}", p["rows"], group["rows"], one["rows"] if one else ""
                            ),
                        )

    def _bins(self, side, width="auto", most=60):
        """Ranges of equal width with round edges, and the range each row falls in. On a log scale the width is in powers of ten."""
        x = side.units(side.places)
        low, high = float(x.min()), float(x.max())
        if width == "auto":
            q1, q3 = np.quantile(x, [0.25, 0.75])
            rough = 2 * (q3 - q1) / len(x) ** (1 / 3) or (high - low) / 10 or 1
            rough = max(rough, (high - low) / min(most, 50))
            days = (1 / 24, 0.25, 1, 7, 14, 28, 91, 182, 364)
            width = next((d for d in days if d >= rough * 0.99), None) if side.date else None
            width = width or draw.round_step(rough / 1.4)
            if not side.date and not side.log and side.kind == "amount" and width < 1 and np.all(x == np.floor(x)):
                width = 1.0
        if (high - low) / width > 1000:
            raise StatError(f"A bin width of {draw.show_number(width)} would make more than 1,000 bars. Choose a larger one.")
        first = math.floor(low / width + 1e-9)
        places = max(0, 9 - math.floor(math.log10(width)))
        edges = np.array([round(i * width, places) + 0.0 for i in range(first - 1, math.floor(high / width + 1e-9) + 3)])
        if side.log:
            edges = np.array([float(f"{e:.9e}") for e in side.values(edges)])
        spot = np.searchsorted(edges, side.places, side="right") - 1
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
                hit, name = p["hit"] & (self.group == g), self._name(base, group)
                for some, one in self._pieces(hit):
                    at = np.flatnonzero(some)
                    counts, chosen = np.bincount(spots[at], minlength=len(pile)), np.bincount(spots[at], self.picked[at], len(pile))
                    members = np.split(at[np.argsort(spots[at], kind="stable")], np.cumsum(counts)[:-1])
                    for k in np.flatnonzero(counts):
                        fill, said = self._color_of(group, members[k])
                        tip = [how_many(counts[k]), f"{name}: {base.text(edges[k])} up to {base.text(edges[k + 1])}"]
                        self._rectangle(
                            p,
                            (edges[k], edges[k + 1]),
                            (pile[k], pile[k] + counts[k]),
                            fill,
                            tip="\n".join(tip + self._where(p, group | {"pair_label": ""}) + said),
                            part=chosen[k] / counts[k],
                            counted=True,
                            rows=both(base.within(edges[k], edges[k + 1], name), p["rows"], group["rows"], one["rows"] if one else ""),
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
                    a, z = self._slot(group, 0.7)
                    fill, said = self._color_of(group, mine)
                    inset = (z - a) * 0.08
                    a, z = k + a + inset, k + z - inset
                    middle, quarter = (a + z) / 2, (z - a) / 4
                    number, rows = draw.show_number, both(p["rows"], group["rows"])
                    tip = [
                        f"median {number(b['median'])}",
                        f"quartiles {number(b['q1'])} and {number(b['q3'])}",
                        f"lines to {number(b['low'])} and {number(b['high'])}",
                    ]
                    if base.columns:
                        rows = both(f"{fx.quote_name(base.name)} = {base.levels[k]}", rows)
                        tip.append(f"{base.name}: {base.texts[k]}")
                    tip = "\n".join(tip + self._where(p, group) + said + [how_many(b["count"])])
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
                                "stroke": fill,
                                "over": w0 == w1 == b["median"] and (u0, u1) == (a, z),
                            }
                        )
                    self._rectangle(p, (a, z), (b["q1"], b["q3"]), fill, tip=tip, rows=rows, outlined=True)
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
                        [side.within(a, b, side.name) for a, b in zip(edges, edges[1:])],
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
                how_many(count),
                f"{self.x.name}: {x_texts[i]}",
                f"{self.y.name}: {y_texts[j]}",
            ] + self._where(p)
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

    def _title(self, setting, usual):
        given = self.settings[setting]
        return usual if given is None else str(given)

    def _axis_title(self, side):
        return self._title(f"{side.axis}_title", (side.title or side.heading) + (" (log scale)" if side.log else ""))

    def prepare(self):
        """Turn the data into marks. Also finds the notes and details."""
        self.notes, self.details = [], []
        self._prepare()
        self._build()
        self.radius = 4 if len(self.rows) <= 500 else 3 if len(self.rows) <= 5000 else 1.5
        if self.radius < 3 and self.type == "points" and any(k[0] == "shape" for k in self.keys):
            self.notes.append("There are too many points to give each group a shape of its own. Panels can show the groups apart.")

    def contents(self, width, height, sections, whole):
        """The graph as SVG text, for a space that starts at 0, 0. Sets spots (where the points are) and frames (the panels).

        sections: the parts of the legend to draw.
        whole: The title for the whole graph. Empty for none.
        """
        out, c, x, y = [], self.colors, self.x, self.y
        x_title, y_title = self._axis_title(x), self._axis_title(y)
        rows, cols = len(self.panel_texts["panels_down"]), len(self.panel_texts["panels_across"])

        legend, legend_wide = lay_out(sections, height - 24 - (24 if whole else 0))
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
            raise StatError("There is not enough room for this many graphs or panels. Make the picture larger, or use fewer.")

        if whole:
            out.append(draw.write(left, 24, draw.shorten(whole, width - left - 14, 14), 14, c["ink"], "start", bold=True))
        middle = left + (wide * cols + gap * (cols - 1)) / 2
        centre = top + (tall * rows + gap * (rows - 1)) / 2
        if x_title:
            out.append(draw.write(middle, height - 9, draw.shorten(x_title, width - 20, 12), 12, c["quiet"]))
        if y_title:
            out.append(draw.write(18, centre, draw.shorten(y_title, height - 20, 12), 12, c["quiet"], turn=-90))
        if self.across is not None:
            out.append(draw.write(middle, top - 23, draw.shorten(heading(self.across), width - 20, 12), 12, c["quiet"]))
            for i, t in enumerate(self.panel_texts["panels_across"]):
                out.append(draw.write(left + i * (wide + gap) + wide / 2, top - 6, draw.shorten(t, wide), 11, c["ink"], bold=True))
        if self.down is not None:
            edge = left + wide * cols + gap * (cols - 1)
            out.append(draw.write(edge + 30, centre, draw.shorten(heading(self.down), height - 20, 12), 12, c["quiet"], turn=90))
            for i, t in enumerate(self.panel_texts["panels_down"]):
                out.append(
                    draw.write(edge + 10, top + i * (tall + gap) + tall / 2, draw.shorten(t, tall), 11, c["ink"], turn=90, bold=True)
                )

        self.frames, self.spots = [], []
        for p in self.panels:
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
            )
        if legend:
            out.append(draw.tag("g", legend, transform=f"translate({width - legend_wide - 10:.1f} {12 + (24 if whole else 0)})"))
        return "".join(out)

    def _ticks(self, side, most):
        if side.kind == "empty":
            return []
        if side.kind == "groups":
            return list(enumerate(side.texts))
        if side.date:
            return draw.date_ticks(side.low, side.high, most)
        found = (draw.log_ticks if side.log else draw.number_ticks)(side.low, side.high, most)
        return [t for t in found if t[0] == int(t[0])] if side.kind == "count" or side.whole else found

    def _frame(self, out, p, a, b, wide, tall, x_shown, y_shown, x_ticks, y_ticks, slant, band, y_room):
        x, y, c = self.x, self.y, self.colors
        flip = y.kind == "groups"  # the first group goes at the top

        def share_of(side, place):
            low, high = side.units(side.low), side.units(side.high)
            return (side.units(place) - low) / (high - low)

        def across(place):
            return a + share_of(x, place) * wide

        def upward(place):
            share = share_of(y, place)
            return b + (share if flip else 1 - share) * tall

        if x.measured:
            out += [draw.tag("path", d=f"M{across(t):.1f} {b:.1f}v{tall:.1f}", stroke=c["grid"]) for t, _ in x_ticks]
        if y.measured:
            out += [draw.tag("path", d=f"M{a:.1f} {upward(t):.1f}h{wide:.1f}", stroke=c["grid"]) for t, _ in y_ticks]
        marks = sorted(
            p["marks"], key=lambda m: (m["shape"] != "area", m["shape"] == "line" and not self.type == "box_plot", m["shape"] == "dot")
        )
        inside, points, words = [], [], []
        # its place is in its name, because graphs on the same page share their names
        name = f"panel-{self.number}-{len(self.frames)}-" + "-".join(f"{t:.1f}" for t in (a, b, wide, tall)).replace(".", "_")
        # points may hang over the edges, but at a limit everything else stops exactly
        limited = x.limited or y.limited
        edge = f"url(#{name}-limits)" if limited else None
        for px, py, at in p.get("points", []):
            shown = x.within_limits(px) & y.within_limits(py)
            px, py, at = px[shown], py[shown], at[shown]
            points += self._points(across(px), upward(py), at)
            self.spots.append((across(px), upward(py), self.rows[at] + 1))
        under = [m for m in marks if m["shape"] == "rectangle"]
        for m in under:
            bar = self._bar(m, across, upward)
            inside += [draw.tag("g", "".join(bar), clip_path=edge)] if limited else bar
        inside += points
        for m in marks:
            if m["shape"] == "area":
                d = draw.path(across(m["x"]), upward(m["y"]), True)
                inside.append(draw.tag("path", d=d, fill=m["fill"], fill_opacity=0.15, clip_path=edge))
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
                        stroke_linecap="butt" if box or m.get("dash") else "round",
                        stroke_dasharray=draw.DASHES[m.get("dash", 0)],
                        clip_path=edge,
                    )
                )
                if m.get("text"):
                    top = int(np.argmax(m["y"]))
                    around = {"stroke": c["surface"], "stroke_width": 3, "paint_order": "stroke"}
                    words.append(draw.write(across(m["x"][top]), upward(m["y"][top]) + 3, m["text"], 10, m["stroke"], bold=True, **around))
                if self.selection and m.get("tip"):
                    more = {"data_tip": m["tip"], "data_rows": m["rows"], "clip_path": edge}
                    inside.append(draw.tag("path", d=d, fill="none", stroke="transparent", stroke_width=14, **more))
            elif m["shape"] == "dot" and (not limited or x.low <= m["x"] <= x.high and y.low <= m["y"] <= y.high):
                inside.append(
                    draw.tag(
                        "path",
                        d=draw.symbols([float(across(m["x"]))], [float(upward(m["y"]))], 4, m["look"]),
                        fill=m["fill"],
                        stroke=c["surface"],
                        stroke_width=1.5,
                        **self._live(m),
                    )
                )
        out.append(draw.tag("defs", draw.tag("clipPath", draw.tag("rect", x=a - 5, y=b - 5, width=wide + 10, height=tall + 10), id=name)))
        if limited:
            out.append(draw.tag("defs", draw.tag("clipPath", draw.tag("rect", x=a, y=b, width=wide, height=tall), id=f"{name}-limits")))
        out.append(draw.tag("g", "".join(inside + words), clip_path=f"url(#{name})"))
        out.append(draw.tag("path", d=f"M{a:.1f} {b:.1f}v{tall:.1f}h{wide:.1f}", fill="none", stroke=c["axis"]))

        last = -math.inf
        for t, label in x_shown:
            at = float(across(t))
            if at - last < (13 if slant else draw.text_width(label) + 4 if x.log else 0):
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
        self.frames.append({"left": a, "top": b, "width": wide, "height": tall, "rows": p["rows"], "pairs": self._axes()})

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
        shapes = np.array([g["shape"] for g in self.groups])[self.group[at]]
        if self.shades is not None:
            fills = [draw.blend(self.colors["amounts"], k / 15) for k in range(16)] + [self.colors["other"]]
            shares = self.shades[at]
            fill = np.where(np.isnan(shares), 16, np.minimum(np.nan_to_num(shares) * 16, 15)).astype(int)
        elif self.tint is not None:
            fills, fill = [t["fill"] for t in self.tints], self.tint[at]
            if len(self.groups) == 1:
                shapes = np.array([t["look"] for t in self.tints])[fill]
        else:
            fills, fill = [g["fill"] for g in self.groups], self.group[at]
        look = fill * 8 + shapes
        looks = [(look == k, fills[k // 8], int(k % 8)) for k in np.unique(look)]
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

    def legend(self):
        """The parts of the legend, as (what it explains, a function that draws it at a height, width, height)."""
        c = self.colors
        if self.type == "heatmap":
            return [("count", *self._scale("count", c["counts"], "0", draw.show_number(self.most)))]
        found = []
        if self.amounts:
            ends = [draw.day_text(x) if self.color.type == "date" else draw.show_number(x) for x in (self.shade_low, self.shade_high)]
            found.append(("color", *self._scale(heading(self.color), c["amounts"], *ends)))
        for kind, title, lines in self.keys:
            if not (kind == "shape" and self.radius < 3 and self.type == "points"):
                found.append((kind, *self._names(kind, title, lines)))
        if self.added and self.added.kinds:
            found.append(self.added.legend(self, self.overlay is not None))
        return found

    def _scale(self, title, stops, low, high):
        quiet, ink = self.colors["quiet"], self.colors["ink"]

        def scale(top):
            steps = [
                draw.tag("rect", x=0, y=float(top + 14 + i * 5), width=14, height=5.5, fill=draw.blend(stops, 1 - i / 23))
                for i in range(24)
            ]
            return "".join(
                [
                    draw.write(0, top + 4, draw.shorten(title, 130), 11, quiet, "start"),
                    *steps,
                    draw.write(20, top + 23, high, 11, ink, "start"),
                    draw.write(20, top + 134, low, 11, ink, "start"),
                ]
            )

        return scale, min(130, max(draw.text_width(title), 22 + max(draw.text_width(low), draw.text_width(high)))), 146

    def _names(self, kind, title, lines):
        """A list of groups, each with a key that shows its color, or its shape and dashes, or its place."""
        c, filled, by_shape = self.colors, self.type in FILLED, kind == "shape"
        if filled and by_shape:  # rectangles have only their order to tell them apart
            along = self.turned == self.stacked
            title += ", left to right" if along else ", bottom to top" if self.stacked else ", top to bottom"
        room = 28 if by_shape and not filled and self.type != "points" else 17

        def key(i, line, at):
            fill, look = c["quiet"] if by_shape else line["fill"], line["look"] if self.radius >= 3 else 0
            if filled and by_shape:
                return draw.write(5, at + 4, str(i + 1), 11, c["quiet"])
            if filled:
                return draw.tag("rect", x=0, y=float(at - 5), width=10, height=10, rx=2, fill=fill)
            if by_shape and self.type != "points":
                dash = draw.tag("path", d=f"M0 {at}h24", stroke=fill, stroke_width=2, stroke_dasharray=draw.DASHES[line["look"]])
                return dash + (draw.tag("path", d=draw.symbols([12], [at], 4, look), fill=fill) if self.radius >= 3 else "")
            if self.type == "line":
                return draw.tag("path", d=f"M0 {at}h12", stroke=fill, stroke_width=2.5)
            plain = not by_shape and len(self.keys) > 1  # shapes show something else, so the key for a color has none
            return draw.tag("path", d=draw.symbols([5], [at], 4.5, 0 if plain else look), fill=fill)

        def names(top):
            out = [draw.write(0, top + 4, draw.shorten(title, 160), 11, c["quiet"], "start")]
            for i, line in enumerate(lines):
                at = top + 22 + i * 18
                live = self.selection and line["rows"]
                more = {"data_rows": line["rows"], "data_tip": f"{line['label']}\nClick to select its rows"} if live else {}
                hold = draw.tag("rect", x=-4, y=float(at - 9), width=150, height=18, fill="transparent", **more)
                text = draw.write(room, at + 4, draw.shorten(line["label"], 142 - room), 11, c["ink"], "start", pointer_events="none")
                out += [key(i, line, at), text, hold]
            return "".join(out)

        return names, min(160, max([draw.text_width(title)] + [room + draw.text_width(x["label"]) for x in lines])), 22 + 18 * len(lines)

    # ------------------------------------------------------------ what the window needs

    def _axes(self):
        """What each axis shows for each pair of columns, so that a place on the graph can be turned into a condition."""
        found = []
        for columns in self.pairs:
            pair = {}
            for key, side, column in (("x", self.x, columns[0]), ("y", self.y, columns[1])):
                ranged = side.measured and side.kind != "count" and not (self.type in ("bars", "line") and side is self.tall)
                pair[key] = {
                    "kind": "groups" if side.kind == "groups" else "range" if ranged else "none",
                    "name": fx.quote_name(column.name) if column is not None else "",
                    "low": side.low,
                    "high": side.high,
                    "levels": side.levels,
                    "date": side.date,
                    "log": side.log,
                    "all_shown": not side.log and not side.limited,  # so a box over all of it holds every row
                    "down": key == "y" and side.kind != "groups",
                }
            found.append(pair)
        return found


def lay_out(sections, tall):
    """The parts of a legend one below another, starting another column where they don't fit. Returns the SVG and its width."""
    out, left, top, wide = [], 0, 0, 0
    for _, write, width, height in sections:
        if top and top + height > tall:
            left, top, wide = left + wide + 14, 0, 0
        out.append(draw.tag("g", write(top), transform=f"translate({left:.1f} 0)"))
        top, wide = top + height + 10, max(wide, width)
    return "".join(out), left + wide


class Drawing:
    """The picture of a graph: one plot, or one for each pair of columns when they are drawn separately."""

    def __init__(self, graph, selection=False, dark=False):
        table, s = graph.table, graph.settings
        self.settings, self.selection, self.dark = s, selection, dark
        x, y = self._columns(table, "x"), self._columns(table, "y")
        if not x and not y:
            raise StatError("Choose a column for x or y.")
        if both_axes := [c.name for c in x if any(c is d for d in y)]:
            raise StatError(f'x and y must be different columns, and "{both_axes[0]}" is on both.')
        for k in ("overlay", "color", "panels_across", "panels_down"):
            if s[k] is not None and not isinstance(s[k], str):
                raise StatError(f"{k} needs the name of one column.")
        pairs = [(x, y)]
        if s["separate"]:
            pairs = (
                [(a, b) for b in ([d] for d in y) for a in ([c] for c in x)]
                if x and y
                else [([c], []) for c in x] or [([], [c]) for c in y]
            )
            if len(pairs) > MOST_SEPARATE:
                raise StatError(f"There can be {MOST_SEPARATE} separate graphs, and these columns make {len(pairs)}. Choose fewer.")
        if len(pairs) > 1 and any(s[k] is not None for k in LIMITS):
            raise StatError("Separate graphs each choose the limits of their own axes. Take the limits away, or draw one graph.")
        self.across = len(x) if x and y else 0  # graphs in a row: one for each x column, or as many as look well
        self.plots = [Plot(table, s, a, b, selection, dark, i) for i, (a, b) in enumerate(pairs)]
        self.plots[0].added, self.side = graph.added, graph.side
        self.notes, self.details = [], []

    def _columns(self, table, setting):
        names = names_of(self.settings[setting])
        if not all(isinstance(n, str) for n in names):
            raise StatError(f"{setting} needs the name of a column, or a list of names.")
        if twice := next((n for n in names if names.count(n) > 1), None):
            raise StatError(f'{setting} has "{twice}" twice.')
        return [table.column(n) for n in names]

    @property
    def type(self):
        """The type of graph. Separate graphs can each have their own, and then this names them all."""
        return ", ".join(dict.fromkeys(p.type for p in self.plots))

    @property
    def stackable(self):
        return any(p.stackable for p in self.plots)

    def picture(self):
        """The whole graph as SVG text. Also sets notes and details."""
        s, plots = self.settings, self.plots
        width, height, colors = s["width"], s["height"], draw.COLORS[self.dark]
        for p in plots:
            try:
                p.prepare()
            except StatError as e:
                raise StatError(f"{p.name}: {e}") if len(plots) > 1 else e from None
        self._gather()
        out = [draw.tag("rect", x=0, y=0, width=width, height=height, fill=colors["surface"])]
        title = s["title"]
        name = ", ".join(p.name for p in plots) if title is None else str(title)
        if self.side:
            out += self._beside(width, height, name)
        elif len(plots) == 1:
            out.append(plots[0].contents(width, height, plots[0].legend(), name))
        else:
            out += self._several(width, height, "" if title is None else str(title), colors)
        rows = len(np.unique(np.concatenate([p.rows for p in plots])))
        return draw.tag(
            "svg",
            "".join(out),
            xmlns="http://www.w3.org/2000/svg",
            width=width,
            height=height,
            viewBox=f"0 0 {width} {height}",
            font_family=draw.FONT,
            role="img",
            aria_label=f"{self.type.replace('_', ' ')}: {name or ', '.join(p.name for p in plots)}, {rows:,} rows",
        )

    def _beside(self, width, height, name):
        """One plot, and a panel to its right with curves that share its y axis."""
        plot, side = self.plots[0], self.side
        lines = side.draw(plot)
        legend, wide = lay_out(plot.legend() + [side.legend(plot, True)], height - 24)
        room = width - wide - side.wide - 24
        out = [plot.contents(room, height, [], name)]
        frame, y, colors = plot.frames[0], plot.y, plot.colors
        left, top, tall = float(room), frame["top"], frame["height"]
        most, inside = max([float(line["x"].max()) for line in lines], default=1) or 1, []
        for line in lines:
            fill, dash = side.look(plot, line["group"], line["kind"])
            xs, ys = left + line["x"] / most * (side.wide - 10), top + (y.high - line["y"]) / (y.high - y.low) * tall
            inside.append(draw.tag("path", d=draw.path(xs, ys), fill="none", stroke=fill, stroke_width=2,
                                   stroke_linejoin="round", stroke_dasharray=draw.DASHES[dash]))
        return out + [
            *inside,
            draw.tag("path", d=f"M{left:.1f} {top:.1f}v{tall:.1f}h{side.wide:.1f}", fill="none", stroke=colors["axis"]),
            draw.write(left + side.wide / 2, height - 9, "density", 12, colors["quiet"]),
            draw.tag("g", legend, transform=f"translate({width - wide - 10:.1f} 12)"),
        ]

    def _gather(self):
        """The notes and details of every plot. A note that all of them have is given once."""
        plots = self.plots
        self.details = [d for p in plots for d in p.details]  # these name their columns
        shared = [n for n in plots[0].notes if all(n in p.notes for p in plots)]
        self.notes = [f"{p.name}: {n}" for p in plots for n in p.notes if n not in shared] + shared

    def _several(self, width, height, title, colors):
        """Separate graphs in rows, with one legend for the colors and shapes that they have in common."""
        plots, out = self.plots, []
        across = self.across
        if across in (0, 1) or len(plots) == across:  # columns on one axis only, or against one other
            across = math.ceil(math.sqrt(len(plots))) if width >= height else math.floor(math.sqrt(len(plots)))
        down = math.ceil(len(plots) / across)
        parts = [p.legend() for p in plots]
        shared = {}  # the longest of each kind, because a graph may lack some of the groups
        for part in (x for some in parts for x in some if x[0] != "count"):
            if part[0] not in shared or part[3] > shared[part[0]][3]:
                shared[part[0]] = part
        top = 30 if title else 0
        legend, wide = lay_out([shared[k] for k in ("color", "shape") if k in shared], height - top - 24)
        if title:
            out.append(draw.write(12, 24, draw.shorten(title, width - 24, 14), 14, colors["ink"], "start", bold=True))
        if legend:
            out.append(draw.tag("g", legend, transform=f"translate({width - wide - 10:.1f} {top + 12})"))
        w, h = (width - (wide + 20 if legend else 0)) / across, (height - top) / down
        for i, p in enumerate(plots):
            a, b = i % across * w, top + i // across * h
            if min(w, h) < 300:
                p.radius = min(p.radius, 3)
            inside = p.contents(w, h, [x for x in parts[i] if x[0] == "count"], "")  # the axes say what each one is
            out.append(draw.tag("g", inside, transform=f"translate({a:.1f} {b:.1f})"))
            for f in p.frames:
                f["left"], f["top"] = f["left"] + a, f["top"] + b
            p.spots = [(px + a, py + b, at) for px, py, at in p.spots]
        return out

    def for_window(self):
        """The picture, and all the window needs to answer the pointer and draw its buttons."""
        svg, plots = self.picture(), self.plots
        found = [s for p in plots for s in p.spots]
        spots = {"x": [], "y": [], "row": []}
        if sum(len(at) for _, _, at in found) <= MOST_POINTS_TO_FIND:
            for px, py, at in found:
                spots["x"] += np.round(px, 1).tolist()
                spots["y"] += np.round(py, 1).tolist()
                spots["row"] += at.tolist()
        widths = {p.bin_width for p in plots if p.type == "histogram"}
        return {
            "svg": svg,
            "graph_type": self.type,
            "problems": {t: next((p.problems[t] for p in plots if p.problems[t]), "") for t in GRAPH_TYPES},
            "log_problems": {k: next((why for p in plots if (why := p.log_problem(getattr(p, k)))), "") for k in ("x", "y")},
            "notes": self.notes,
            "details": self.details,
            "spots": spots,
            "frames": [f for p in plots for f in p.frames],
            "stackable": self.stackable,
            "stacked": any(p.stacked for p in plots),
            "histogram": bool(widths),
            "bin_width": widths.pop() if len(widths) == 1 else None,
            "uses_statistic": any(p.type == "line" or p.type == "bars" and not p.counting for p in plots),
        }
