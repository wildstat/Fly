# Graphs

A graph shows up to five columns of one table. In the window, press **GraphIt**. In a script, use `graph`:

```fly
penguins = open("penguins.csv")
g = penguins.graph("species", y: "body_mass_g", color: "sex")
print(g)
g.save("mass.svg")
```

```output
Graph of penguins: box plot, x species, y body_mass_g, color sex
2 rows are left out because of a missing value.
```

## Where columns go

| Place | Setting | Shows |
| --- | --- | --- |
| X | `x` | Across the graph |
| Y | `y` | Up the graph |
| Color | `color` | A color and a shape for each group, or light to dark for a continuous column |
| Panels across | `panels_across` | A panel for each group, side by side |
| Panels down | `panels_down` | A panel for each group, one below another |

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

With a column of groups on Color, each group has its own line, bars or boxes. **Stacked** puts bars that show counts or
sums on top of each other. The colors of a histogram are always stacked.

Excluded rows are left out, and so are rows with a missing value for X, Y or the panels. The number left out is below the list of columns.

## Selecting rows in a graph

Rows selected in the graph are selected in the table, and the other way round. The rest of the graph turns pale.

- Click a point, a bar, a cell of a heatmap or a name beside the colors to select its rows.
- Hold the button down and draw a box to select the rows inside it.
- Add Shift to keep what is already selected. Click an empty place to select nothing.

Everything but a single point is selected by a condition, which you can see in the script. The condition also matches
excluded rows. Hold the pointer over a mark to read its values.

## Keeping a graph

The line of code that makes the graph is under it. **Save picture** saves it as an `.svg` file, the size it is on the
screen, and adds the line to the script. An `.svg` picture stays sharp at any size, and opens in web browsers and most
word processors. It never shows which rows are selected.

In a script, `width` and `height` set the size, and `title`, `x_title` and `y_title` the words. `g.show()` opens the
picture in your web browser. A graph typed as a command in the window opens in GraphIt.

This makes one picture for each column, with no window at all:

```fly
penguins = open("penguins.csv")
for name in ["bill_length_mm", "body_mass_g"]
  penguins.graph(name, color: "species", width: 600, height: 400).save(join_text(name, ".svg"))
end
```

## How the lines are worked out

The confidence band is for the mean of Y at each X, not for single rows. The smooth curve is loess: at each place, a straight
line is fitted to the nearest two thirds of the rows, and near rows count more (tricube weights). It is the method of R's
`loess` with `degree = 1` and a span of 2/3, without its interpolation.

Histogram ranges include their start but not their end. Their usual width is a round number near the Freedman-Diaconis rule.
