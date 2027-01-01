# Experimental designs

An experimental design is a plan of runs: which settings of the factors to try, and in which order. A good one answers its
questions with few runs. Fly makes the standard designs found in textbooks, and shows what a design can tell apart before you
do a single run.

- **Design experiment** makes a design, as an ordinary data table with an empty column for each result.
- **Evaluate design** shows what any table can tell apart, also one that was not made in Fly.

## Make a design

In the window, press **Design experiment**. It works before any table is open.

1. Press the type of design.
2. Give each factor a name, and press **Continuous** for amounts or **Groups** for names. Write its settings with commas between
   them, such as `150, 200`.
3. Choose the other settings. The evaluation of the design on the right changes with each choice.
4. Press **Make the table**. Do the runs in the order of the table, and type the results in the empty column.

In a script:

```fly
trial = fractional_factorial_design({"Temperature": {150, 200}, "Pressure": {10, 30}, "Time": {20, 60}, "Catalyst": {"A", "B"}}, runs: 8, responses: "Yield", seed: 7, name: "Trial")
print(trial)
print(trial.evaluate_design())
```

Numbers make a continuous factor, and text makes groups. To treat numbers as groups, write them in quotes: `{"1", "2"}`.

### Which design to use

| Design | Command | Use it when |
| --- | --- | --- |
| Full factorial | `full_factorial_design` | There are few factors, or you need every interaction. Each factor can have its own number of settings |
| Fractional factorial | `fractional_factorial_design` | There are many factors, and you want to find the important ones with few runs. Each factor has two settings |
| Central composite | `response_surface_design` | The important factors are known and continuous, and you want the best settings. It shows how the response bends |
| Box-Behnken | `response_surface_design(..., design: "box_behnken")` | The same, when runs with every factor at an extreme together are impossible or risky. Each factor has three settings |

### Fractions and resolution

A fraction does only part of the combinations, so some effects can't be told apart. The **resolution** says how bad that is:

| Resolution | Means |
| --- | --- |
| III | No main effect is mixed up with another one, but some are mixed up with interactions of two factors |
| IV | Main effects are clear of interactions of two factors, but some of these interactions are mixed up with each other |
| V or more | Main effects and interactions of two factors are all clear of each other |

Each number of runs in the window shows its resolution below it. In a script:

```fly
print(fractional_factorial_sizes(5).column_values("resolution"))
```

```output
{"III", "V"}
```

There are fractions for 3 to 15 factors, with 4 to 128 runs. For each size Fly uses the standard fraction, which has *minimum
aberration*: the highest resolution, and then as few effects mixed up at that level as possible.

### Central composite designs

A central composite design has three parts: a **cube**, which is a two-level factorial at the low and high of each factor;
two **axial points** for each factor, with the others at their middle; and **center points**. With 5 factors or more the cube is
a fraction of resolution V or higher. There can be 2 to 8 factors. The model has all main effects, interactions of two factors and
squares.

| Axial points | Where they are |
| --- | --- |
| Rotatable (`"rotatable"`) | Outside the low and high. Predictions are equally precise in every direction from the center |
| On the faces (`"face"`) | At the low and high. Use this if a setting can't go further |
| For the blocks (`"orthogonal_blocks"`) | Where the blocks don't affect the estimates of the other effects |
| A number | This far from the center, where the low and high are at 1 |

Look at the settings in the report before you make the table. If rotatable axial points need a setting that can't be done, use the
faces or a Box-Behnken design. Axial settings are rounded to what can be set, such as 139.64 for a range of 150 to 200.

### Replicates, center points and blocks

- **Replicates** repeat every run of the design except the center points.
- **Center points** have every continuous factor halfway between its low and high. In a two-level design they show whether the
  response bends, though not which factor does it. Their repeats estimate the error. The number is for each block, and groups get
  this many for each combination of their settings. Response surface designs have 4 unless you say otherwise.
- **Blocks** hold runs done under the same conditions, such as on the same day. If there are enough replicates, each block holds
  whole ones. If not, two-level designs are split so that as little as possible is mixed up with the blocks, and the report says what.
  No main effect ever is. In a central composite design the axial points are the last block. Fly says which numbers of blocks a
  design can have.

### Order and seed

The order of the runs is random within each block, so that a slow change over time doesn't look like the effect of a factor. The
**seed** is a number that settles the order: the same seed gives the same order, on any computer. Fly always writes it in the script.
**Standard order** is the order that textbooks use.

### The table

| Column | Holds |
| --- | --- |
| Standard order | The place of the run in the textbook order |
| Run order | The order to do the runs in |
| Block | The number of the block, if there are any |
| One for each factor | Its setting, in real units |
| One for each response | Nothing yet |

The table remembers that it is a design, and the model it was made for, also in a `.flytable` file. When the results are in, press
**Linear model** and then **Use its model**. In a script, name the columns yourself: see [Linear model](analysis.md#linear-model).

## Evaluate a design

Press **Evaluate design**. For a design made in Fly the factors and the model are already chosen, and **Use its model** brings them
back. For any other table, press **Factor** beside each factor, and choose the squares and interactions of the model as for a
[linear model](analysis.md#linear-model). Results are not needed.

```fly
d = table("Runs", {"a": {-1, 1, -1, 1}, "b": {-1, -1, 1, 1}, "c": {1, -1, -1, 1}})
r = d.evaluate_design({"a", "b", "c"})
print(r.output_table("Effects that can't be told apart").column_values("mixed_up_with"))
```

```output
{"b × c", "a × c", "a × b"}
```

### Reading the report

Main effects, interactions of two factors and squares are all looked at, whether they are in the model or not. Squares are looked at
only for continuous factors with three different settings or more.

| Part | What it says |
| --- | --- |
| Design | How the design was made: its resolution, its generators, and where its axial points are |
| Runs | How many parameters the model has, how many these runs can estimate together, and how many runs are left to estimate the error. *From repeats* counts those that come from doing the same run again |
| Effects that can't be told apart | Effects that are completely mixed up, or *aliased*. Whichever of them is real, the results would be the same |
| Correlations between effects | How strongly the effects of each kind are correlated. 0 means that they don't disturb each other |
| The graph | The size of the correlation of every pair of effects. Darker is stronger, and a cross marks a pair that can't be told apart. With more than 40 effects the names are left out, and with more than 150 only the effects in the model are drawn |
| Highly correlated effects | The pairs at or above a limit, strongest first. The limit is 0.5 unless you change it |
| Precision of the estimates | The relative standard error, to multiply by the standard deviation of a single run, and the variance inflation |
| Bias from effects outside the model | The *alias matrix*: how far an estimate is off if an effect that was left out is real |
| Relative variance of the predictions | How precise predictions are at the center, on average and at their worst |

- **The limit of 0.5** is a place to start looking, not a rule. At 0.5, a quarter of the variation of one effect could be explained by
  the other.
- **Coded factors.** All of these numbers are for factors that run from -1 at their low to 1 at their high. For a table that was not
  made as a design the lowest and highest settings are used, or those you give: `evaluate_design({"a": {150, 200}})`.
- **Factors with three or more groups** have several columns in the model. Their correlation with another effect is the largest that any
  comparison of the groups has, so it has no sign. Their standard error and bias are the largest of the groups.
- **More effects than runs.** A design with more parameters than runs is *supersaturated*. The evaluation says so, and shows the
  correlations, but the effects can't all be estimated together.
- **Lost runs.** Excluded rows are left out. Press **Response** beside the results to use only the runs that have one, and see what
  can still be estimated.

## How the results are worked out

| Part | Method |
| --- | --- |
| Two-level fractions | The fractions of minimum aberration listed by Chen, Sun and Wu (1993), and for 128 runs by the R package FrF2, with the generators of Box, Hunter and Hunter (2005) and Montgomery (2012) where they give them |
| Blocks of two-level designs | Chosen by searching for the split that mixes up the fewest interactions of two factors with the blocks, then the fewest of three, and so on |
| Central composite | Box and Wilson (1951). Rotatable and blocked axial points are from Box and Hunter (1957) |
| Box-Behnken | The designs and blocks of Box and Behnken (1960), for 3 to 7 factors |
| Correlation of effects with several columns | The first canonical correlation (Hotelling, 1936) |
| Bias from effects outside the model | The alias matrix of Box and Wilson (1951) |
| Variance inflation | As for a [linear model](analysis.md#linear-model) |
| Average variance of the predictions | The exact average over every setting from low to high, with each group counted equally and for the average of the blocks |

The tests compare the designs and their alias tables with published ones, and the numbers with R and its packages FrF2 and rsm.

- Box, G. E. P. and Behnken, D. W. (1960). Some new three level designs for the study of quantitative variables. *Technometrics* 2.
- Box, G. E. P. and Hunter, J. S. (1957). Multi-factor experimental designs for exploring response surfaces. *Annals of Mathematical Statistics* 28.
- Box, G. E. P., Hunter, J. S. and Hunter, W. G. (2005). *Statistics for Experimenters*, 2nd edition. Wiley.
- Box, G. E. P. and Wilson, K. B. (1951). On the experimental attainment of optimum conditions. *Journal of the Royal Statistical Society B* 13.
- Chen, J., Sun, D. X. and Wu, C. F. J. (1993). A catalogue of two-level and three-level fractional factorial designs with small runs. *International Statistical Review* 61.
- Hotelling, H. (1936). Relations between two sets of variates. *Biometrika* 28.
- Montgomery, D. C. (2012). *Design and Analysis of Experiments*, 8th edition. Wiley.

## Not there yet

Split-plot designs, Plackett-Burman designs, mixtures, combinations that are not allowed, optimal designs, covering arrays, and
choosing a model for a supersaturated design.
