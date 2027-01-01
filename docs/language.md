# The Fly language

A script is a list of steps, one on each line. This one opens a file, chooses rows and saves a summary:

```fly
penguins = open("penguins.csv")
penguins.exclude_rows(is_missing(sex))
summary = penguins.summarize("body_mass_g", by: {"species", "sex"}, statistics: {"count", "mean", "sd"})
summary.save("summary.csv")
print(summary)
```

## The rules

1. Text goes in quotes. That includes the names of columns: `"body_mass_g"`.
2. A formula or a condition is written as it is, with no quotes round it or round its columns:
   `penguins.select_rows(body_mass_g > 4000)`. Only the settings called `rows` and `formula` take one.
3. A command is written after its table: `penguins.sort_rows("year")`.
4. The first setting needs no name. Name the others with a colon: `penguins.sort_rows("year", descending: true)`.
5. A list goes in curly brackets: `{"a", "b"}`. Square brackets pick an item, counting from 1: `{"a", "b"}[1]` is `"a"`.
6. `=` gives a value to a name at the start of a line. Inside an expression it asks whether two things are equal.
7. `#` starts a comment.

A step that ends inside a bracket, or after a sign such as `+` or a comma, continues on the next line.

## Values

| Kind | Written |
| --- | --- |
| Number | `12`, `0.5`, `1e-6` |
| Text | `"any text"`, `'or this'`. Write a quote inside as two: `"say ""hi"""` |
| Date | `date("2026-01-31")` |
| Missing | `missing` |
| True and false | `true` is 1 and `false` is 0 |
| List | `{1, 2, 3}`, or `1 to 3` |
| Map | `{"male": 1, "female": 2}`, and `{:}` when empty |
| Formula | `formula(height / 2)` |

Calculating with a list works on every item, just as a formula works on every row:

```fly
print({1, 2, 3} * 10)
print(mean({4, 8, missing}))
```

```output
{10, 20, 30}
6
```

A list or map is a value. Changing one name's list never changes another's. A table is a thing: two names can stand for
the same table.

## Signs

From first to last: `^`, then `-` in front of a number, then `*` and `/`, then `+` and `-`, then `to`, then `=`, `!=`, `<`,
`<=`, `>`, `>=` and `in`, then `not`, then `and`, then `or`. So `-2 ^ 2` is -4. Brackets change the order.

To test for a missing value, use `is_missing(x)`. `x = missing` is an error, because nothing equals missing.

## Formulas

A formula or condition goes in a command's `formula` or `rows` setting, or in `formula(...)`. It uses the same signs and
functions as the rest of a script, on whole columns at a time. There, a plain name is always a column. Put a column name in
square brackets if it has spaces or could be mistaken for something else: `[Body mass] / 1000`.

```fly
penguins = open("penguins.csv")
penguins.add_column("size", formula: if(body_mass_g > 4500, "large", "small"))
penguins.add_column("difference", formula: body_mass_g - mean(body_mass_g, species))
penguins.select_rows(species in {"Adelie", "Gentoo"} and year >= 2008)
```

`number(x)` reads text as a number. Each value is read by itself, so changing one row never changes another. `"1,5"` is one and a
half. `"1,234"` could be 1234 or 1.234, so it becomes missing, and Fly says how many there were. To settle it, name the
decimal mark:

```fly
print(number({"1,234", "1,5"}, ","))
print(number("1,234", "."))
```

```output
{1.234, 1.5}
1234
```

For a formula column, Fly says so again only if there are more such values than before.

`mean(x)` is the mean of the whole column, and `mean(x, group)` is the mean of the row's own group.

To use a value from the script, write `$` before its name. To use a column whose name is in a variable, write `[$name]`.

```fly
penguins = open("penguins.csv")
limit = 6000
penguins.select_rows(body_mass_g > $limit)
print(penguins.selected_rows)
for name in {"bill_length_mm", "bill_depth_mm"}
  penguins.select_rows(is_missing([$name]))
  print(name, size(penguins.selected_rows))
end
```

```output
{170, 186}
bill_length_mm 2
bill_depth_mm 2
```

To use a formula or condition more than once, keep it with `formula(...)`:

```fly
penguins = open("penguins.csv")
heavy = formula(body_mass_g > 6000)
penguins.select_rows($heavy)
print(penguins.selected_rows)
penguins.select_rows($heavy and bill_length_mm > 50)
print(penguins.selected_rows)
```

```output
{170, 186}
{186}
```

Dates can be compared with text and shifted by days: `visit > "2026-01-31"`, `visit + 7`. One date minus another is
a number of days.

## Graphs

```fly
penguins = open("penguins.csv")
g = penguins.graph("bill_length_mm", y: "body_mass_g", overlay: "species", graph_type: "line_of_fit")
g.save("mass.svg")
```

A graph has its own commands, `save` and `show`. It follows its table: if the data change, so does the next picture.
[Graphs](graphs.md) explains the settings.

## Analyses and reports

`one_variable_analysis` and `two_variable_analysis` give a report. `report("Title")` makes an empty one to put things in:

```fly
penguins = open("penguins.csv")
r = report("Penguins")
r.add("Three species were measured.")
r.add(penguins.two_variable_analysis("body_mass_g", x: "species"))
r.save("penguins.md")
```

A report has its own commands: `add`, `output_table`, `markdown`, `save` and `show`. It keeps what it held when it was made.
[Analysis](analysis.md) and [Reports](reports.md) explain them.

## Choosing rows

Every command that needs rows takes them in the same ways:

| Rows | Means |
| --- | --- |
| `age > 30` | Those that match a condition |
| `5`, `{1, 2, 9}`, `1 to 5`, `"1-5, 9"` | By number |
| `"selected"`, `"excluded"`, `"included"`, `"all"`, `"none"` | By state |

Rows kept in the script also need a `$`: `penguins.select_rows($chosen)`, or `penguins.select_rows($other.selected_rows)`.

## Decisions and repetition

```fly
total = 0
for i in 1 to 10
  if i = 5
    total = total + 100
  else if i > 8
    total = total + 10
  else
    total = total + 1
  end
end
while total > 100
  total = total - 50
end
print(total)
```

```output
77
```

A condition that is missing is an error, not a no.

## Your own functions

```fly
function standard_error(values, digits: 3)
  return round(sd(values) / sqrt(count(values)), digits)
end
penguins = open("penguins.csv")
print(standard_error(penguins.column_values("body_mass_g")))
print(standard_error({1, 2, 3, 4}, digits: 1))
```

```output
43.365
0.6
```

Names given a value inside a function belong to it alone. A function can read the script's names but not change them.

## Problems

A mistake stops the script with its line number and the reason. A command that fails leaves its table unchanged. To carry
on instead, use `try`:

```fly
try
  t = open("no such file.csv")
catch reason
  print("Skipped:", reason)
end
```

```output
Skipped: Can't open "no such file.csv": it doesn't exist.
```

`stop("message")` stops the script with your own message.

## Reusing a name

Giving a table's name to something else closes the old table: after `t = t.subset(x > 1)`, only the subset is open.

Every command and function is in the [reference](reference.md). In the terminal or the window, `help("sort_rows")` shows
the same text.
