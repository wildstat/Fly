"""Fly: simple, consistent statistical analysis.

This is the Python face of Fly. Tables have the same commands here as in the
Fly window and the Fly language.

    import fly
    penguins = fly.open("penguins.csv")
    penguins.select_rows("body_mass_g > 4000")
"""

import builtins as _builtins
import functools as _functools
from pathlib import Path as _Path

from . import designs as _designs
from . import language as _language
from .designs import fractional_factorial_sizes
from .errors import StatError
from .graph import Graph
from .report import Report
from .table import Table
from .values import MISSING_WORDS as _MISSING_WORDS
from .workspace import Workspace

__version__ = "0.18.0"
__all__ = ["open", "table", "run", "sample", "report", "full_factorial_design", "fractional_factorial_design",
           "fractional_factorial_sizes", "response_surface_design", "StatError", "Graph", "Report", "Table", "Workspace"]


def open(path, name=None, header=True, missing=_MISSING_WORDS, decimal_mark="auto"):
    """Open a .flytable, .csv, .tsv or .txt file as a table."""
    settings = path, name, header, missing, decimal_mark
    out = _language.open_file(*settings)
    out._record(f"{out.variable} = {_language._open_code(*settings)}")
    return out


def table(name, columns=None):
    """Make a table from a dictionary of column names and lists of values."""
    out = _language.make_table(name, columns)
    out._record(f"{out.variable} = {out.origin}")
    return out


def _recorded(make):
    """A function that makes a design, whose line is written in the script of the table that it gives."""
    @_functools.wraps(make)
    def made(*args, **kwargs):
        out = make(*args, **kwargs)
        out._record(f"{out.variable} = {out.origin}")
        return out
    return made


full_factorial_design, fractional_factorial_design, response_surface_design = map(_recorded, _designs.DESIGN_FUNCTIONS)


def report(title):
    """Make an empty report, to which text, graphs, tables and analyses can be added."""
    return Report(title)


def run(script, tables=None, write=_builtins.print):
    """Run a script in the Fly language. Returns its variables as a dictionary.

    tables is a dictionary of tables that the script can use, by variable name.
    """
    interpreter = _language.Interpreter(write=write)
    interpreter.variables.update(tables or {})
    interpreter.run(script)
    return {k: x for k, x in interpreter.variables.items() if k != "arguments"}


def sample():
    """The path of the sample data: measurements of 344 penguins (Palmer Station, CC0)."""
    return str(_Path(__file__).parent / "sample" / "penguins.csv")
