# Release notes

What is new in each version, newest first. Each new version needs a section here. GitHub puts that section on the
version's release page, as described in [How Fly is built](development.md#releasing-a-version).

## 0.18.0

**New in 0.18.0**

- **Design experiment** makes the standard experimental designs: full factorial, two-level fractional factorial, central composite and
  Box-Behnken, with replicates, center points and blocks. The result is a data table in random run order with empty columns for the
  results. What the design can tell apart is shown before the table is made.
- **Evaluate design** shows which effects of any table can't be told apart or are highly correlated, with a graph, how precise the
  estimates are, and how effects outside the model would bias them.
- **Linear model** has a button that uses the model that a design was made for.
- In a script, `full_factorial_design`, `fractional_factorial_design`, `fractional_factorial_sizes`, `response_surface_design` and
  `evaluate_design`. [Experimental designs](experimental-designs.md) explains them.

## 0.16.0

**New in 0.16.0**

- **Linear model** explains one continuous column with several others at the same time. They can be continuous or groups, with
  squares and interactions. The report has the fit, a test of each term, estimates with intervals, graphs of the residuals and a
  warning when columns overlap too much.
- Type values under **Predict at** to predict Y for them, with intervals. Predicted values and residuals can be added to the table.
- In a script, `linear_model` and `add_linear_model_columns`. [Analysis](analysis.md#linear-model) explains them.

**Fixed since 0.13.0**

- In GraphIt, a button pressed while the graph was being drawn again, such as after the window changed size, could be refused.

## 0.13.0

**New in 0.13.0**

- Each view shows only its own controls. The buttons for cells, rows, columns and new tables are shown only with the data table,
  and **Select rows where** only with the data table and GraphIt.
- The controls take less room, so more of the window is left for the data, the graph or the report. The settings of a graph or an
  analysis are now on the left, below the columns.
- The LLM's settings have a place of their own. Press **LLM settings** in the LLM panel. The rest of the time the panel is left
  to the conversation, with one line that says which LLM it is and what it sees.

**Changed since 0.12.4**

- To exclude rows that you selected in a graph, press **Data table** first. **Undo** and **Redo** are in every view.

## 0.12.4

**New in 0.12.4**

- Replacing values, adding a column and changing a text column to numbers now read decimal commas the way typing and pasting do.
  If `1,234` could be 1234 or 1.234, nothing is changed until you choose, and the window shows a button for each.
- `replace_values`, `add_column` and `set_column` have a `decimal_mark` setting.

**Changed since 0.12.3**

- A script in which one of these reads text such as `"1,234"` as a number, with nothing else to settle it, is now refused. Add
  `decimal_mark: "."` to get 1234.

## 0.12.3

**New in 0.12.3**

- You can type or paste numbers with a decimal comma into a table. `1,5` is read as one and a half.
- `1,234` could be 1234 or 1.234. Fly looks at the other values you pasted, and if they don't settle it, shows a button for each.
  Before, it became 1234 without a word.
- `set_cells` and `fill_cells` have a `decimal_mark` setting.

**Changed since 0.12.2**

- A script that puts the text `"1,234"` on its own in a column of numbers is now refused, and in an empty column it stays text.
  Add `decimal_mark: "."` to get 1234.

## 0.12.2

**New in 0.12.2**

- The LLM panel can use Claude, ChatGPT or Grok, each with your own API key from its company.
- An LLM can find a data file by its name. Scripts can too, with `find_files`.
- If a step fails or you stop it, you can carry on with the same conversation.
- Scripts can use empty text, which used to fail.
- The panel says where your key is saved.

**Removed since 0.11.0**

- Your company's own Claude service, and signing in to Claude in the browser. An API key is now the only way to connect.

## 0.11.0

**New in 0.11.0**

- The LLM panel can use Claude from a service that your own company runs. You fill in its address and the rest in the panel, and they stay on your computer.
