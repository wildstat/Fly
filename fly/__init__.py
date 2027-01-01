"""Fly: simple, consistent statistical analysis.

This is the Python face of Fly. Tables have the same commands here as in the
Fly window and the Fly language.

    import fly
    penguins = fly.open("penguins.csv")
    penguins.select_rows("body_mass_g > 4000")
"""

import builtins as _builtins
from pathlib import Path as _Path

from . import language as _language
from .errors import StatError
from .graph import Graph
from .report import Report
from .table import Table
from .values import MISSING_WORDS as _MISSING_WORDS
from .workspace import Workspace

__version__ = "0.17.0"
__all__ = ["open", "list_sheets", "table", "run", "sample", "report", "StatError", "Graph", "Report", "Table", "Workspace"]


def open(path, name=None, header=True, missing=_MISSING_WORDS, decimal_mark="auto", sheet=None, first_row="auto"):
    """Open a .flytable, .xlsx, .xlsm, .csv, .tsv or .txt file as a table."""
    settings = path, name, header, missing, decimal_mark, sheet, first_row
    out = _language.open_file(*settings)
    out._record(f"{out.variable} = {_language._open_code(*settings)}")
    return out


def list_sheets(path):
    """The names of the sheets in an Excel file."""
    from . import files
    return files.sheets(path)[0]


def table(name, columns=None):
    """Make a table from a dictionary of column names and lists of values."""
    out = _language.make_table(name, columns)
    out._record(f"{out.variable} = {out.origin}")
    return out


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
