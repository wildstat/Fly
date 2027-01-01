# Data tables

A table has columns, one for each variable, and rows, one for each thing measured. Rows are numbered from 1 everywhere.

## Columns

Every column has two properties that matter for analysis.

**What it holds.** `number`, `text` or `date`. A date can include a time of day.

**How it is treated.** `continuous` for amounts, `ordinal` for groups with an order, `nominal` for groups without
one. Numbers and dates start as continuous, and text as nominal. Change this when a number is really a group, such as
a year or a treatment code. Text can't be continuous.

A column can also have units, a description, a number of decimals to show (which doesn't change the stored values),
an order for its groups, and a formula.

## Missing values

There is one kind of missing value, for every type of column. It shows as an empty cell.

- Calculations with a missing value give a missing result: `1 + missing` is missing.
- Statistics such as `mean` leave missing values out.
- A condition that can't be decided doesn't select the row.
- A result that isn't an ordinary number, such as `1 / 0` or `log(0)`, is missing.
- Sorting puts missing values last. In a summary they form a group of their own. In a join they never match.

## Selected and excluded rows

**Selected** rows are the ones you are about to act on. **Excluded** rows stay in the table, but are left out of
statistics, `summarize`, `stack`, `split` and `join`. `subset` and `append` copy rows as they are, with their exclusions.
Formula columns are worked out from every row, excluded or not.

## Formula columns

A formula column is worked out from other columns and stays up to date. You can't type in it. `remove_formula` turns it
into ordinary values. Renaming a column updates the formulas that use it, and Fly won't delete a column that a formula needs.

## The window

There are no menus. Each view shows all of its own controls, and none of another view's.

- **Top line:** the buttons that every view has, the open tables, and how many rows the table has. **Data table**, **GraphIt**,
  **One variable** and **Two variables** choose the view: the table, [graphs](graphs.md) or [analyses](analysis.md).
  **LLM** shows [the LLM](llm.md) beside any of them.
- **Second line:** what can be done to the cells, rows and columns of the table, and ways to make a new one. Only **Data table** has
  it. Buttons that need settings open them in the panel on the right.
- **Select rows where:** type a condition such as `body_mass_g > 4000`, or row numbers such as `1-5, 9`.
  GraphIt has this line too, and the analyses don't.
- **Table:** click a cell and type to change it. Click a row number to select the row; drag or hold Shift for several, or
  hold Command (Ctrl on Windows and Linux) to add or remove one. Type in the row marked + to add a row. You can copy and
  paste to and from a spreadsheet.
- **Right:** the settings and statistics of the column you clicked. For a column of groups, press a value to select its rows.
- **Bottom left:** the script of what you have done. Save it and run it again on new data.
- **Bottom right:** type commands, which act on the same tables.

| Key | Does |
| --- | --- |
| Arrows, Tab, Page Up, Page Down, Home, End | Move. Add Shift to choose several cells, or Command to go to the edge |
| Enter | Edit the cell, or finish and move down |
| Escape | Stop editing without changing the cell |
| Delete | Make the chosen cells missing |
| Command+C, Command+V | Copy, paste |
| Command+Z, Command+Shift+Z | Undo, redo |
| Command+A | Select all rows |

## Quitting

**Quit** stops Fly and closes its page. If tables have changes that are not saved, Fly names them first, and quits only when you
press **Quit without saving**. A browser may refuse to close a page if you visited other pages in the same tab. Then the page
says that Fly has quit, and you can close it yourself.

## Files

| Ending | Opens | Saves | Keeps |
| --- | --- | --- | --- |
| `.flytable` | yes | yes | Everything: types, formulas, units, order, excluded rows |
| `.csv`, `.tsv` | yes | yes | Names and values only |
| `.txt` | yes | no | Names and values only |
| `.xlsx`, `.xlsm` | yes | no | The names and values of one sheet |

When it opens a text file, Fly works out the separator (comma, tab, semicolon or bar) and each column's type from all of
its values. It tells you about any decision you may want to check:

- Numbers that start with 0, such as `02134`, are kept as text, because they are usually codes.
- Whole numbers with more than 15 digits are kept as text, because they can't be stored exactly as numbers.
- Dates such as `01/02/2026` are read as month/day/year, unless the values show that it must be day/month/year.
- A decimal mark can be a point or a comma. `1,5` is read as one and a half, and `1,234.5` as one thousand and more. `1,234`
  could be either, so Fly looks at the other columns. If they don't settle it, the column is kept as text. `1.234` is
  treated the same way in a file with semicolons between the values. Fly tells you which columns had a decimal comma, and
  which it kept as text.

**Open** shows a tree of the folders on your computer and the files in them that Fly can open.

- Press a folder to go to it and see what is in it. Press its arrow to close it again.
- Press a file to choose it, then press **Open**. A double click opens it at once.
- To go straight to a folder, write its path in the Folder box and press **Go**.
- On the keyboard, the up and down arrows move through the tree, right opens a folder, left closes it, and Enter opens a file.

Folders whose names start with a point are left out of the tree. To see one, write its path in the Folder box.

The tree starts in the folder that a file was last opened from, even after you quit Fly. If that folder is gone, it starts
in the folder Fly was started from.

Below the tree are three more choices:

- **Sheet:** the sheets of the Excel file you chose. Press the one to open.
- **First row:** the row with the column names, such as `3`. Anything above it is left out. Leave it empty, and Fly finds the row.
  In a text file it counts lines. In a script, write `open("visits.xlsx", first_row: 3)`.
- **Decimal mark:** how the numbers in a text file are written, explained below.

**Save** has the same tree, for choosing the folder to save in. Press a file in it to save over that file: its name and format
are filled in, and Fly asks before it replaces anything. The tree starts in the folder you last saved in while the window has
been open, or else in the folder that a file was last opened from.

To choose the decimal mark yourself, press **Point: 1.5** or **Comma: 1,5** in the Open panel before you press
**Open**, or use the `decimal_mark` setting: `open("prices.csv", decimal_mark: ",")`. Fly itself always shows and
saves numbers with a decimal point.

The same rules hold for what you type or paste into a table, or put there with `set_cells` or `fill_cells`. `1,5` is read as
one and a half. For `1,234`, Fly looks at the other values you pasted. If they don't settle it, what happens depends on the
column:

- A column that already holds numbers can't keep it as text, so nothing is changed.
- A column that is still empty keeps it as text.

Either way Fly tells you, with a button for each way to read it, such as **Point: 1,234 is 1234** and
**Comma: 1,234 is 1.234**. Press the one you mean. In a script, use the `decimal_mark` setting:
`prices.set_cells(1, "price", "1,234", decimal_mark: ",")`.

`replace_values`, `add_column` and `set_column` follow these rules too, when they read text as numbers. So if Fly kept a column
as text because of values such as `1,234`, press **number** under **Holds**, and Fly asks which way to read them. In a script,
write `prices.set_column("price", type: "number", decimal_mark: ",")`. Fly asks this even when values that are not numbers are
to become missing.

These words stand for missing: an empty cell, `NA`, `N/A`, `NaN`, `NULL` and `.`. Use the `missing` setting of `open` if
your data use others, or use one of these as a real value.

### Excel files

Fly opens one sheet at a time, as a table. To get several sheets, open the file once for each. If you don't choose a sheet, as with a
double click or `open("visits.xlsx")`, Fly opens the first one that isn't hidden, and names the others. In a script:

```
print(list_sheets("visits.xlsx"))
week_2 = open("visits.xlsx", sheet: "Week 2")
```

Excel keeps what each cell holds, so Fly doesn't have to work it out, and the decimal mark doesn't matter. These are the rules. Fly tells
you whenever one marked * was used.

| In the sheet | In the table |
| --- | --- |
| A column of numbers, or of dates | Numbers, or dates |
| A column with different kinds of value, such as `12` and `<5` | Text * |
| Numbers or dates that Excel holds as text | Text. Press **number** or **date** under **Holds** to change them * |
| Numbers that Excel shows with zeros in front, such as `02134` | Text, with the zeros * |
| A time without a date, or a length of time | A number of hours: `13:30` is 13.5 * |
| `TRUE` and `FALSE` | Text |
| A formula | Its last result. If the file has none saved, which happens when a program other than Excel made it, missing * |
| An error, such as `#N/A` | Missing * |
| A date before 1900 or after 9999 | Missing * |
| A cell merged over several rows | Its value, in every one of those rows * |
| A cell merged over several columns | Its value, in the first of those columns |
| Titles above the column names: rows at the top with a single value | Left out * |
| Empty rows and columns | Left out |
| Hidden or filtered rows, and hidden columns | Read like any others. Fly tells you about rows * |

A note or a total below the table is read as a row. Select it and press **Delete** beside **Rows**.

Macros, links, charts and colors are not read, and macros never run. Older files (`.xls`), `.xlsb` files and files with a password have
to be saved as an Excel Workbook (`.xlsx`) without a password first. Fly can't save Excel files. Excel opens the `.csv` files that Fly
saves.

## How statistics are worked out

`sd` divides by n - 1. The quartiles and median interpolate between values the way R, NumPy and Excel's `QUARTILE.INC`
do by default (R's type 7). JMP uses a slightly different rule, so its quartiles can differ a little.
