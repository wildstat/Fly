# Release notes

What is new in each version, newest first. Each new version needs a section here. GitHub puts that section on the
version's release page, as described in [How Fly is built](development.md#releasing-a-version).

## 0.12.5

**New in 0.12.5**

- `number` reads decimal commas in formulas and scripts: `number("1,5")` is 1.5. To name the decimal mark, write
  `number(price, ",")` or `number(price, ".")`.
- `fly run` writes Fly's notes, such as that a column was kept as text, to the error stream. They used to be left out.

**Changed since 0.12.4**

- `number("1,234")` is now missing, with a message, because it could be 1234 or 1.234. It used to be 1234. Formulas and scripts
  that rely on that need `number(price, ".")`.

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
