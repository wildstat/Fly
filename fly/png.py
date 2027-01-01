"""Turns a picture from SVG into PNG, without a window or a browser."""

import struct
import zlib
from pathlib import Path

from .errors import StatError

USUAL_DOTS, DOTS = 300, (50, 1200)  # dots per inch
MOST_DOTS = 100_000_000  # in one picture. Each takes four bytes while it is drawn
SVG_UNITS = 96  # in an inch
FONTS = Path(__file__).parent / "fonts"  # for a computer that has none of the usual ones. Without a font, text would be left out


def png(svg, width, height, dots_per_inch):
    """A picture as the bytes of a PNG file. It also holds its size in inches, which word processors use."""
    low, high = DOTS
    if isinstance(dots_per_inch, bool) or not isinstance(dots_per_inch, (int, float)) or not low <= dots_per_inch <= high:
        raise StatError(f"The dots per inch must be a number from {low} to {high}.")
    times = dots_per_inch / SVG_UNITS
    if width * height * times**2 > MOST_DOTS:
        raise StatError(
            f"The picture would have {round(width * times):,} by {round(height * times):,} dots, which is too many. "
            "Choose fewer dots per inch, or a smaller width and height."
        )
    import resvg_py

    try:
        made = resvg_py.svg_to_bytes(
            svg_string=svg,
            zoom=times,
            font_data=[(FONTS / f"LiberationSans-{weight}.ttf").read_bytes() for weight in ("Regular", "Bold")],
            sans_serif_family="Liberation Sans",
        )
    except ValueError as e:
        raise StatError(f"The picture can't be made into a PNG: {e}") from None
    return with_size(made, dots_per_inch)


def with_size(data, dots_per_inch):
    """A PNG file with its dots per meter written in it, just after its first part."""
    first = 8 + 12 + 13  # the signature, and the header with its length, name and check
    per_meter = round(dots_per_inch / 0.0254)
    part = b"pHYs" + struct.pack(">IIB", per_meter, per_meter, 1)
    return data[:first] + struct.pack(">I", 9) + part + struct.pack(">I", zlib.crc32(part)) + data[first:]
