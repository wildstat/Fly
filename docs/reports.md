# Reports

A report holds words, tables of results and graphs. Every [analysis](analysis.md) gives one. You can also make your own and
put analyses, graphs, tables and text in it:

```fly
penguins = open("penguins.csv")
r = report("Body mass of penguins")
r.add("Measured at Palmer Station. **Gentoo** penguins are the heaviest.")
r.add(penguins.two_variable_analysis("body_mass_g", x: {"species", "sex"}))
r.add(penguins.graph("species", y: "body_mass_g", overlay: "sex"))
r.add(penguins.summarize("body_mass_g", by: {"species", "sex"}))
r.save("body mass.md")
r.save("body mass.html")
```

## Commands

| Command | Does |
| --- | --- |
| `r.add(item)` | Puts text, a graph, a table or another report at the end |
| `r.save(path)` | Saves it as `.md` or `.html` |
| `r.show()` | Shows it in your web browser |
| `r.markdown()` | Gives the report as Markdown text |
| `r.output_table(title)` | Gives one of its tables of results as a data table, with exact values |

`print(r)` shows the words and tables as plain text.

- **Markdown** (`.md`) is plain text that many programs can read, and turn into Word or PDF files. The graphs are saved beside
  it, in a folder with the name of the report and `_pictures`. Keep the two together.
- **A web page** (`.html`) is one file with everything in it, which opens in any web browser. To make a PDF, print it from there.

Text that you add can use Markdown. In a web page, these work: `# Heading`, `- item`, `**bold**`, `*italic*` and
`` `code` ``. Anything else is shown as you wrote it.

A report keeps what it held when it was made, even if the data change later. A table that you add can have up to 1,000 rows.

## The same report every month

Put the steps in a script, and run it with `fly run` on any file:

```fly
data = open(arguments[1])
r = report("Monthly report")
for name in {"body_mass_g", "flipper_length_mm"}
  r.add(data.two_variable_analysis(name, x: "species"))
end
r.save("monthly report.html")
```

```
fly run monthly.fly january.csv
```

The window writes such a script for you: every report that you save adds its line to the script of what you have done.
