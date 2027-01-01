# Graphs

A graph shows columns of one table. In the window, press **GraphIt**. The columns are on the left, with the settings of the graph
below them. In a script, use `graph`:

```fly
penguins = open("penguins.csv")
g = penguins.graph("species", y: "body_mass_g", overlay: "sex")
print(g)
g.save("mass.png")
```

```output
Graph of penguins: box plot, x species, y body_mass_g, overlay sex
2 rows are left out because of a missing value.
```

## Where columns go

| Place | Setting | Shows |
| --- | --- | --- |
| X | `x` | Across the graph. Can hold several columns |
| Y | `y` | Up the graph. Can hold several columns |
| Overlay | `overlay` | A line, box or bar for each group, all on the same graph |
| Color | `color` | What points, lines, boxes and bars are colored by: groups, or light to dark for a continuous column |
| Panels across | `panels_across` | A panel for each group, side by side |
| Panels down | `panels_down` | A panel for each group, one below another |

In GraphIt, press a button to use a column, and press it again to take the column off.

What a column is treated as decides how it is drawn: a continuous column has a scale, and an ordinal or nominal one has a
place for each group. A year is often better as ordinal. Change it under **Treat it as**, or with `set_column`.

## Types of graph

**Automatic** picks the type that suits the columns. The others are always there to press, and one that can't be drawn
from these columns has a dashed edge and says why.

| Type | Needs | Shows |
| --- | --- | --- |
| Points | Any columns | One point for each row. On an axis of groups, points are spread out so that they can be seen |
| Line of fit | Continuous X and Y | Points, the least squares line, and the 95% confidence band for the mean. Its equation and R² are below the list of columns |
| Smooth curve | Continuous X and Y | Points and a smooth curve |
| Line | X, and continuous Y | A line joining the mean of Y at each X, or another statistic |
| Bars | One column of groups | How many rows each group has. With a continuous column on the other axis, its mean or another statistic |
| Histogram | One continuous column | How many rows fall in each range. **Narrower** and **Wider** change the ranges |
| Box plot | One continuous column, with or without groups | The median, the quartiles, and lines to the last values within 1.5 box lengths. Points show the values beyond |
| Heatmap | X and Y | Stronger colors where more rows are |

**Stacked** puts bars of different groups that show counts or sums on top of each other. The groups of a histogram are
always stacked.

## Overlay and color

Overlay splits the rows into groups. Color only colors what is there:

| | Overlay | Color |
| --- | --- | --- |
| Points | Colored by group | Colored by group, or light to dark |
| Lines and curves | One for each group | Takes the color its rows share. If they have several, it is black (white on a dark screen) |
| Boxes, and bars of a statistic | One for each group, side by side | Takes the color its rows share. If they have several, it is gray |
| Bars and histograms of counts | One for each group, side by side or stacked | Each bar is divided among the colors |

So this draws a line for each species, and colors the points by sex:

```fly
penguins = open("penguins.csv")
penguins.graph("bill_length_mm", y: "bill_depth_mm", overlay: "species", color: "sex", graph_type: "line_of_fit").save("bills.svg")
```

When Color shows something else, the groups of Overlay are told apart by the shapes of points and the dashes of lines,
and boxes and bars by their order, which is given beside the graph. With a continuous column on Color, a bar, a box, or one
of several lines is colored by the mean of that column in its rows.

Eight groups can have a color or shape of their own. With more, the first seven do, and the others are gray. Overlay
still draws a line, box or bar for each of them, up to 100.

## Several columns on X or Y

**One graph** draws every pair of an X and a Y column together, each pair in a color of its own. They share the axes, so
this suits columns with the same units. It takes up to eight pairs, and columns that share an axis must all be continuous,
and either all numbers or all dates.

**A graph for each** (`separate: true`) gives each pair a graph of its own, with its own axes and, on Automatic, its own
type. The columns can then be of any kind. There can be up to 36.

```fly
penguins = open("penguins.csv")
penguins.graph("body_mass_g", y: {"bill_length_mm", "bill_depth_mm"}, graph_type: "line_of_fit").save("together.svg")
penguins.graph("species", y: {"bill_length_mm", "bill_depth_mm", "body_mass_g"}, separate: true).save("separate.svg")
```

A row with a missing value is left out only for the pairs that need it.

Excluded rows are left out, and so are rows with a missing value for X, Y or the panels. The number left out is at the left, below the settings.

## Limits and log scales

GraphIt has a line of controls for each axis: **Smallest** and **Largest**, and **Linear** or **Log**. In a script:

```fly
penguins = open("penguins.csv")
g = penguins.graph("bill_length_mm", y: "body_mass_g", graph_type: "line_of_fit", x_min: 40, x_max: 50, y_scale: "log")
print(g)
```

```output
Graph of penguins: line of fit, x bill_length_mm, y body_mass_g
log10(body_mass_g) = 3.22526 + 0.0088897 × bill_length_mm, R² 0.353, 342 rows
2 rows are left out because of a missing value.
The line is fitted to the logarithms of body_mass_g, because of the log scale.
152 rows are outside the limits of the axes, and not shown. The line is still fitted to them.
```

**Limits** (`x_min`, `x_max`, `y_min`, `y_max`) change only what is shown. Lines, curves, boxes, bars and statistics still use
every row, and the graph says how many rows are out of sight. To leave rows out of the calculations as well, exclude them.
Leave a limit empty to let Fly choose it.

- Limits need a continuous column, or the count beside bars. For dates, write them like `"2026-01-31"`.
- Bars start at 0, so the axis that gives their length must have room for 0. Otherwise a small difference could look large.
- Separate graphs each choose their own limits.

**Log scales** (`x_scale: "log"`, `y_scale: "log"`) need a continuous column of numbers.

- **Zero and negative values can't be shown.** Their rows are left out of the graph and of everything worked out for it, such as
  a line of fit or a box, and the graph says how many.
- **A line of fit or smooth curve is fitted to the logarithms** of each column that has a log scale, and the graph says so. The
  equation then has `log10(...)` in it, and the confidence band is for the mean of the logarithms.
- Means, medians, quartiles and the other statistics are worked out from the values themselves. A line of means uses every
  row, zero and negative ones too, and only a mean that is itself zero or negative is left out.
- The bars of a histogram are equally wide on the scale. `bin_width` is then in powers of ten: 0.1 makes ten bars from 1 to 10.
- Bars of counts and statistics start at 0, so the axis that gives their length can't have a log scale.

Changing the columns on an axis takes its limits and log scale away.

## Selecting rows in a graph

Rows selected in the graph are selected in the table, and the other way round. The rest of the graph turns pale.

- Click a point, a bar, a cell of a heatmap or a name beside the colors to select its rows.
- Hold the button down and draw a box to select the rows inside it.
- With several columns in one graph, a box selects the rows that have any of their points inside it.
- Add Shift to keep what is already selected. Click an empty place to select nothing.

Everything but a single point is selected by a condition, which you can see in the script. The condition also matches
excluded rows. Hold the pointer over a mark to read its values.

## Keeping a graph

The line of code that makes the graph is under it. **Save PNG** and **Save SVG** save it as a picture with the shape it has on
the screen, and add the line to the script. A saved picture never shows which rows are selected.

| | `.png` | `.svg` |
| --- | --- | --- |
| Opens in | Nearly every program and web page | Web browsers and most word processors |
| When enlarged | Shows its dots | Stays sharp |

A PNG has 300 dots per inch, which suits print. Change that under **Dots per inch**, or with `dots_per_inch`, from 50 to 1200.
An inch is 96 of the graph's `width`, so a graph 800 wide and 500 high makes a picture 8.33 inches wide, with 2,500 by 1,563
dots. Word processors read this size from the file.

```fly
penguins = open("penguins.csv")
penguins.graph("species", width: 800, height: 500).save("species.png", dots_per_inch: 600)
```

Fly makes the PNG from the SVG itself, so it works in scripts and batch runs too, with no window open. It uses Helvetica, Arial or
the computer's usual font, and has a font of its own for a computer with none. Letters can look slightly different from the window,
where the web browser chooses the font.

In a script, `width` and `height` set the size, and `title`, `x_title` and `y_title` the words. `g.show()` opens the
picture in your web browser. A graph typed as a command in the window opens in GraphIt.

This makes one picture for each column, with no window at all:

```fly
penguins = open("penguins.csv")
for name in {"bill_length_mm", "body_mass_g"}
  penguins.graph(name, overlay: "species", width: 600, height: 400).save(join_text(name, ".png"))
end
```

## How the lines are worked out

The confidence band is for the mean of Y at each X, not for single rows. The smooth curve is loess: at each place, a straight
line is fitted to the nearest two thirds of the rows, and near rows count more (tricube weights). It is the method of R's
`loess` with `degree = 1` and a span of 2/3, without its interpolation.

Histogram ranges include their start but not their end. Their usual width is a round number near the Freedman-Diaconis rule.
