"""Writes docs/reference.md from the commands themselves, so it can't go out of date.

    python tools/write_reference.py
"""

from pathlib import Path

from fly import formula as fx
from fly import language, stats
from fly.commands import COMMANDS

TARGET = Path(__file__).parent.parent / "docs" / "reference.md"


def entry(name, info, table=False):
    settings = ", ".join(p["name"] if p["required"] else f"{p['name']}: {language.default_text(p['default'])}" for p in info.parameters)
    out = [f"### {name}", "", f"`{'table.' if table else ''}{name}({settings})`", "", info.summary, ""]
    for d in info.details:
        out += [d.replace("\n", " "), ""]
    if info.parameters:
        out += ["| Setting | Meaning |", "| --- | --- |"]
        out += [f"| `{p['name']}`{'' if p['required'] else ' (optional)'} | {p['description'].replace('|', chr(92) + '|')} |" for p in info.parameters]
        out.append("")
    return out


def reference():
    out = ["# Reference", "", "Written by `tools/write_reference.py` from the program itself. Do not edit it by hand.", "",
           "## Table commands", "", "The same commands work in the window, in scripts, in Python and through the web API.", ""]
    groups = list(dict.fromkeys(c.group for c in COMMANDS.values()))
    for g in groups:
        out += [f"## {g}", ""]
        for name, c in COMMANDS.items():
            if c.group == g:
                out += entry(name, c, table=True)
    out += ["## Facts about a table", "", "These are written without brackets, such as `penguins.row_count`.", "",
            *[f"- `{f}`" for f in language.FACTS], "", "## Functions for scripts", "",
            "### print", "", "`print(value, value, ...)`", "", "Show values on one line.", ""]
    for name, (_, c) in language.BUILTINS.items():
        out += entry(name, c)
    out += ["## Functions for formulas and scripts", ""]
    for g in dict.fromkeys(f.group for f in fx.FUNCTIONS.values()):
        out += [f"### {g}", "", "| Function | Result |", "| --- | --- |"]
        out += [f"| `{f.signature}` | {f.description} |" for f in fx.FUNCTIONS.values() if f.group == g] + [""]
    out += ["## Statistics", "", "| Name | Meaning |", "| --- | --- |", *[f"| `{k}` | {d} |" for k, (d, _) in stats.STATISTICS.items()]]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    TARGET.write_text(reference(), encoding="utf-8")
