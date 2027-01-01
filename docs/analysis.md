# Analysis

There are three analyses. **One variable** describes columns one at a time. **Two variables** describes how one column depends
on another. **Linear model** explains one column with several others at the same time. What is done depends only on what the columns are treated as, so there is little to choose.

In the window, press **One variable**, **Two variables** or **Linear model**, then press a button beside each column to use it. Press it again
to take the column off. Under **Treat it as**, change whether a column is an amount (continuous) or groups (ordinal or
nominal). The settings are below the columns. The report is worked out again each time you press a button or the data change.

In a script:

```fly
penguins = open("penguins.csv")
print(penguins.one_variable_analysis("body_mass_g", test_mean: 4200))
```

```output
One variable analysis of penguins

body_mass_g
-----------

Statistics
count  missing     mean       sd  standard error  lower 95%  upper 95%
  342        2  4201.75  801.955         43.3647    4116.46    4287.05

Quantiles
 min    q1  median    q3   max
2700  3550    4050  4750  6300

Test of the mean
tested mean  difference      t   df  p value
       4200     1.75439  0.040  341   0.9678
```

Excluded rows are left out. So are rows with a missing value, and the report says how many. All intervals are 95% intervals.

## One variable

| Column | Report |
| --- | --- |
| Continuous | Histogram, box plot, statistics with an interval for the mean, and quantiles |
| Ordinal or nominal | Bars, and the count and percent of each group, with an interval for the percent |
| Dates | Histogram, and the first and last date |

**Compare the mean with** (`test_mean`) tests whether the mean could be a number that you give, with a t test.

### Fitting distributions

**Fit distributions** (`distributions`) fits the distributions that you choose to each continuous column, tests how well each one
fits, and ranks them with the best fit first. Press **All** (`"all"`) to compare all of them.

| Distribution | In a script | For |
| --- | --- | --- |
| Normal, Student's t, Logistic | `"normal"`, `"students_t"`, `"logistic"` | Any values. The last two have heavier tails than the normal |
| Smallest and Largest extreme value | `"smallest_extreme_value"`, `"largest_extreme_value"` | Any values, with a long tail on the left or on the right |
| Exponential, Gamma, Lognormal, Weibull | `"exponential"`, `"gamma"`, `"lognormal"`, `"weibull"` | Values above 0 |
| Beta | `"beta"` | Values between 0 and 1 |
| Smooth (kernel density) | `"smooth"` | Any values. It takes the shape of the data, so it isn't tested or ranked |

```fly
penguins = open("penguins.csv")
a = penguins.one_variable_analysis("bill_depth_mm", distributions: {"normal", "weibull", "gamma", "smooth"})
best = a.output_table("Fitted distributions")
print(best.column_values("distribution"), round(best.column_values("anderson_darling"), 3))
print(a.output_table("Estimates of the distributions").column_values("parameter"))
```

```output
{"Weibull", "Normal", "Gamma"} {1.733, 2.922, 3.666}
{"shape", "scale", "mean", "sd", "shape", "scale"}
```

- **Anderson-Darling** is the distance between the distribution and the data. The smallest is ranked first.
- **p value** tests whether the data could come from the distribution. Below 0.05 is usually taken to mean that they don't. With
  many rows, or values that were rounded a lot, even a good fit can have a small p value, so look at the graph as well. The
  smallest p value that can be shown is 0.0005.
- **AICc** also measures the fit, but counts against distributions with more parameters. Smaller is better. It can put them in
  another order.
- The graph shows the three that fit best, and the smooth curve if you chose it. With an overlay, each group gets a panel.

## Two variables

**Y** is the column to explain, and **X** the one that may explain it. Both can hold several columns, and then every Y is
analyzed with every X.

| Y | X | Report |
| --- | --- | --- |
| Continuous | Continuous | Line of fit, with the correlation, R², and a test and interval for each estimate |
| Continuous | Groups | Box plots, the mean of each group, a test that all the means are equal, and the difference between every pair of means |
| Groups | Groups | Stacked bars, counts, percents of each row, and tests that the columns are independent |
| Two groups | Continuous | Logistic regression: how the chance of the second group depends on X, with the odds ratio |

```fly
penguins = open("penguins.csv")
print(penguins.two_variable_analysis("body_mass_g", x: "species"))
```

```output
Two variable analysis of penguins

body_mass_g by species
----------------------

2 rows are left out because of a missing value.

Means
group      count     mean       sd  standard error  lower 95%  upper 95%
Adelie       151  3700.66  458.566         37.3176    3626.93    3774.40
Chinstrap     68  3733.09  384.335         46.6075    3640.06    3826.12
Gentoo       123  5076.02  504.116         45.4546    4986.03    5166.00

Test of equal means
     F  df between  df within  p value
317.57           2      189.5  <0.0001

Differences between means
group      minus      difference  standard error        t     df  p value  lower 95%  upper 95%
Adelie     Chinstrap    -32.4260         59.7064   -0.543  152.5   0.8502   -173.741    108.889
Adelie     Gentoo       -1375.35         58.8109  -23.386  249.6  <0.0001   -1514.02   -1236.69
Chinstrap  Gentoo       -1342.93         65.1028  -20.628  170.4  <0.0001   -1496.86   -1189.00

Welch's test, which lets the variances of the groups differ. The p values and intervals allow for comparing every pair (Games-Howell method).
```

If Y has more than two groups and X is continuous, swap them to compare the means of X between the groups.

**When comparing means, the variances of the groups** can differ, or are equal (`equal_variances: true`):

| Variances | All means | Each pair |
| --- | --- | --- |
| Can differ | Welch's test | Games-Howell method |
| Are equal | Analysis of variance | Tukey-Kramer method |

With two groups, the pair is compared with Welch's t test, or with the t test for equal variances. If the values of a
group don't vary at all, its mean can be compared only with equal variances.

### The distribution of each group

**When comparing means, fit distributions** (`distributions`) fits distributions to the values of each group. A panel beside the box
plots shows the one that fits each group best, and the smooth curve with dashes if you chose it. The tables rank and test the
distributions for each group, as for one variable. With an overlay, each group of the overlay gets a graph of its own. X can have
up to 12 groups.

### Curves and contours

**When Y and X are continuous, fit** (`fits`) chooses what is drawn through the points. Choose as many as you like:

| Fit | In a script | What it is |
| --- | --- | --- |
| Line | `"line"` | A straight line. This is chosen to begin with |
| Quadratic, Cubic, Quartic, Quintic | `"quadratic"`, `"cubic"`, `"quartic"`, `"quintic"` | A polynomial with powers up to 2, 3, 4 or 5 |
| Smoothing spline | `"spline"` | A smooth curve that follows the points. How smooth it is comes from the data |
| Bivariate normal | `"bivariate_normal"` | Ellipses that would hold 50%, 75%, 90% and 95% of the rows if both columns came from normal distributions together |
| Kernel density | `"kernel_density"` | Contours around the places with the most points, which hold 50%, 75%, 90% and 95% of the rows |

```fly
penguins = open("penguins.csv")
a = penguins.two_variable_analysis("body_mass_g", x: "flipper_length_mm", fits: {"line", "quadratic", "spline"})
fit = a.output_table("Fit")
print(fit.column_values("fit"), round(fit.column_values("adjusted_r_squared"), 3))
```

```output
{"Line", "Quadratic", "Smoothing spline"} {0.758, 0.774, 0.779}
```

- The table **Fit** has a row for each curve, so that they can be compared. The adjusted R squared counts against curves with more
  parameters.
- The powers of a polynomial are taken of the distance from the mean of X, which the equation shows, so the intercept is the height
  of the curve there. The test of the highest power says whether the curve is better than one with a power less.
- When a single polynomial is chosen, the graph shows its 95% confidence band.
- **Rows inside the contours** compares the percent of the rows inside each ellipse with what it should be. If they are far apart,
  the bivariate normal distribution doesn't suit the data.

## Linear model

A linear model explains one continuous column, **Y**, with several **X** columns at the same time. The effect of each X is worked
out with the others held still, which **Two variables** can't do, because it takes each X on its own. An X can be continuous or
groups. This is also called linear regression, or analysis of variance or covariance when some X are groups.

```fly
penguins = open("penguins.csv")
m = penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm", "sex"}, interactions: {"species", "sex"})
tests = m.output_table("Test of each term")
print(tests.column_values("term"))
print(round(tests.column_values("f"), 2))
```

```output
{"species", "flipper_length_mm", "sex", "species × sex"}
{76.47, 53.16, 154.41, 10.54}
```

### Terms

| Term | In the window | In a script | What it adds |
| --- | --- | --- | --- |
| A column by itself | **X** | `x: {"dose", "sex"}` | A straight line, or a level for each group |
| A square | **X²** | `squares: "dose"` | The effect of a continuous column may bend |
| An interaction | **X × X** beside each of the two columns | `interactions: {"dose", "sex"}` | The effect of one column may depend on the other |

- For several interactions, write a list of pairs: `interactions: {{"dose", "sex"}, {"dose", "age"}}`. In the window, press the two
  columns of each pair, one after the other. Pressing a pair again takes it off.
- **All** (`"all"`) squares every continuous X, or takes every pair.
- A square or an interaction always keeps the columns that it is made from.
- If the table was made as an [experimental design](experimental-designs.md), **Use its model** chooses the terms it was made for.
- In squares and interactions, a continuous column is measured from about its mean, and the report shows the number, as in
  `(dose - 20)²`. So the estimate of a column by itself is its effect near the mean of the others, and the terms overlap less.

### Reading the report

| Part | What it says |
| --- | --- |
| Actual against predicted values | The closer the points are to the line, the better the model fits |
| Residuals against predicted values | A residual is what the model leaves unexplained. The points should lie around 0 with no pattern. A bend suggests a missing square, and a fan shape that the spread is not the same everywhere |
| Normal plot of the residuals | The points should be near the line. If they are not, the p values and intervals of a small table are less reliable |
| Fit | R squared is the share of the variation that is explained. The adjusted one, and AICc (smaller is better), count against models with more parameters. Compare AICc only between models of the same rows |
| Analysis of variance | Tests whether the model explains anything at all |
| Test of each term | One test for each term, also when it is a column with many groups |
| Estimates | The size of each effect, with an interval |

**Test of each term** tests a term with all the other terms in the model (type III sums of squares). If a column is also in an
interaction or a square, its own test is about its effect at the mean of the other columns, so look at the interaction first.

**Variance inflation** says how much a term overlaps with the others. 1 is no overlap. Above 10, the report warns that the
estimates are unreliable, because the rows can hardly tell the terms apart. Predictions inside the data are still good.

**Compare each group with** (`compare_groups_with`) says what the estimates of groups mean. The report says which was used.

| Choice | In a script | The estimate of a group is its distance from |
| --- | --- | --- |
| Mean of the groups | `"mean"` | The mean of all the groups, each counted equally, so the estimates add up to 0 |
| First group | `"first"` | The first group, which has no line of its own, as R does. To change which is first, set the `order` of the column |

The fit, the test of each term and the predictions are the same for both.

### Effects that can't be told apart

Sometimes the rows can't settle an effect: a combination of groups has no rows, or one X can be worked out from others. Fly
never leaves a term out to get round this. The report says which terms can't be told apart and which combinations are empty, and
the effects that have no single answer get empty places. The other estimates, and the predictions that the rows do settle, are
given as usual.

### Predictions

Type values beside a column under **Predict at** (`predict`) to predict Y for them. Several values have commas between them, and
every combination is predicted. A continuous X without a value is put at about its mean, and groups without one are all predicted.

```fly
penguins = open("penguins.csv")
m = penguins.linear_model("body_mass_g", x: {"species", "flipper_length_mm"}, predict: {"species": "Gentoo", "flipper_length_mm": {210, 220}})
p = m.output_table("Predictions")
print(round(p.column_values("predicted")))
print(round(p.column_values("single_lower")), round(p.column_values("single_upper")))
```

```output
{4783, 5191}
{4041, 4449} {5526, 5932}
```

The interval of the **mean** is for the average of many rows with these values. The interval of **one row** is for a single new
row, so it is wider. The report warns when a value is outside the data.

**Predicted values and residuals** (`add_linear_model_columns`) adds both to the table as columns, for graphs and further work. Rows
that were excluded, or where Y is missing, get a predicted value too, if they have a value for every X.

## Overlay: the same analysis for each group

Put a column of groups on **Overlay** (`overlay`) to do the analysis for each group on its own. The groups are drawn together,
in colors of their own, and each table of results has a row for every group, so that they are easy to compare:

```fly
penguins = open("penguins.csv")
a = penguins.two_variable_analysis("body_mass_g", x: "flipper_length_mm", overlay: "sex")
fit = a.output_table("Fit")
print(fit.column_values("overlay"), round(fit.column_values("r_squared"), 3))
```

```output
{"female", "male"} {0.783, 0.749}
```

It works for one and two variables. In a linear model, put the column of groups on X instead. When Y and X are both groups, each group of the overlay gets a panel instead
of a color. Overlay can have up to 12 groups, and rows where it is missing are left out. The groups of the overlay are not
tested against each other. In `output_table`, the column that names them is always called `overlay`.

## Reading the results

- **p value**: how often chance alone would give a result at least this extreme, if the tested statement were true. Below
  0.0001 it is shown as `<0.0001`.
- **lower 95%** and **upper 95%**: an interval made in a way that holds the true value 95 times in 100.
- **Differences between means** are the first group minus the second. The p values and intervals already allow for the number
  of pairs that are compared.
- A number that is shown in full has no extra digits: 5166 is exact, and 5166.00 was rounded.

## Using the results

**Copy code** copies the line that makes the report. **Save web page** and **Save Markdown** keep it as a file.
**Open in GraphIt** opens a graph where you can change it and select rows in it.

`output_table` gives one of the tables in a report as a data table, with exact values:

```fly
penguins = open("penguins.csv")
for name in {"bill_length_mm", "bill_depth_mm", "flipper_length_mm"}
  a = penguins.two_variable_analysis(name, x: "sex")
  d = a.output_table("Differences between means")
  print(name, round(d.column_values("difference")[1], 2))
end
```

```output
bill_length_mm -3.76
bill_depth_mm -1.47
flipper_length_mm -7.14
```

If the analysis had several columns, the rows of all of them are in the table, and `section` says which each came from.
[Reports](reports.md) shows how to put several analyses together.

## How the results are worked out

| Result | Method |
| --- | --- |
| Interval and test of a mean | t distribution with n - 1 degrees of freedom |
| Interval of a percent | Wilson's method, without a continuity correction |
| Quantiles | Linear interpolation, the default in R (type 7) |
| Line of fit | Least squares. The residual sd divides by n - 2 |
| Linear model | Least squares, by a QR decomposition. Groups are coded so that their effects add up to 0. Each term has an F test with type III sums of squares |
| Variance inflation | 1 / (1 - R²) of a term's column on the others. For a term with several columns, the generalized factor of Fox and Monette (1992), with the root of its number of columns |
| AICc | From the normal likelihood, counting the residual sd as a parameter |
| Distributions | Maximum likelihood, so the sd of the normal distribution divides by n. Intervals are Wald intervals, worked out for the logarithm of parameters that must be above 0 |
| Goodness of fit | Anderson-Darling statistic. The p value comes from 2000 samples (of up to 100 values) drawn from the fitted distribution, each fitted again. They are always the same samples, so the p value doesn't change |
| Smooth curve | Normal kernel, with Silverman's rule for the bandwidth, the default in R |
| Smoothing spline | Natural cubic smoothing spline. Generalized cross-validation chooses the smoothness, with at most half as many parameters as X has different values |
| Contours of the bivariate normal | From the means, sds and correlation, and the chi-square distribution with 2 degrees of freedom |
| Kernel density in two directions | Normal kernel, with the normal reference rule for each bandwidth. The height of a contour is the density that its percent of the rows exceed |
| Pairs of means | The studentized range distribution, by numerical integration |
| Test of independence | Pearson's chi-square, without a continuity correction. For two groups by two, Fisher's exact test as well |
| Logistic regression | Maximum likelihood. The model has a likelihood ratio test, and the estimates have Wald tests and intervals |

The chi-square test is only roughly right when counts are small, so the report warns you when an expected count is below 5.
Logistic regression has no answer when a single value of X separates the two groups, and then the report says so.

The tests of Fly compare these results with those of R for data that come with it.
