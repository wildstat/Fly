"""How commands work.

Every change to a table is a command: a method of Table marked with @command.
The window, the terminal, scripts and the web API all run these same methods,
so anything one of them can do, the others can do too.

A command either finishes completely or leaves the table exactly as it was.
Each one is recorded as a line of code that repeats it, and can be undone.
"""

import datetime as dt
import functools
import inspect
import math
import re

import numpy as np

from . import values as v
from .errors import StatError, suggest

COMMANDS = {}


class Command:
    """A command's name, group, parameters and help, as used by the docs and the API."""

    def __init__(self, function, group, kind):
        self.name = function.__name__
        self.group = group
        self.function = function
        self.kind = kind  # "change", "new table", "query" or "other"
        self.signature = inspect.signature(function)
        text = inspect.getdoc(function) or ""
        self.summary = text.split("\n\n")[0].replace("\n", " ")
        self.details, notes = [], {}
        for block in text.split("\n\n")[1:]:
            found = re.findall(r"^(\w+): (.+(?:\n +.+)*)", block, re.M)
            if found and all(name in self.signature.parameters for name, _ in found):
                notes.update({name: re.sub(r"\s+", " ", note) for name, note in found})
            else:
                self.details.append(block)
        self.parameters = [
            {"name": p.name, "required": p.default is p.empty,
             "default": None if p.default is p.empty else p.default,
             "description": notes.get(p.name, "")}
            for p in list(self.signature.parameters.values())[1:]]

    def describe(self):
        return {"name": self.name, "group": self.group, "kind": self.kind, "summary": self.summary,
                "details": "\n\n".join(self.details), "parameters": self.parameters}


def bind(function, name, args, kwargs, skip_self=True):
    """Match arguments to parameters, explaining mistakes in plain words."""
    signature = inspect.signature(function)
    names = list(signature.parameters)[1 if skip_self else 0:]
    for key in kwargs:
        if key not in names:
            raise StatError(f'{name} has no setting called "{key}".{suggest(key, names)} '
                            f'It has: {", ".join(names) or "none"}.')
    try:
        return signature.bind(*args, **kwargs)
    except TypeError as e:
        raise StatError(f"{name}: {e}. Its settings are: {', '.join(names) or 'none'}.") from None


def command(group, kind="change"):
    """Mark a Table method as a command."""

    def mark(function):
        COMMANDS[function.__name__] = info = Command(function, group, kind)

        first = next((p["name"] for p in info.parameters), None)

        @functools.wraps(function)
        def run(self, *args, **kwargs):
            bound = bind(function, info.name, (self, *args), kwargs)
            given = {k: x for k, x in list(bound.arguments.items())[1:]
                     if not _usual(x, info.signature.parameters[k].default)}
            if self._running:
                return function(*bound.args, **bound.kwargs)
            before, self._running, noted = self._state, True, len(self.notes)
            try:
                result = function(*bound.args, **bound.kwargs)
                text = arguments(given, first)
            except BaseException:
                self._state = before
                del self.notes[noted:]
                raise
            finally:
                self._running = False
            line = f"{self.variable}.{info.name}({text})"
            if hasattr(result, "origin") and result is not self:
                result.origin = line
            if kind == "change":
                self._finish_change(info.name, given, before, line)
                return self
            if kind == "new table":
                self._adopt(result)
            elif kind == "other" and info.name not in ("undo", "redo"):
                self._record(line)
            return result
        run.command = info
        return run
    return mark


def _usual(value, default):
    """Is a setting the same as leaving it out?"""
    if isinstance(value, (list, tuple)) and isinstance(default, tuple):
        return list(value) == list(default)
    return value is default or type(value) is type(default) and isinstance(value, (str, int, float, bool)) and value == default


def arguments(given, first):
    """Write the settings of a command as Fly code. The first is given by position when it can be."""
    out = []
    for i, (name, value) in enumerate(given.items()):
        text = code(value, name)
        plain = i == 0 and name == first
        out.append(text if plain else f"{name}: {text}")
    return ", ".join(out)


def code(value, setting=None):
    """Write a value as Fly code. The setting says when text is really a formula."""
    from . import formula as fx
    if isinstance(value, str) and (setting == "formula" or setting == "rows" and fx.is_condition(value)):
        from .language import read_alone
        text = fx.for_script(value.strip())
        return f"({text})" if read_alone(text, setting) else text
    if hasattr(value, "variable"):
        return value.variable
    if isinstance(value, dict):
        return "{" + (", ".join(f"{code(k)}: {code(x)}" for k, x in value.items()) or ":") + "}"
    if isinstance(value, np.ndarray) and value.dtype == bool:
        value = np.flatnonzero(value) + 1
    if isinstance(value, (list, tuple, set, range, np.ndarray)):
        return "{" + ", ".join(code(x) for x in value) + "}"
    if isinstance(value, (np.datetime64, dt.date)):
        text = v.show(value)
        return f'date("{text}")' if text else "missing"
    if isinstance(value, np.generic):
        value = value.item()
    if value is None or isinstance(value, float) and not math.isfinite(value):
        return "missing"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return fx.quote_text(value)
    return repr(int(value)) if isinstance(value, float) and value.is_integer() and abs(value) < 1e15 else repr(value)


def variable_name(name):
    """Turn a table name into a name that can be used in a script."""
    from .language import KEYWORDS
    out = re.sub(r"\W+", "_", name.strip().lower()).strip("_") or "table"
    if out[0].isdigit() or out[0] == "_":
        out = "t" + out
    return out + "_table" if out in KEYWORDS else out
