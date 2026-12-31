# Fly

Statistical analysis software that is simple to use and consistent to program.

You can work in a window, in a terminal, with scripts, or from other software. All four run the same commands on
the same kind of data table, so anything you can do in one you can do in the others.

It has the data table (opening and saving data, editing it, formulas, choosing and excluding rows, summaries, and
reshaping and joining tables), GraphIt, for making graphs, one variable and two variable analysis, with reports that can be saved, and an LLM panel, for saying in plain words what you want done.

## Install

Fly needs Python 3.10 or later. On a Mac, open Terminal in this folder and run:

```
python3 -m venv ~/fly-environment
~/fly-environment/bin/pip install .
~/fly-environment/bin/fly
```

The last line opens the window in your web browser. Fly runs entirely on your computer. It uses the internet only
if you ask an LLM to do something.
On Windows, use `py` for `python3`, and `Scripts` for `bin`. NumPy, and what is needed to
talk to an LLM and keep its key safe, are installed with it.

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
- [Analysis](docs/analysis.md): one variable and two variable analysis, and how the results are worked out
- [Reports](docs/reports.md): saving results as Markdown or a web page, and making the same report again and again
- [The Fly language](docs/language.md): scripts and formulas
- [Using an LLM](docs/llm.md): telling Claude what to do, and what it can see
- [Terminal and batch](docs/terminal-and-batch.md)
- [Using Fly from other software](docs/api.md): the web API and Python
- [Reference](docs/reference.md): every command and function
- [How Fly is built](docs/development.md): for people changing Fly, with the reasons for its main decisions

The sample data are measurements of 344 penguins from the
[palmerpenguins](https://github.com/allisonhorst/palmerpenguins) package, which are in the public domain (CC0).

## License

Copyright 2026 Sam Gardner.

Fly is licensed under the [Apache License 2.0](LICENSE). You can use, change and share it, including in commercial
products, if you keep the license and copyright notices. It comes with no warranty.
