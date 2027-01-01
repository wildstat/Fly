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
     LLM (llm.py)  analyses (analysis.py)  reports (report.py)  graphs (graph.py, draw.py)
     designs (designs.py, design_evaluation.py)
     linear models (linear_model.py, model_terms.py)  statistics (stats.py, distributions.py)
     columns (column.py)  formulas (formula.py)  files (files.py)
```

`Table` is the only thing that changes data, and it changes only through methods marked `@command`. The mark gives each
command its help, its undo, its line in the script, and its address in the API. So to add a command, write one method with a
docstring, add a button to `fly/gui`, add tests, and run `python tools/write_reference.py`. Tests fail if the
button, the description of a setting or the reference is forgotten.

Columns never change in place. An edit makes a new column, so undo only has to remember the old ones, and a command that
fails can always be taken back. Undo keeps 100 steps, or fewer if they need more than 300 MB.

## Decisions

| Decision | Reason |
| --- | --- |
| Python and NumPy underneath | Fast enough for millions of rows, tested numerics, and runs the same on macOS, Windows and Linux |
| The window is a web page served from your own computer | One window for every system, with nothing more to install |
| Fly's own language | It can be consistent throughout, and it can only do what Fly does, so scripts from others are safer to run |
| A formula is written plainly in the `rows` and `formula` settings and in `formula(...)`, and nowhere else | Conditions read naturally. In those places a plain name is always a column, and `$` marks a value from the script, so nothing depends on which names happen to exist |
| Lists and maps in `{ }` | `[ ]` picks an item, and stays free for writing matrices |
| One missing value for every type | R and Python each have several, which behave differently |
| Rows count from 1 | The first row in the window is row 1 |
| Rows can be selected or excluded, and nothing else | JMP also has hidden and labelled rows. Two states cover most needs |

## Graphs

`graph.py` turns a table and some settings into marks, then into SVG with the tools in `draw.py`. The window shows the same
picture that is saved, so the two can't differ. For the window only, each mark also carries the condition that selects its
rows. `gui/graph.js` holds the buttons, and turns clicks into `select_rows`.

Rules for GraphIt:

- Columns are chosen with buttons outside the graph. They are never dragged.
- The graph changes only when a button is pressed. Pointing at a choice shows nothing of its result.
- The buttons are the same whatever is chosen. None appears, disappears or is switched off.
- A graph has one type at a time. Separate graphs are independent: their axes are never linked.

Ask the project owner before changing any of these, or before adding a charting library. `tests/test_window.py` checks them.

## Analyses and reports

`report.py` knows how to hold and write results, and nothing about statistics. An `OutputTable` has a title, columns and exact
values. Each `OutputColumn` has a name for programs, a heading for people, and a format that decides how its values are
shown. A `Report` is a list of headings, words, output tables and pictures. It can write itself as text, Markdown and HTML,
and as data for the API. The window shows the same HTML that is saved.

`analysis.py` holds the analyses. The functions that do the arithmetic, such as `compare_means`, take arrays and give words and
output tables, so they can be tested without a table of data. To add an analysis, write such a function, call it from a
command in the group "Analyses" that gives a `Report`, and add it to `ANALYSES` in `gui/analysis.js`.

| Decision | Reason |
| --- | --- |
| The measures of the columns decide the analysis | There is nothing to look up or choose between |
| `fitting.py` (distributions) and `curves.py` (curves and contours) fit many samples or plain arrays, and know nothing of reports | The arithmetic can be tested alone, and p values by simulation are quick |
| What was fitted is drawn by an `Added`, which an analysis puts on a graph | GraphIt stays simple, and the graphs of a report still look like it |
| Overlay does the whole analysis again for each group, and puts the tables together (`Overlay.each`) | Every analysis gets it without any code of its own |
| Intervals are always 95% | One setting fewer, and the usual choice |
| Variances may differ unless you say otherwise | Welch's tests are right either way, and lose little when the variances are equal |
| `model_terms.py` holds the terms of a linear model, its matrix and the least squares, and knows nothing of tables or reports | Designed experiments need the same terms. A design has no response yet, so the matrix can be made without one |
| A linear model never drops a column that is made from others. Effects without a single answer stay empty | A program that drops one picks which effect gets the credit, and the reader may not notice |
| Type III tests, with groups that add up to 0 and continuous columns centered in squares and interactions | Each test can be said in one line, doesn't depend on the order of the terms, and agrees with the t test of the same term |
| Interactions are lists of pairs in a script, not a formula | Column names can hold any sign, and `[ ]` stays free |
| Every pair of groups is compared with allowance for the number of pairs | Leaving that out finds too many differences |
| A report keeps what it held, but a graph follows its table | A result that changed by itself could not be relied on. The script says if a line would now give other results |
| The distributions are worked out in Fly itself | SciPy is many times the size of Fly. The tests compare them with published values |
| Graphs in a report can't be clicked | They are pictures. **Open in GraphIt** gives one that can |

The rules for GraphIt also hold here: columns are chosen with buttons that never change, and the report changes only when a
button is pressed or a setting is written.

## Experimental designs

`designs.py` makes the runs of a design and gives a data table. `design_evaluation.py` looks at the factor columns of any table and gives
a report. `design_record.py` holds what a table remembers about its design, and follows its columns when they are renamed or deleted.

| Decision | Reason |
| --- | --- |
| One function for each type of design, and one for both response surfaces | Each has only the settings that it uses. Central composite and Box-Behnken answer the same question with the same settings |
| Factors are written as a map of settings, like the columns of `table` | There is one thing to learn. Numbers or text settle whether a factor is continuous, so there is no setting for it |
| The evaluation uses the columns, not what the table remembers | It is right for lost, changed and added runs, and the same for a table from a file |
| The window shows the evaluation of a design before it is made | It is the same report as afterwards, so the numbers can't differ |
| The random order comes from `random.Random(seed).random()` | Python promises the same numbers in every version. NumPy does not |
| Aliased effects are found from correlations, not from generators | One way works for every table, and the tests compare it with published alias tables |
| The model of a fraction below resolution V has only main effects | Its interactions are mixed up with others, so a model with all of them can't be estimated |

## LLM

`llm.py` holds the conversation, `llm_providers.py` talks to each company, `llm_keys.py` keeps the keys, and
`llm_instructions.md` is what the LLM is told, with the help for every command added from the program itself.

| Decision | Reason |
| --- | --- |
| The LLM has one tool, which runs a Fly script | It can do whatever Fly can, a new command needs no extra work, and what it did can be read and repeated |
| A step is read before it runs, to see if it needs agreement | The language can't make up a command's name as it runs, so reading finds every one. `reasons_to_ask` does this. A new command that writes a file or loses work must be added there |
| Only names are shared until the person says otherwise | Data often belong to other people. Once sent they can't be taken back |
| The conversation is only ever added to | Newer Claude models refuse a conversation in which something earlier was changed. ChatGPT and Grok work less well without all of it |
| A provider's own software is used to talk to it | It handles retries and changes to the service. Grok's company tells people to use OpenAI's, as its service answers the same way |
| A new key starts a new conversation | What an LLM thought is sent back to it in a form that only the same account can use |

The LLM's limits must not depend on its good behaviour. While one of its steps runs, `ask_llm`, `set_llm` and
`set_llm_key` refuse to work.

No test talks to a real LLM. The tests use a made-up provider, and stand-ins for each company's server.

## Limits

- Graphs are saved only as `.svg`. Axes can't yet have their own limits or a log scale.
- Logistic regression has one X and two groups. A linear model has no weights or random effects, interactions of only two columns,
  and doesn't choose terms by itself. There are no tests of ranks, and no test of
  whether values are normal.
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

## Releasing a version

1. Raise `__version__` in `fly/__init__.py`, and the version in the file names in the README's install steps.
2. Add a section for the version at the top of [the release notes](release-notes.md), saying what is new and what was
   removed. Tests check steps 1 and 2. To see the release page's text, run `python tools/publish_release.py`, which
   publishes nothing.
3. Merge into `main`. This is the approval: GitHub runs the tests on macOS, Windows and Linux, and if they all pass it
   publishes the release, with a tag such as `v0.12.2` on the commit it tested. If the version already has a release,
   nothing is published.

Nothing is attached to a release: people install the "Source code (zip)" file that GitHub makes from the tag. The steps
are in `.github/workflows/test.yml` and `tools/publish_release.py`.

If a release does not appear, open **Actions** on GitHub and look at the run for the merge:

- If a test failed, fix it and merge the fix. The version is published then.
- If only `release` failed, press **Re-run failed jobs**. GitHub refuses to publish a commit when the files in
  `.github/workflows` have changed on `main` since, and running it again does not help then. Publish by hand instead.

To publish by hand, [make a new release](https://github.com/wildstat/Fly/releases/new). Type the new tag, such as
`v0.12.2`, choose the merged commit as its target, and paste the text that `python tools/publish_release.py` shows. A tag
made before the merge would give people the older code.

To make a wheel as well, run `python -m build --wheel` (from the `build` package). It goes in `dist`.
