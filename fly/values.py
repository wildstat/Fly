"""Reading, storing and showing single values.

A column holds one of three types of value, each stored in one NumPy array:

    number   float64          missing is NaN
    text     object (str)     missing is None
    date     datetime64[s]    missing is NaT

Whatever the type, "missing" is a single idea to the user, and is always
given and returned as None.
"""

import datetime as dt
import math
import re

import numpy as np

from .errors import StatError, UnclearNumber

TYPES = ("number", "text", "date")
DECIMAL_MARKS = ("auto", ".", ",")
MISSING_WORDS = ("", "NA", "N/A", "NaN", "nan", "NULL", "null", ".")

_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
_GROUPED = re.compile(r"[+-]?[1-9]\d{0,2}(,\d{3})+(\.\d*)?")
_SWAP = str.maketrans(",.", ".,")
_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?Z?)?")
_SLASH = re.compile(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})(?: (\d{1,2}):(\d{2})(?::(\d{2}))?)?")


def empty(type, n):
    """An array of n missing values."""
    if type == "number":
        return np.full(n, np.nan)
    if type == "date":
        return np.full(n, np.datetime64("NaT", "s"), dtype="datetime64[s]")
    return np.full(n, None, dtype=object)


def is_missing(data):
    """True where an array holds a missing value."""
    if data.dtype == object:
        return np.equal(data, None).astype(bool)
    return np.isnat(data) if data.dtype.kind == "M" else np.isnan(data)


def parse_number(text, decimal_mark="."):
    """Read text as a number, or return None if it is not one. The other mark can group thousands."""
    text = text.strip()
    if decimal_mark == ",":
        text = text.translate(_SWAP)
    if _NUMBER.fullmatch(text):
        value = float(text)
    elif _GROUPED.fullmatch(text):
        value = float(text.replace(",", ""))
    else:
        return None
    return value if math.isfinite(value) else None


def parse_date(text, day_first=False):
    """Read text as a date, or return None if it is not one."""
    text = text.strip()
    m = _ISO.fullmatch(text)
    if m:
        year, month, day = m.group(1, 2, 3)
    else:
        m = _SLASH.fullmatch(text)
        if not m:
            return None
        first, second, year = m.group(1, 2, 3)
        month, day = (second, first) if day_first else (first, second)
    h, mi, s = (int(g or 0) for g in m.group(4, 5, 6))
    try:
        return np.datetime64(dt.datetime(int(year), int(month), int(day), h, mi, s), "s")
    except ValueError:
        return None


def to_stored(value, type, decimal_mark="."):
    """Convert one value given by the user to what a column of this type stores.

    Raises StatError if the value cannot be read as that type.
    """
    if isinstance(value, np.generic) and not isinstance(value, np.datetime64):
        value = value.item()
    if value is None or value == "" or (isinstance(value, float) and not math.isfinite(value)):
        return empty(type, 1)[0]
    if isinstance(value, np.datetime64) and np.isnat(value):
        return empty(type, 1)[0]
    if type == "text":
        return show(value)
    if isinstance(value, str) and value.strip() in MISSING_WORDS:
        return empty(type, 1)[0]
    if type == "number":
        if isinstance(value, (bool, int, float)):
            return float(value)
        result = parse_number(value, decimal_mark) if isinstance(value, str) else None
        if result is None:
            raise StatError(f'"{show(value)}" is not a number.')
        return result
    if isinstance(value, str):
        result = parse_date(value)
    elif isinstance(value, np.datetime64):
        result = value.astype("datetime64[s]")
    elif isinstance(value, dt.datetime):
        if value.tzinfo is not None:
            value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
        result = np.datetime64(value, "s")
    elif isinstance(value, dt.date):
        result = np.datetime64(value).astype("datetime64[s]")
    else:
        result = None
    if result is None:
        raise StatError(f'"{show(value)}" is not a date. Write dates as year-month-day, such as 2026-01-31.')
    return result


def to_array(values, type, decimal_mark="."):
    """Convert a list of user values to a stored array."""
    if type == "number" and isinstance(values, np.ndarray) and values.dtype.kind in "fiub":
        out = values.astype(float)
        out[~np.isfinite(out)] = np.nan
        return out
    values = list(values)
    out = empty(type, len(values))
    for i, value in enumerate(values):
        try:
            out[i] = to_stored(value, type, decimal_mark)
        except StatError as e:
            raise StatError(f"Row {i + 1}: {e}") from None
    return out


def to_python(value):
    """Convert one stored value to plain Python: float, str, datetime, or None."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, np.datetime64):
        return None if np.isnat(value) else value.astype("datetime64[s]").item()
    value = float(value)
    return None if math.isnan(value) else value


def show(value, decimals=None):
    """Write one value as text. Missing is empty text."""
    if isinstance(value, np.generic):
        value = to_python(value) if not isinstance(value, np.bool_) else bool(value)
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        midnight = (value.hour, value.minute, value.second) == (0, 0, 0)
        return value.strftime("%Y-%m-%d") if midnight else value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if decimals is not None:
            return f"{value + 0.0:.{decimals}f}"
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return str(value)


def show_all(data, decimals=None):
    """Write every value of a stored array as text."""
    return [show(v, decimals) for v in data.tolist()] if data.dtype != object else [v or "" for v in data]


def possible_marks(texts):
    """The decimal marks with which every one of these texts is a number. Empty if no mark appears in them."""
    present = [t for t in texts if t is not None]
    if not any("," in t or "." in t for t in present):
        return ""
    return "".join(m for m in ".," if all(parse_number(t, m) is not None for t in present))


def choose_marks(columns, semicolons=False):
    """Decide the decimal mark of each column of texts that belong together, such as those of one file.

    1,5 can only be a decimal comma and 1,234.5 can only be a decimal point, but 1,234 could be either. A column
    that could be either follows the other columns. If they don't settle it, its mark is None.
    semicolons says that semicolons divide the columns, as is usual where decimal commas are.
    """
    possible = [possible_marks(c) for c in columns]
    settled = {p for p in possible if len(p) == 1}
    marks = []
    for cells, p in zip(columns, possible):
        if len(p) < 2:
            marks.append(p or ".")
        elif len(settled) == 1:
            marks.append(next(iter(settled)))
        elif semicolons or any("," in c for c in cells if c):
            marks.append(None)
        else:
            marks.append(".")  # 1.234 without semicolons is an ordinary decimal
    return marks


def readings(text):
    """What a number is with each decimal mark, written out."""
    return {m: show(parse_number(text, m)) for m in ".,"}


def unclear(texts):
    """The first of these texts that is one number with a decimal point and another with a decimal comma, or None."""
    for t in texts:
        if t is not None and ("," in t or "." in t) and len(possible_marks([t])) == 2:
            return t.strip()
    return None


def number_texts(values):
    """The values that are text to be read as numbers, with None for the others, such as missing ones."""
    return [x if isinstance(x, str) and x.strip() not in MISSING_WORDS else None for x in values]


def is_number(text):
    """Is this text a number with either decimal mark?"""
    return any(parse_number(text, m) is not None for m in ".,")


def number_alone(text):
    """Read text as a number without other values to go by. Returns its value, or None, and whether it could be read two ways.

    1.234 is read as Fly writes it, with a decimal point.
    """
    point, comma = (parse_number(text, m) for m in ".,")
    if "," in text and point is not None and comma is not None:
        return None, True
    return comma if point is None else point, False


def one_mark(texts, decimal_mark, rows=False):
    """The decimal mark of texts that are all to be numbers. Raises StatError if they aren't, or it isn't clear."""
    mark = choose_marks([texts])[0] if decimal_mark == "auto" else decimal_mark
    check_numbers(texts, mark, rows)
    return mark


def mark_for_some(texts, decimal_mark):
    """The decimal mark of texts that may not all be numbers. Raises UnclearNumber if a number could be read two ways."""
    if decimal_mark != "auto":
        return decimal_mark
    numbers = [t if t is not None and is_number(t) else None for t in texts]
    text, mark = unclear(numbers), choose_marks([numbers])[0]
    if text and (mark is None or not possible_marks(numbers)):  # nothing settles it, or the others disagree
        raise UnclearNumber(text, readings(text))
    return mark


def check_numbers(texts, decimal_mark, rows=False):
    """Raise StatError, blaming the value at fault, unless every text is a number with this decimal mark.

    rows says that the error should name the row too.
    """
    if decimal_mark is None:
        text = unclear(texts)
        raise UnclearNumber(text, readings(text))
    bad = [(f"Row {i + 1}: " if rows else "", t) for i, t in enumerate(texts)
           if t is not None and parse_number(t, decimal_mark) is None]
    for row, t in bad:
        if not is_number(t):
            raise StatError(f'{row}"{t}" is not a number.')
    if bad:
        row, t = bad[0]
        raise StatError(f'{row}"{t}" is not a number with "{decimal_mark}" as the decimal mark.')


def guess(texts, decimal_mark="."):
    """Decide the type of a list of text values (None = missing) and convert them.

    With no decimal mark (None), the values stay text.

    Returns (type, array, note). The note explains any decision the user may
    want to check, and is None when there was nothing to decide.
    """
    present = [t for t in texts if t is not None]
    if not present:
        return "number", empty("number", len(texts)), None
    if decimal_mark is None:
        return "text", _text(texts), None
    numbers = [None if t is None else parse_number(t, decimal_mark) for t in texts]
    if all(x is not None for x, t in zip(numbers, texts) if t is not None):
        stripped = [t.strip().lstrip("+-") for t in present]
        if any(len(t) > 1 and t[0] == "0" and t.isdigit() for t in stripped):
            return "text", _text(texts), "kept as text because some values start with 0, like a code"
        if any(t.isdigit() and len(t) > 15 for t in stripped):
            return "text", _text(texts), "kept as text because the numbers are too long to store exactly"
        data = np.array([np.nan if x is None else x for x in numbers], dtype=float)
        return "number", data, None
    if all(parse_date(t) is not None or parse_date(t, True) is not None for t in present):
        month_first = all(parse_date(t) is not None for t in present)
        day_first = all(parse_date(t, True) is not None for t in present)
        if month_first or day_first:
            use_day_first = not month_first
            data = empty("date", len(texts))
            for i, t in enumerate(texts):
                if t is not None:
                    data[i] = parse_date(t, use_day_first)
            same = all(parse_date(t) == parse_date(t, True) for t in present)
            note = None if same else (
                "read as day/month/year" if use_day_first else
                "read as month/day/year" + (", but day/month/year is also possible" if day_first else ""))
            return "date", data, note
    return "text", _text(texts), None


def _text(texts):
    out = empty("text", len(texts))
    out[:] = texts
    return out
