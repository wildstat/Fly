"""Small tools for drawing: colors, text sizes, axis ticks and SVG. Nothing here knows about tables."""

import datetime as dt
import math
import re
from html import escape

import numpy as np

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"

# The groups take these colors in this order, which keeps neighbours apart for people who are color blind.
COLORS = {
    False: {"surface": "#ffffff", "ink": "#191919", "quiet": "#666666", "grid": "#e7e7e7", "axis": "#c2c2c2", "other": "#8a8a8a",
            "groups": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
            "amounts": ["#84b9f3", "#0e3d7e"], "counts": ["#cce3fd", "#338ced", "#0e3d7e"]},
    True: {"surface": "#1f232b", "ink": "#efefef", "quiet": "#a3adbd", "grid": "#303640", "axis": "#4a5260", "other": "#8f8f8f",
           "groups": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
           "amounts": ["#1757ac", "#cce3fd"], "counts": ["#0e3d7e", "#338ced", "#cce3fd"]},
}
# Each group also has its own shape, as (x, y) corners for a point of size 1. None is a circle.
SHAPES = [None,
          [(-.9, -.9), (.9, -.9), (.9, .9), (-.9, .9)],
          [(0, -1.2), (1.1, .8), (-1.1, .8)],
          [(0, -1.3), (1.3, 0), (0, 1.3), (-1.3, 0)],
          [(0, 1.2), (1.1, -.8), (-1.1, -.8)],
          [(-.4, -1.2), (.4, -1.2), (.4, -.4), (1.2, -.4), (1.2, .4), (.4, .4), (.4, 1.2), (-.4, 1.2), (-.4, .4), (-1.2, .4),
           (-1.2, -.4), (-.4, -.4)],
          [(-1.1, -.6), (0, -1.2), (1.1, -.6), (1.1, .6), (0, 1.2), (-1.1, .6)],
          [(-1.1, -.5), (-.5, -1.1), (0, -.6), (.5, -1.1), (1.1, -.5), (.6, 0), (1.1, .5), (.5, 1.1), (0, .6), (-.5, 1.1), (-1.1, .5),
           (-.6, 0)]]


# And its own dashes, for lines whose color shows something else. None is a line without breaks.
DASHES = [None, "7 4", "2 3", "10 3 2 3", "14 5", "5 2 1 2 1 2", "1 5", "16 3 4 3"]


def blend(stops, share):
    """The color part of the way along some colors, from 0 to 1."""
    at = min(max(share, 0), 1) * (len(stops) - 1)
    i = min(int(at), len(stops) - 2)
    a, b = (([int(c[k:k + 2], 16) for k in (1, 3, 5)]) for c in stops[i:i + 2])
    return "#" + "".join(f"{round(p + (q - p) * (at - i)):02x}" for p, q in zip(a, b))


# ---------------------------------------------------------------- text

def text_width(text, size=11):
    """About how wide some text will be. The font isn't known, so this errs on the wide side."""
    wide = sum(.33 if c in " .,;:'|!ijltfI()[]-" else .92 if c in "mwMW@%" else 1.05 if ord(c) > 0x2E80 else
               .72 if c.isupper() else .59 for c in text)
    return wide * size


def shorten(text, room, size=11):
    """Cut text to fit."""
    if text_width(text, size) <= room:
        return text
    while text and text_width(text + "…", size) > room:
        text = text[:-1]
    return text.rstrip() + "…"


def show_number(x):
    """A number the way it is written beside a graph: six figures, with commas from 10,000."""
    if x == 0:
        return "0"
    if not 1e-4 <= abs(x) < 1e9:
        return f"{x:.6g}"
    out = f"{x:.{max(0, 5 - math.floor(math.log10(abs(x))))}f}"
    out = out.rstrip("0").rstrip(".") if "." in out else out
    return f"{float(out):,.{len(out.partition('.')[2])}f}" if abs(x) >= 10_000 else out


# ---------------------------------------------------------------- ticks

def round_step(rough):
    """The 1, 2 or 5 followed by zeros that is at least this big."""
    power = 10.0 ** math.floor(math.log10(rough))
    return next(float(f"{m * power:.6g}") for m in (1, 2, 5, 10) if m * power >= rough * (1 - 1e-9))


def multiples(step, low, high):
    """The multiples of a step from low to high, written exactly as someone would type them."""
    places = max(0, -math.floor(math.log10(step)) + 6)
    first, last = math.ceil(low / step - 1e-9), math.floor(high / step + 1e-9)
    return [round(i * step, places) + 0.0 for i in range(first, last + 1)]


def number_ticks(low, high, most):
    """Round numbers between two limits, at most this many, as (place, text)."""
    step = round_step((high - low) / max(most, 1))
    while len(places := multiples(step, low, high)) > max(most, 1):
        step = round_step(step * 1.5)
    big = max(abs(low), abs(high))
    if big >= 1e9 or big < 1e-3:
        return [(x, f"{x:.6g}") for x in places]
    decimals = max(0, -math.floor(math.log10(step) + 1e-9))
    return [(x, f"{x:,.{decimals}f}" if big >= 10_000 else f"{x:.{decimals}f}") for x in places]


def log_ticks(low, high, most):
    """Round numbers between two limits above 0, at most this many, for a log scale, as (place, text)."""
    first, last = math.floor(math.log10(low)), math.ceil(math.log10(high))

    def found(digits, step=1):
        places = [float(f"{d}e{p}") for p in range(first, last + 1) if p % step == 0 for d in digits]
        return [x for x in places if low * (1 - 1e-9) <= x <= high * (1 + 1e-9)]

    if len(found((1, 2, 5))) < 3:  # too short a range for anything but evenly spaced numbers
        return number_ticks(low, high, most)
    choices = [((1, 2, 5), 1), ((1, 3), 1), *(((1,), step) for step in range(1, last - first + 2))]
    places = next((x for x in (found(*c) for c in choices) if len(x) <= max(most, 1)), [])
    return [(x, show_number(x)) for x in places]


def date_ticks(low, high, most):
    """Dates between two limits, as (day, text). Dates are counted in days from 1970."""
    first, last = (np.datetime64(round(x * 86400), "s") for x in (low, high))
    for unit, steps in (("s", (1, 5, 15, 30, 60, 300, 900, 1800, 3600, 10800, 21600, 43200)), ("D", (1, 2, 7, 14)), ("M", (1, 3, 6)),
                        ("Y", (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000))):
        a, b = first.astype(f"datetime64[{unit}]").astype(int), last.astype(f"datetime64[{unit}]").astype(int)
        shift = {"D": 3, "Y": 1970}.get(unit, 0)  # weeks start on Monday, and years are multiples in our calendar
        for step in steps:
            if (b - a) / step + 1 > max(most, 1) + 1:
                continue
            found = np.arange(math.ceil((a + shift) / step) * step - shift, b + 1, step).astype(f"datetime64[{unit}]")
            found = found[(found.astype("datetime64[s]") >= first)]
            if len(found) > max(most, 1):
                continue
            places = found.astype("datetime64[s]").astype(np.int64) / 86400
            texts = [str(d) if unit != "s" else str(d)[:16 if step >= 60 else 19].replace("T", " ") for d in found]
            return list(zip(places.tolist(), texts))
    return []


def day_text(day):
    """A date counted in days from 1970, as text."""
    d = dt.datetime(1970, 1, 1) + dt.timedelta(seconds=round(day * 86400))
    return d.isoformat(" ") if d.time() != dt.time() else d.date().isoformat()


# ---------------------------------------------------------------- SVG

def clean(text):
    """Text that is safe to put in SVG."""
    text = escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(text)))
    return text.replace("\n", "&#10;").replace("\r", "&#13;").replace("\t", "&#9;")


def tag(name, content=None, **settings):
    """One SVG element. Settings that are None are left out, and _ stands for -."""
    parts = "".join(f' {k.rstrip("_").replace("_", "-")}="{clean(f"{x:.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else x)}"'
                    for k, x in settings.items() if x is not None)
    return f"<{name}{parts}/>" if content is None else f"<{name}{parts}>{content}</{name}>"


def write(x, y, text, size=11, fill="#191919", anchor="middle", turn=None, bold=False, **more):
    """Some text at a place."""
    return tag("text", clean(text), x=float(x), y=float(y), font_size=size, fill=fill, text_anchor=anchor,
               font_weight=600 if bold else None, transform=f"rotate({turn} {x:.1f} {y:.1f})" if turn else None, **more)


def path(xs, ys, closed=False):
    """The path through some points."""
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in zip(xs, ys)) + ("Z" if closed else "")


def symbols(xs, ys, radius, shape):
    """One path that draws the same shape at many places."""
    if SHAPES[shape] is None:
        r = radius
        return "".join(f"M{x - r:.1f} {y:.1f}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0" for x, y in zip(xs, ys))
    corners = [(a * radius, b * radius) for a, b in SHAPES[shape]]
    a0, b0 = corners[0]
    rest = "".join(f"l{a - p:.1f} {b - q:.1f}" for (p, q), (a, b) in zip(corners, corners[1:])) + "z"
    return "".join(f"M{x + a0:.1f} {y + b0:.1f}{rest}" for x, y in zip(xs, ys))
