# Using Fly from other software

## Web API

`fly api` starts a server that other programs on the same computer can use, in any programming language. It shows an address
and a token. Send the token with every request, in the `X-Fly-Token` header. `--port` and `--token` set your own.

```
fly api --port 8765 --token my-secret

curl -H "X-Fly-Token: my-secret" http://127.0.0.1:8765/api/open -d '{"path": "/data/penguins.csv"}'
curl -H "X-Fly-Token: my-secret" http://127.0.0.1:8765/api/tables/penguins/summarize \
     -d '{"columns": "body_mass_g", "by": "species"}'
```

**Every command is an address.** To run `penguins.summarize(...)`, send its settings as JSON to
`/api/tables/penguins/summarize`. The names are those in the [reference](reference.md). Name the table by its name or its
variable.

| Request | Does |
| --- | --- |
| `POST /api/open` | Open a file. Settings as for `open` |
| `POST /api/tables` | Make a table: `{"name": "t", "columns": {"x": [1, 2]}}` |
| `POST /api/tables/NAME/COMMAND` | Run a command. The answer is in `result` |
| `POST /api/tables/NAME/graph` | Make a graph. `result` has the picture as `svg`, the `code` that makes it, and `details` such as the line of fit |
| `POST /api/tables/NAME/save_graph` | Save a graph: its settings, and the `path`. With `"replace": false`, a file already there is kept and `saved` is false |
| `POST /api/tables/NAME/one_variable_analysis` | Analyze columns. So does `two_variable_analysis`. `result` has the report as `markdown`, and as `parts`: each has a `kind` ("heading", "text", "table" or "graph"), and a table has its `title`, `columns` and exact `rows` |
| `POST /api/tables/NAME/save_report` | Save an analysis: `{"analysis": "one_variable_analysis", "settings": {"columns": "sex"}, "path": "sex.md"}`. `replace` works as for `save_graph` |
| `GET /api/tables` | Every open table and its columns |
| `GET /api/tables/NAME` | One table |
| `GET /api/tables/NAME/rows?start=1&count=100` | Values, at most 10,000 rows at a time |
| `POST /api/run` | Run a script: `{"script": "..."}`. Answers with `output`, `error` and `line`. The output has what was printed, and the value of any line that is just a value. If the last such value was a graph, `graph` has its table and settings, and if it was an analysis, `analysis` does |
| `POST /api/stop` | Stop the script that is running |
| `GET /api/script` | The script of everything done so far |
| `POST /api/save_script` | Save that script: `{"path": "..."}` |
| `GET /api/files?folder=PATH` | The folders, and the files that can be opened, in a folder. Without `folder`, the folder a file was last opened from |
| `GET /api/places` | Where looking for a file can begin: your home folder and the top of each disk |
| `GET /api/commands` | Every command, setting and function, for programs that look them up |
| `POST /api/quit` | Stop the server |

### LLM

These let a program [use an LLM](llm.md) as the window does. Each answers with everything about the conversation: the
choices, `state` ("ready", "working" or "waiting"), where the `key` is kept but never the key itself, and `events`, which
holds each request, step, reply and problem.

| Request | Does |
| --- | --- |
| `GET /api/llm` | How the conversation is going. Ask again until `state` is "ready" |
| `POST /api/llm/ask` | Send a request: `{"request": "..."}`. Answers at once, while the LLM works |
| `POST /api/llm/answer` | Agree to a step that is waiting, or don't: `{"step": 2, "agree": true}`, with the `number` of the step |
| `POST /api/llm/stop` | Stop |
| `POST /api/llm/new` | Start a new conversation |
| `POST /api/llm/settings` | Change `provider`, `model`, `connect_with`, `share` or `ask_first` |
| `POST /api/llm/key` | Save a key: `{"provider": "claude", "key": "..."}`. An empty key removes it |
| `POST /api/llm/service` | Say how to reach a company's own service: `{"provider": "company_claude", "address": "https://..."}`, with `key_header`, `token_script`, `script_variables` and `models` if needed. `service` in `GET /api/llm` has the present ones |
| `POST /api/llm/sign_in` | Open the browser for signing in: `{"provider": "claude"}`. Answers at once. Look at `sign_in` in `GET /api/llm` until its `state` is "signed_in", or its `problem` says why not |
| `POST /api/llm/cancel_sign_in` | Stop waiting for the person to sign in |
| `POST /api/llm/sign_out` | End the sign-in |
| `GET /api/llm/sent` | Everything sent to the provider, as `text` |

### Answers

In JSON, missing is `null` and a date is text such as `"2026-01-31"`. A condition is plain text: `{"rows": "age > 30"}`.
To replace a missing value with `replace_values`, use the name `""`.

A mistake gives status 400, or 404 for something that doesn't exist, with `{"error": "the reason"}`. Nothing has changed.
Requests run one at a time.

The server only answers programs on the same computer. Anyone with the token can read and write files as you, so keep it
private.

The window uses this same API. A program that has the window's address and token can work on the same tables, and the window
shows its changes.

## Python

```python
import fly

penguins = fly.open(fly.sample())
penguins.exclude_rows("is_missing(sex)")
summary = penguins.summarize("body_mass_g", by="species")
print(summary.column_values("body_mass_g_mean"))   # a list, with None for missing
print(summary.array("body_mass_g_mean"))           # a NumPy array

picture = penguins.graph("species", y="body_mass_g").svg()   # .save("mass.svg") writes it to a file

report = fly.report("Penguins")
analysis = penguins.two_variable_analysis("body_mass_g", x="species")
report.add("Body mass differs between species.").add(analysis)
text = report.markdown()                                     # .save("penguins.md") writes it to a file, with its graphs
print(analysis.output_table("Means").array("mean"))          # exact values, not rounded ones

people = fly.table("people", {"age": [34, 51, None], "sex": ["F", "M", "F"]})
result = fly.run("older = people.subset(age > 40)", {"people": people})
print(result["older"])
```

Commands have the same names and settings as in the Fly language. Conditions and formulas are ordinary text. Problems raise
`fly.StatError`.
