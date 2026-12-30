# Fly

Statistical analysis software that is simple to use and consistent to program.

You can work in a window, in a terminal, with scripts, or from other software. All four run the same commands on
the same kind of data table, so anything you can do in one you can do in the others.

It has the data table (opening and saving data, editing it, formulas, choosing and excluding rows, summaries, and
reshaping and joining tables) and GraphIt, for making graphs. One variable and two variable analysis come next.

## Install

Fly needs Python 3.10 or later. On a Mac, open Terminal in this folder and run:

```
python3 -m venv ~/fly-environment
~/fly-environment/bin/pip install .
~/fly-environment/bin/fly
```

The last line opens the window in your web browser. Fly runs entirely on your computer; it doesn't use the internet.
On Windows, use `py` for `python3`, and `Scripts` for `bin`. Fly's only other requirement, NumPy, is installed with it.

## Use

| To | Run |
| --- | --- |
| Open the window | `fly` or `fly data.csv` |
| Type commands one at a time | `fly terminal data.csv` |
| Run a script | `fly run report.fly` |
| Let other software use Fly | `fly api` |

## Learn

- [Data tables](docs/data-tables.md): the ideas, and how to work with them in the window
- [Graphs](docs/graphs.md): making graphs in GraphIt and in scripts
- [The Fly language](docs/language.md): scripts and formulas
- [Terminal and batch](docs/terminal-and-batch.md)
- [Using Fly from other software](docs/api.md): the web API and Python
- [Reference](docs/reference.md): every command and function
- [How Fly is built](docs/development.md): for people changing Fly, with the reasons for its main decisions

The sample data are measurements of 344 penguins from the
[palmerpenguins](https://github.com/allisonhorst/palmerpenguins) package, which are in the public domain (CC0).
