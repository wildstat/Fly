# Reference

Written by `tools/write_reference.py` from the program itself. Do not edit it by hand.

## Table commands

The same commands work in the window, in scripts, in Python and through the web API.

## Rows

### select_rows

`table.select_rows(rows, mode: "replace")`

Select rows, so that you can see them or act on them.

| Setting | Meaning |
| --- | --- |
| `rows` | Which rows: a condition such as "age > 30", row numbers such as "1-5, 9", or "all", "none", "excluded" or "included". |
| `mode` (optional) | "replace" starts a new selection, "add" selects these as well, "narrow" keeps only rows that are already selected and match, "remove" unselects these. |

### invert_selection

`table.invert_selection()`

Select the rows that are not selected, and unselect the rest.

### exclude_rows

`table.exclude_rows(rows: "selected")`

Leave rows out of calculations without deleting them.

Excluded rows stay in the table. Statistics, summaries, stacking, splitting and joining ignore them.

| Setting | Meaning |
| --- | --- |
| `rows` (optional) | Which rows, written as for select_rows. |

### include_rows

`table.include_rows(rows: "selected")`

Bring excluded rows back into calculations.

| Setting | Meaning |
| --- | --- |
| `rows` (optional) | Which rows, written as for select_rows. |

### add_rows

`table.add_rows(count: 1, position: missing)`

Add empty rows.

| Setting | Meaning |
| --- | --- |
| `count` (optional) | How many rows to add. |
| `position` (optional) | The row number the first new row will have. Left out, rows go at the end. |

### delete_rows

`table.delete_rows(rows: "selected")`

Delete rows from the table.

| Setting | Meaning |
| --- | --- |
| `rows` (optional) | Which rows, written as for select_rows. |

### sort_rows

`table.sort_rows(by, descending: false)`

Put the rows in order. Missing values go last.

| Setting | Meaning |
| --- | --- |
| `by` | One column, or a list of columns with the most important first. |
| `descending` (optional) | True for largest first, or a list of the columns to sort largest first. |

## Cells

### set_cells

`table.set_cells(row, column, values, decimal_mark: "auto")`

Type or paste values into cells.

Pasting past the last row or column adds rows and columns. A column that is still empty takes the type of what is put in it.

Text such as "1,5" is read as a number with a decimal comma. Text such as "1,234" could be 1234 or 1.234. If the other values don't settle it, it is refused in a column of numbers, and kept as text in an empty column.

| Setting | Meaning |
| --- | --- |
| `row` | The row number of the first cell. |
| `column` | The column of the first cell. |
| `values` | One value, a list of values going down, or a list of rows. None is missing. |
| `decimal_mark` (optional) | How decimals are written in text: "." for 1.5, "," for 1,5, or "auto" to decide from the values. |

### fill_cells

`table.fill_cells(column, value, rows: "selected", decimal_mark: "auto")`

Put the same value in many rows of a column.

| Setting | Meaning |
| --- | --- |
| `column` | The column to fill. |
| `value` | The value. None makes the cells missing. |
| `rows` (optional) | Which rows, written as for select_rows. |
| `decimal_mark` (optional) | How decimals are written in text: "." for 1.5, "," for 1,5, or "auto" to decide from the value. Text such as "1,234" could be either, so it is refused until you say. |

### replace_values

`table.replace_values(column, changes, into: missing, decimal_mark: "auto")`

Replace values throughout a column, for example to fix spellings or join groups.

| Setting | Meaning |
| --- | --- |
| `column` | The column to change. |
| `changes` | Old and new values, such as {"M": "male", "F": "female"}. None stands for missing. Write old numbers the way Fly shows them, with a decimal point. |
| `into` (optional) | Name of a new column for the result. Left out, the column itself is changed. |
| `decimal_mark` (optional) | How decimals are written in new values that are text: "." for 1.5, "," for 1,5, or "auto" to decide from the new values. If they could be read two ways, such as "1,234", they are refused until you say. |

## Columns

### add_column

`table.add_column(name, values: missing, formula: missing, type: missing, position: missing, decimal_mark: "auto")`

Add a column, either empty, with values, or worked out by a formula.

| Setting | Meaning |
| --- | --- |
| `name` | The name of the new column. |
| `values` (optional) | A list with one value per row. |
| `formula` (optional) | How to work the column out, such as "weight / height ^ 2". It stays up to date. |
| `type` (optional) | "number", "text" or "date". Left out, it is decided from the values. |
| `position` (optional) | Where the column goes, counting from 1. Left out, it goes last. |
| `decimal_mark` (optional) | How decimals are written when type is "number" and the values are text: "." for 1.5, "," for 1,5, or "auto" to decide from the values. If they could be read two ways, such as "1,234", they are refused until you say. |

### add_linear_model_columns

`table.add_linear_model_columns(y, x, interactions: missing, squares: missing, predicted: missing, residuals: missing)`

Add the predicted values and the residuals of a linear model as two columns.

The model is fitted as linear_model does, leaving out excluded rows. Every row that has values for x gets a predicted value, and the excluded ones too. The columns hold ordinary values, and don't change when the data do.

| Setting | Meaning |
| --- | --- |
| `y` | The column to explain, as for linear_model. |
| `x` | The columns that explain it, as for linear_model. |
| `interactions` (optional) | Pairs of x columns, as for linear_model. |
| `squares` (optional) | The continuous x columns to square, as for linear_model. |
| `predicted` (optional) | The name of the column of predicted values. Left out, it is "Predicted" and the name of y. |
| `residuals` (optional) | The name of the column of residuals, which are y minus the predicted value. Left out, it is "Residual" and the name of y. |

### delete_columns

`table.delete_columns(columns)`

Delete columns from the table.

| Setting | Meaning |
| --- | --- |
| `columns` | One column, or a list of columns. |

### rename_column

`table.rename_column(column, name)`

Change a column's name. Formulas that use it are updated.

| Setting | Meaning |
| --- | --- |
| `column` | The column to rename. |
| `name` | The new name. |

### move_column

`table.move_column(column, position)`

Move a column to another place in the table.

| Setting | Meaning |
| --- | --- |
| `column` | The column to move. |
| `position` | Its new place, counting from 1 at the left. |

### set_column

`table.set_column(column, type: missing, measure: missing, units: missing, description: missing, decimals: missing, order: missing, invalid: "refuse", decimal_mark: "auto")`

Change what a column holds and how it is treated and shown. Settings left out stay as they are.

| Setting | Meaning |
| --- | --- |
| `column` | The column to change. |
| `type` (optional) | What is stored: "number", "text" or "date". |
| `measure` (optional) | How analyses treat it: "continuous" for amounts, "ordinal" for ordered groups, "nominal" for groups with no order. |
| `units` (optional) | The units, such as "mm". Use "" for none. |
| `description` (optional) | A note about the column. Use "" for none. |
| `decimals` (optional) | How many decimal places to show, 0 to 15, or "auto". The stored values don't change. |
| `order` (optional) | The order of the groups, such as {"low", "medium", "high"}. Use {} for the usual order. |
| `invalid` (optional) | What to do with values that don't fit a new type: "refuse" or "missing". |
| `decimal_mark` (optional) | How decimals are written when text becomes numbers: "." for 1.5, "," for 1,5, or "auto" to decide from the values. If they could be read two ways, such as "1,234", they are refused until you say, whatever invalid is. |

### set_formula

`table.set_formula(column, formula)`

Work a column out by a formula. It stays up to date when the data change.

| Setting | Meaning |
| --- | --- |
| `column` | The column to change. Its present values are replaced. |
| `formula` | The formula, such as "log(income)" or "[Body mass] / 1000". |

### remove_formula

`table.remove_formula(column)`

Turn a formula column into ordinary values that you can edit.

| Setting | Meaning |
| --- | --- |
| `column` | The column to change. Its present values stay. |

## Questions

### column_values

`table.column_values(column, rows: "all")`

The values in a column, as a list.

| Setting | Meaning |
| --- | --- |
| `column` | The column to read. |
| `rows` (optional) | Which rows, written as for select_rows. |

### column_settings

`table.column_settings(column)`

Everything set for a column: its type, measure, formula, units, description, decimals and order.

| Setting | Meaning |
| --- | --- |
| `column` | The column to look at. |

### column_statistics

`table.column_statistics(columns: missing)`

Summary statistics, with one row for each column. Excluded rows are left out.

Quartiles use linear interpolation, the default in R.

| Setting | Meaning |
| --- | --- |
| `columns` (optional) | The columns to describe. Left out, all of them. |

### value_counts

`table.value_counts(column)`

The distinct values in a column, with how often each appears. Excluded rows are left out.

| Setting | Meaning |
| --- | --- |
| `column` | The column to look at. |

## Graphs

### graph

`table.graph(x: missing, y: missing, overlay: missing, color: missing, panels_across: missing, panels_down: missing, separate: false, graph_type: "auto", statistic: "mean", stacked: false, bin_width: "auto", title: missing, x_title: missing, y_title: missing, width: 800, height: 500)`

Draw a graph. In the window, this is GraphIt.

Give the graph a name to use it, such as g = t.graph("height"). Then g.save("height.svg") saves it as a picture, and g.show() shows it in your web browser. Excluded rows, and rows with a missing value for x, y or the panels, are left out.

| Setting | Meaning |
| --- | --- |
| `x` (optional) | The column across the graph, or a list of columns. |
| `y` (optional) | The column up the graph, or a list of columns. |
| `overlay` (optional) | A column of groups. Each gets a line, box or bar of its own, all on the same graph. |
| `color` (optional) | The column that colors show: groups, or a continuous column. It colors points, lines, boxes and bars by their rows, and doesn't split them into groups. |
| `panels_across` (optional) | A column of groups. Each gets a panel of its own, side by side. |
| `panels_down` (optional) | A column of groups. Each gets a panel of its own, one below another. |
| `separate` (optional) | Whether each pair of an x and a y column gets a graph of its own, instead of sharing one graph. |
| `graph_type` (optional) | "points", "line_of_fit", "smooth_curve", "line", "bars", "histogram", "box_plot", "heatmap", or "auto" for the one that suits the columns. |
| `statistic` (optional) | What a line or bars show of a continuous column: "mean", "median", "sum", "min" or "max". |
| `stacked` (optional) | Whether the bars of different groups stand on top of each other. Only for counts and sums. |
| `bin_width` (optional) | How wide the ranges of a histogram are, in days for a date, or "auto". |
| `title` (optional) | The title. Left out, it names the columns. Use "" for none. |
| `x_title` (optional) | The title of the x axis. Left out, it names the column. Use "" for none. |
| `y_title` (optional) | The title of the y axis. Left out, it names the column. Use "" for none. |
| `width` (optional) | The width of the picture, from 200 to 4000. |
| `height` (optional) | The height of the picture, from 200 to 4000. |

## Analyses

### one_variable_analysis

`table.one_variable_analysis(columns, overlay: missing, test_mean: missing, distributions: missing)`

Describe one column at a time, with graphs, statistics and 95% intervals.

What is done depends on what a column is treated as. A continuous column gets a histogram, a box plot, statistics and quantiles. An ordinal or nominal column gets bars, counts and percents. The result is a report.

| Setting | Meaning |
| --- | --- |
| `columns` | The column, or a list of columns. Each is analyzed on its own. |
| `overlay` (optional) | A column of groups. Each group is described on its own, and they share the graphs and tables. |
| `test_mean` (optional) | A number to compare the mean of each continuous column with, by a t test. Left out, there is no test. |
| `distributions` (optional) | Distributions to fit to each continuous column: "all", or a list of these: "normal", "students_t", "logistic", "smallest_extreme_value", "largest_extreme_value", "exponential", "gamma", "lognormal", "weibull", "beta" and "smooth", a kernel density. All but "smooth" are tested and ranked by how well they fit. |

### two_variable_analysis

`table.two_variable_analysis(y, x, overlay: missing, equal_variances: false, distributions: missing, fits: "line")`

Describe how one column depends on another, with a graph, tests and 95% intervals.

What is done depends on what the columns are treated as: continuous y and continuous x: a line of fit; continuous y and groups x: a comparison of the means of the groups; groups y and groups x: counts, percents and a test of independence; two groups y and continuous x: logistic regression. The result is a report.

| Setting | Meaning |
| --- | --- |
| `y` | The column to explain, or a list of columns. |
| `x` | The column that may explain it, or a list of columns. Every y is analyzed with every x. |
| `overlay` (optional) | A column of groups. The analysis is done for each group on its own, and they share the graphs and tables. |
| `equal_variances` (optional) | Whether groups are taken to vary equally around their means. If not, Welch's tests are used. |
| `distributions` (optional) | When comparing means, distributions to fit to each group, which a panel beside the graph shows. Written as for one_variable_analysis. The panel shows the one that fits a group best, and "smooth" as well if it is chosen. |
| `fits` (optional) | What to fit when x and y are both continuous. One of these or a list: "line", "quadratic", "cubic", "quartic", "quintic", "spline" (a smoothing spline), "bivariate_normal" and "kernel_density". The last two draw contours that hold 50, 75, 90 and 95 percent of the rows. |

### linear_model

`table.linear_model(y, x, interactions: missing, squares: missing, compare_groups_with: "mean", predict: missing)`

Explain one continuous column with several others at the same time, by linear regression.

The effect of each x is worked out with the others held still. The result is a report, with how well the model fits, a test of each term, estimates with 95% intervals, graphs of the residuals, and predictions if they are asked for.

| Setting | Meaning |
| --- | --- |
| `y` | The column to explain. It must be continuous. |
| `x` | The columns that may explain it: one or a list. Each can be continuous or groups. |
| `interactions` (optional) | Pairs of x columns whose effects depend on each other, such as {{"dose", "age"}, {"dose", "sex"}}, or "all" for every pair. |
| `squares` (optional) | The continuous x columns whose effect may bend: one, a list, or "all" for each of them. |
| `compare_groups_with` (optional) | What the estimates of groups are compared with: "mean", the mean of all the groups, or "first", the first group. The fit, the tests of the terms and the predictions are the same. |
| `predict` (optional) | Values of x to predict y for, such as {"dose": {10, 20}, "sex": "female"}. With several values, every combination is predicted. A continuous x without a value is put at about its mean, and groups without one are all predicted. |

### evaluate_design

`table.evaluate_design(factors: missing, interactions: missing, squares: missing, block: missing, response: missing, high_correlation: 0.5)`

Show which effects an experimental design can tell apart, and how precisely it estimates them.

It uses only the settings of the factors, so it works before there are results, and for any table. The result is a report, with the effects that are completely mixed up (aliased), a graph and a list of the correlations between effects, how precise each estimate is, and how effects outside the model would bias it.

| Setting | Meaning |
| --- | --- |
| `factors` (optional) | The columns that are factors: one, a list, or a map that also gives the low and high of continuous ones, such as {"Temperature": {150, 200}}. Left out, a design made in Fly uses its own factors, blocks and model. |
| `interactions` (optional) | The pairs of factors whose interaction is in the model, such as {{"A", "B"}, {"A", "C"}}, or "all". The other pairs are looked at as effects outside the model. |
| `squares` (optional) | The continuous factors whose square is in the model: one, a list, or "all". A square needs three different settings or more. |
| `block` (optional) | A column that says which block each run is in. |
| `response` (optional) | A column of results. Only the runs that have one are used, to see what can still be estimated without the others. |
| `high_correlation` (optional) | From which size a correlation is listed as high, above 0 and up to 1. |

## New tables

### subset

`table.subset(rows: "selected", columns: missing, name: missing)`

Copy some rows and columns to a new table. Formula columns become ordinary values.

| Setting | Meaning |
| --- | --- |
| `rows` (optional) | Which rows, written as for select_rows. |
| `columns` (optional) | Which columns. Left out, all of them. |
| `name` (optional) | The name of the new table. |

### summarize

`table.summarize(columns: missing, by: missing, statistics: {"count", "mean", "sd"}, name: missing)`

Make a table of statistics, with one row for each group. Excluded rows are left out.

The column called rows is the size of each group. Rows with a missing group make a group of their own.

| Setting | Meaning |
| --- | --- |
| `columns` (optional) | The columns to summarize. Left out, only the group sizes are given. |
| `by` (optional) | The column or columns that define the groups. Left out, all rows are one group. |
| `statistics` (optional) | Any of "count", "mean", "sd", "min", "q1", "median", "q3", "max" and "sum". |
| `name` (optional) | The name of the new table. |

### stack

`table.stack(columns, label: "label", value: "value", name: missing)`

Turn several columns into one long column, with another column saying which each value came from.

Excluded rows are left out. The other columns are repeated.

| Setting | Meaning |
| --- | --- |
| `columns` | The columns to stack. They must be the same type. |
| `label` (optional) | The name of the new column that says where each value came from. |
| `value` (optional) | The name of the new column of values. |
| `name` (optional) | The name of the new table. |

### split

`table.split(labels, values, by: missing, name: missing)`

Turn one long column into several, with one new column for each label. The opposite of stack.

Excluded rows are left out.

| Setting | Meaning |
| --- | --- |
| `labels` | The column whose values become the new column names. |
| `values` | The column whose values fill the new columns. |
| `by` (optional) | The columns that say which values belong in the same row. Left out, all the other columns. |
| `name` (optional) | The name of the new table. |

### join

`table.join(other, by, keep: "matching", name: missing)`

Put the columns of two tables side by side, matching rows by shared columns.

A row that matches several rows appears once for each. Missing values never match. Excluded rows are left out.

| Setting | Meaning |
| --- | --- |
| `other` | The other table. |
| `by` | The column or columns to match, which must be in both tables. |
| `keep` (optional) | "matching" keeps only rows with a match, "first_table" also keeps every row of this table, "both_tables" keeps every row of both. |
| `name` (optional) | The name of the new table. |

### append

`table.append(other, name: missing)`

Put the rows of another table under the rows of this one, matching columns by name.

Columns that are only in one table are missing for the rows of the other.

| Setting | Meaning |
| --- | --- |
| `other` | The other table. |
| `name` (optional) | The name of the new table. |

## Table

### rename_table

`table.rename_table(name)`

Change the name of the table.

| Setting | Meaning |
| --- | --- |
| `name` | The new name. |

### save

`table.save(path)`

Save the table to a file, replacing any file already there.

A .flytable file keeps everything: types, formulas, units and which rows are excluded. A .csv or .tsv file keeps only the names and values, for use in other programs.

| Setting | Meaning |
| --- | --- |
| `path` | Where to save. The ending decides the format: .flytable, .csv or .tsv. |

### close

`table.close()`

Remove the table from the workspace. This does not delete any file.

### undo

`table.undo()`

Take back the last change to this table.

### redo

`table.redo()`

Repeat the last change that was undone.

## Commands for a graph

A graph is what `table.graph(...)` gives.

### save

`graph.save(path)`

Save the graph as a picture, replacing any file already there.

| Setting | Meaning |
| --- | --- |
| `path` | Where to save. The name must end in .svg, a format that stays sharp at any size and that web browsers and most word processors can show. |

### show

`graph.show()`

Show the graph in your web browser.

## Types of graph

| Name | Shows |
| --- | --- |
| `points` | One point for each row |
| `line_of_fit` | Points, with the least squares line and the 95% confidence band for its mean |
| `smooth_curve` | Points, with a smooth curve (loess: local straight lines, each through the nearest two thirds of the points) |
| `line` | A line joining the statistic of y at each x |
| `bars` | A bar for each group: its number of rows, or a statistic of the other column |
| `histogram` | How many rows fall in each range of values |
| `box_plot` | The median, the quartiles, and lines to the last values within 1.5 box lengths |
| `heatmap` | Darker colors where more rows share the same x and y |

## Commands for a report

A report is what `report(...)` and the analyses give.

### add

`report.add(item)`

Put something at the end of the report.

| Setting | Meaning |
| --- | --- |
| `item` | Text, which can use Markdown, or a graph, a table, or another report such as an analysis. |

### output_table

`report.output_table(title)`

One of the report's tables of results as a data table, with exact values, for further work.

If several parts of the report have a table with this title, their rows are put together. The column called section says which part each row came from.

| Setting | Meaning |
| --- | --- |
| `title` | The title of the table, such as "Estimates". |

### markdown

`report.markdown()`

The report as Markdown text. Graphs are named but not included; save keeps them as pictures.

### save

`report.save(path)`

Save the report, replacing any file already there.

| Setting | Meaning |
| --- | --- |
| `path` | Where to save. The name must end in .md for Markdown, with the graphs as pictures in a folder beside it, or in .html for a web page with everything in one file. |

### show

`report.show()`

Show the report in your web browser.

## Facts about a table

These are written without brackets, such as `penguins.row_count`.

- `name`
- `column_names`
- `row_count`
- `selected_rows`
- `excluded_rows`

## Functions for scripts

### print

`print(value, value, ...)`

Show values on one line.

### open

`open(path, name: missing, header: true, missing: {"", "NA", "N/A", "NaN", "nan", "NULL", "null", "."}, decimal_mark: "auto")`

Open a file as a table.

| Setting | Meaning |
| --- | --- |
| `path` | The file: .flytable, .csv, .tsv or .txt. |
| `name` (optional) | What to call the table. Left out, it is named after the file. |
| `header` (optional) | Whether the first line of a text file holds the column names. |
| `missing` (optional) | The words that stand for a missing value in a text file. |
| `decimal_mark` (optional) | How decimals are written in a text file: "." for 1.5, "," for 1,5, or "auto" to decide from the values. |

### table

`table(name, columns: missing)`

Make a new table.

| Setting | Meaning |
| --- | --- |
| `name` | What to call the table. |
| `columns` (optional) | The columns, such as {"age": {34, 51}, "sex": {"F", "M"}}. Left out, the table is empty. |

### full_factorial_design

`full_factorial_design(factors, responses: "Response", replicates: 1, center_points: 0, blocks: 1, units: missing, random_order: true, seed: missing, name: "Full factorial")`

Make a full factorial design: a table with every combination of the settings of the factors.

The table has a row for each run, in the order to do them, and an empty column for each response. It remembers the design, so evaluate_design can show what it can tell apart.

| Setting | Meaning |
| --- | --- |
| `factors` | The factors and their settings, such as {"Temperature": {150, 175, 200}, "Catalyst": {"A", "B"}}. Numbers make a continuous factor, and text makes groups. |
| `responses` (optional) | The name of the column for the results, or a list of names. |
| `replicates` (optional) | How many times every combination is run. |
| `center_points` (optional) | How many runs to add, in each block, with every continuous factor halfway between its lowest and highest setting. If there are groups, each combination of them gets this many. |
| `blocks` (optional) | How many blocks to divide the runs into. A block holds runs done under the same conditions. |
| `units` (optional) | The units of the factors, such as {"Temperature": "°C"}. |
| `random_order` (optional) | Whether the order of the runs is random, within each block. |
| `seed` (optional) | A whole number that settles the random order. The same number gives the same order. Left out, one is chosen and written in the script. |
| `name` (optional) | What to call the table. |

### fractional_factorial_design

`fractional_factorial_design(factors, runs, responses: "Response", replicates: 1, center_points: 0, blocks: 1, units: missing, random_order: true, seed: missing, name: "Fractional factorial")`

Make a two-level fractional factorial design: a part of the full factorial, chosen to lose as little as possible.

Some effects can't be told apart in a fraction. fractional_factorial_sizes lists the choices, and evaluate_design shows which effects are mixed up. The standard fraction for the size is used, which has minimum aberration.

| Setting | Meaning |
| --- | --- |
| `factors` | The 3 to 15 factors, each with two settings, such as {"Temperature": {150, 200}, "Catalyst": {"A", "B"}}. Numbers make a continuous factor, and text makes groups. |
| `runs` | The number of runs before replicates and center points: 4, 8, 16, 32, 64 or 128. |
| `responses` (optional) | The name of the column for the results, or a list of names. |
| `replicates` (optional) | How many times the fraction is run. |
| `center_points` (optional) | How many runs to add, in each block, with every continuous factor halfway between its low and high. If there are groups, each combination of them gets this many. |
| `blocks` (optional) | How many blocks to divide the runs into. A block holds runs done under the same conditions. |
| `units` (optional) | The units of the factors, such as {"Temperature": "°C"}. |
| `random_order` (optional) | Whether the order of the runs is random, within each block. |
| `seed` (optional) | A whole number that settles the random order. The same number gives the same order. Left out, one is chosen and written in the script. |
| `name` (optional) | What to call the table. |

### response_surface_design

`response_surface_design(factors, design: "central_composite", axial: "rotatable", responses: "Response", replicates: 1, center_points: 4, blocks: 1, units: missing, random_order: true, seed: missing, name: "Response surface")`

Make a response surface design, to find how a response bends as continuous factors change, and where it is best.

The design can estimate all main effects, interactions of two factors and squares.

| Setting | Meaning |
| --- | --- |
| `factors` | The low and high setting of each factor, such as {"Temperature": {150, 200}, "Time": {10, 30}}. A central composite design can have 2 to 8 factors, and a Box-Behnken design 3 to 7. |
| `design` (optional) | "central_composite" is a two-level factorial, or a fraction of it for 5 factors or more, with two axial points for each factor. "box_behnken" has each factor at its low, middle and high, and never has all of them at an extreme together. |
| `axial` (optional) | Where the axial points of a central composite design are. "rotatable" puts them outside the low and high, so that predictions are equally precise in every direction. "face" puts them at the low and high, so that no setting goes further. "orthogonal_blocks" puts them where the blocks don't affect the estimates. A number is their distance from the center, where the low and high are at 1. |
| `responses` (optional) | The name of the column for the results, or a list of names. |
| `replicates` (optional) | How many times every run except the center points is done. |
| `center_points` (optional) | How many runs, in each block, have every factor halfway between its low and high. |
| `blocks` (optional) | How many blocks to divide the runs into. A block holds runs done under the same conditions. |
| `units` (optional) | The units of the factors, such as {"Temperature": "°C"}. |
| `random_order` (optional) | Whether the order of the runs is random, within each block. |
| `seed` (optional) | A whole number that settles the random order. The same number gives the same order. Left out, one is chosen and written in the script. |
| `name` (optional) | What to call the table. |

### fractional_factorial_sizes

`fractional_factorial_sizes(factors)`

List the numbers of runs that a two-level fractional factorial design can have, with the resolution of each.

Resolution III: main effects are mixed up with interactions of two factors. IV: main effects are clear of them, but these interactions are mixed up with each other. V or more: main effects and these interactions are all clear of each other.

| Setting | Meaning |
| --- | --- |
| `factors` | How many factors, a list of their names, or the factors with their settings. |

### list_tables

`list_tables()`

A list of the open tables.

### report

`report(title)`

Make an empty report, to which text, graphs, tables and analyses can be added.

Give it a name, such as r = report("Penguins"). Then r.add(...) adds to it, and r.save("penguins.md") saves it.

| Setting | Meaning |
| --- | --- |
| `title` | The title of the report. |

### formula

`formula(formula)`

Keep a formula or a condition, to use in several commands.

Give the result a name, then write $ before that name where the formula is needed: table.select_rows($heavy).

| Setting | Meaning |
| --- | --- |
| `formula` | The formula or condition, such as body_mass_g > 4500. |

### size

`size(value)`

How many items are in a list or map, or how many rows are in a table.

| Setting | Meaning |
| --- | --- |
| `value` | The list, map or table. |

### join_lists

`join_lists(first, second)`

Join two lists, or a list and one more item, into one list.

| Setting | Meaning |
| --- | --- |
| `first` | A list or a single item. |
| `second` | A list or a single item, to go after the first. |

### map_names

`map_names(map)`

The names in a map, as a list.

| Setting | Meaning |
| --- | --- |
| `map` | The map. |

### list_files

`list_files(pattern)`

The files that match a pattern, as a list in alphabetical order.

| Setting | Meaning |
| --- | --- |
| `pattern` | A file name in which * stands for anything, such as "data/*.csv". |

### find_files

`find_files(name, folder: missing)`

The data files with a name, wherever they are, as a list. The list is empty if there are none.

Capitals, spaces, _ and - make no difference, and the ending can be left out. If no name fits, files whose names contain it are given.

| Setting | Meaning |
| --- | --- |
| `name` | The name of the file, or part of it, such as "clinic visits". |
| `folder` (optional) | The folder to look in, with every folder inside it. Left out, Fly looks where a file was last opened, then in the current folder, Desktop, Documents, Downloads, cloud folders such as Dropbox, and the rest of the home folder. It stops at the first place that has the file. |

### file_exists

`file_exists(path)`

1 if there is a file with this name, otherwise 0.

| Setting | Meaning |
| --- | --- |
| `path` | The file. |

### run_script

`run_script(path)`

Run another script, as if its lines were here.

| Setting | Meaning |
| --- | --- |
| `path` | The script file. |

### save_script

`save_script(path)`

Save the script that repeats everything done to the open tables so far.

| Setting | Meaning |
| --- | --- |
| `path` | Where to save it. The name should end in .fly. |

### ask_llm

`ask_llm(request, without_asking: false)`

Tell an LLM, such as Claude, ChatGPT or Grok, what to do. Gives back its answer as text.

The LLM works by running steps in the Fly language on the open tables. It remembers what was said earlier in the conversation. Steps that save a file, run a script file, or close or replace a table need your agreement. The window and the terminal ask for it. In a script that nobody is watching they are refused, unless without_asking is true.

| Setting | Meaning |
| --- | --- |
| `request` | What you want done, in plain words. |
| `without_asking` (optional) | Whether to run every step without asking anyone. |

### set_llm

`set_llm(provider: missing, model: missing, share: missing, ask_first: missing, remember: false)`

Choose the LLM, what it can see, and when it asks first. Anything left out stays as it is.

Changing the provider, the model or what is shared starts a new conversation.

| Setting | Meaning |
| --- | --- |
| `provider` (optional) | The company's LLM to use. This is "claude", "chatgpt" or "grok". |
| `model` (optional) | The model, such as "claude-opus-5-6". Left out, a new provider's usual one. |
| `share` (optional) | "names" sends the names and settings of tables and columns, and numbers of rows. "results" also sends everything that the LLM's steps show, which can include your data. |
| `ask_first` (optional) | "saving" asks before a step that saves a file, runs a script file, or closes or replaces a table. "every_step" asks before every step. |
| `remember` (optional) | Whether to use these choices the next time Fly starts too. |

### set_llm_key

`set_llm_key(provider: "claude")`

Type in the key for an LLM provider. It works only in the terminal, so that keys are never written in scripts.

The key is saved in Keychain on a Mac, Credential Manager on Windows, or the keyring on Linux. An empty key removes the one that was saved.

| Setting | Meaning |
| --- | --- |
| `provider` (optional) | The provider that the key is for. |

### start_llm_conversation

`start_llm_conversation()`

Start a new conversation, so that the LLM forgets what was said before.

### llm_settings

`llm_settings()`

The provider, the model, what is shared and when the LLM asks first, as a map.

### llm_sent

`llm_sent()`

Everything that has been sent to the LLM's provider in this conversation, as text.

### stop

`stop(message)`

Stop the script with an error message.

| Setting | Meaning |
| --- | --- |
| `message` | What to say. |

### help

`help(about: missing)`

Explain a command or function, or list them all.

| Setting | Meaning |
| --- | --- |
| `about` (optional) | The name of a command or function, in quotes. |

## Functions for formulas and scripts

### Number

| Function | Result |
| --- | --- |
| `abs(x)` | Size without the sign |
| `sqrt(x)` | Square root |
| `exp(x)` | e to the power x |
| `log(x)` | Natural logarithm (base e) |
| `log10(x)` | Logarithm, base 10 |
| `log2(x)` | Logarithm, base 2 |
| `floor(x)` | Round down to a whole number |
| `ceiling(x)` | Round up to a whole number |
| `sin(x)` | Sine of an angle in radians |
| `cos(x)` | Cosine of an angle in radians |
| `tan(x)` | Tangent of an angle in radians |
| `round(x, digits)` | Round to this many decimal places. Halves round away from zero |
| `bin(x, width)` | Lower edge of the bin of this width that x falls in |

### Whole column

| Function | Result |
| --- | --- |
| `count(x, group)` | Number of values that are not missing in the whole column, or within each group if a group is given |
| `mean(x, group)` | Average in the whole column, or within each group if a group is given |
| `sd(x, group)` | Standard deviation (divides by n - 1) in the whole column, or within each group if a group is given |
| `min(x, group)` | Smallest value in the whole column, or within each group if a group is given |
| `q1(x, group)` | First quartile in the whole column, or within each group if a group is given |
| `median(x, group)` | Middle value in the whole column, or within each group if a group is given |
| `q3(x, group)` | Third quartile in the whole column, or within each group if a group is given |
| `max(x, group)` | Largest value in the whole column, or within each group if a group is given |
| `sum(x, group)` | Total in the whole column, or within each group if a group is given |

### Across columns

| Function | Result |
| --- | --- |
| `row_mean(x, y, ...)` | Average of several columns in the same row, ignoring missing |
| `row_sum(x, y, ...)` | Total of several columns in the same row, ignoring missing |
| `row_min(x, y, ...)` | Smallest of several columns in the same row |
| `row_max(x, y, ...)` | Largest of several columns in the same row |

### Choose

| Function | Result |
| --- | --- |
| `if(condition, then, otherwise)` | Pick a value by a condition. Add more condition, value pairs before the last value |
| `is_missing(x)` | 1 if the value is missing, otherwise 0 |
| `if_missing(x, instead)` | The value, or another value where it is missing |

### Order

| Function | Result |
| --- | --- |
| `row()` | The row number, starting at 1 |
| `lag(x, rows)` | The value this many rows above (1 if not given; negative looks below) |
| `rank(x)` | Position from smallest (1) to largest. Ties share their average position |

### Text

| Function | Result |
| --- | --- |
| `upper(text)` | Capital letters |
| `lower(text)` | Small letters |
| `trim(text)` | Remove spaces at both ends |
| `length(text)` | Number of characters |
| `contains(text, part)` | 1 if the part appears in the text |
| `starts_with(text, part)` | 1 if the text starts with the part |
| `ends_with(text, part)` | 1 if the text ends with the part |
| `replace(text, old, new)` | Replace every old with new |
| `substring(text, start, length)` | Part of the text. The first character is 1 |
| `join_text(first, second, ...)` | Join values into one text. Missing if any part is missing |

### Convert

| Function | Result |
| --- | --- |
| `number(x)` | Read text as a number. Missing where it can't be read |
| `text(x)` | Write a value as text |
| `date(x)` | Read text such as 2026-01-31 as a date |

### Date

| Function | Result |
| --- | --- |
| `year(date)` | The year |
| `month(date)` | The month, 1 to 12 |
| `day(date)` | The day of the month |
| `weekday(date)` | The day of the week, Monday 1 to Sunday 7 |

## Statistics

| Name | Meaning |
| --- | --- |
| `count` | Number of values that are not missing |
| `mean` | Average |
| `sd` | Standard deviation (divides by n - 1) |
| `min` | Smallest value |
| `q1` | First quartile |
| `median` | Middle value |
| `q3` | Third quartile |
| `max` | Largest value |
| `sum` | Total |
