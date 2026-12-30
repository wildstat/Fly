# How Fly is built

## Principles

- Everything is obvious. Controls are always on screen. There is one way to do each thing.
- Simplicity comes before variety.
- Whatever the window can do, a script can do.
- Names say what a thing is.
- Everything is tested and documented.

## Parts

```
window (fly/gui)  other programs     terminal  batch  Python
        \          /                      \      |      /
        web API (server.py)         language (language.py)
                    \                     /
                     commands (table.py, commands.py)
                                  |
     columns (column.py)  formulas (formula.py)  statistics (stats.py)  files (files.py)
```

`Table` is the only thing that changes data, and it changes only through methods marked `@command`. The mark gives each
command its help, its undo, its line in the script, and its address in the API. So to add a command, write one method with a
docstring, add a button to `fly/gui/app.js`, add tests, and run `python tools/write_reference.py`. Tests fail if the
button, the description of a setting or the reference is forgotten.

Columns never change in place. An edit makes a new column, so undo only has to remember the old ones, and a command that
fails can always be taken back. Undo keeps 100 steps, or fewer if they need more than 300 MB.

## Decisions

| Decision | Reason |
| --- | --- |
| Python and NumPy underneath | Fast enough for millions of rows, tested numerics, and runs the same on macOS, Windows and Linux |
| The window is a web page served from your own computer | One window for every system, with nothing more to install |
| Fly's own language | It can be consistent throughout, and it can only do what Fly does, so scripts from others are safer to run |
| Formulas in `{ }` and names in quotes | A name always means the same thing, and you can see which parts are about columns |
| One missing value for every type | R and Python each have several, which behave differently |
| Rows count from 1 | The first row in the window is row 1 |
| Rows can be selected or excluded, and nothing else | JMP also has hidden and labelled rows. Two states cover most needs |

## Limits

- Everything is held in memory. A table of a million rows works; tens of millions may not.
- Fly can't yet open Excel, JMP, SAS or SPSS files. Save them as `.csv` first.
- Dates have no time zone, and times are kept to the second.
- The program has to be installed with Python. A Mac app that opens with a double click is still to be made.

## Tests

```
pip install -e ".[test]"
python -m playwright install chromium
python -m pytest
python -m ruff check .
```

The tests compare statistics with published R results and with Python's own `statistics` module. They make random changes to
tables and check that the recorded script gives the same tables again. They work the window in a real browser, and they run
the examples in these documents. GitHub runs them all on macOS, Windows and Linux.
