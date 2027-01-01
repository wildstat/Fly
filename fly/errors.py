"""The one error type users see. Every message says what went wrong in plain words."""

import difflib


class StatError(ValueError):
    """A request that cannot be carried out. The table is left unchanged."""


class UnclearNumber(StatError):
    """A number that could be read two ways. readings gives its value with each decimal mark."""

    def __init__(self, text, readings):
        super().__init__(f'"{text}" could be {readings["."]} or {readings[","]}. Choose a point or a comma as the decimal mark.')
        self.unclear = {"text": text, "readings": readings}


def suggest(word, choices):
    """Return ' Did you mean ...?' for the closest choice, or an empty string."""
    lowered = {str(c).lower(): str(c) for c in choices}
    match = difflib.get_close_matches(str(word).lower(), list(lowered), n=1, cutoff=0.6)
    return f' Did you mean "{lowered[match[0]]}"?' if match else ""


def choose(value, choices, what):
    """Return value if it is one of the choices, otherwise raise a helpful error."""
    if value in choices:
        return value
    listed = ", ".join(f'"{c}"' for c in choices)
    raise StatError(f'"{value}" is not a valid {what}. Choose one of: {listed}.')
