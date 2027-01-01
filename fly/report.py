"""Reports: words, output tables and graphs in order, which can be saved as Markdown or as a web page.

    OutputColumn, OutputTable   a table of results, with exact values and how to show them
    Report                      a title and the parts below it

Every analysis gives a Report, so they all look the same and can be put together. What is in a report stays as it was
when it was made, even if the data change later.
"""

import copy
import math
import re
import tempfile
import webbrowser
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path

from . import draw
from . import values as v
from .column import Column
from .commands import Command, code
from .errors import StatError, suggest

# How the values of an output column are shown, and the text of each
FORMATS = {
    "text": str,
    "count": lambda x: f"{x:,.0f}",
    "number": lambda x: _number(x),
    "statistic": lambda x: f"{x:,.2f}" if abs(x) >= 100 else f"{x:.3f}",  # a test statistic, such as t or F
    "df": lambda x: f"{x:,.0f}" if float(x).is_integer() else f"{x:,.1f}",
    "p_value": lambda x: "<0.0001" if x < 0.0001 else f"{x:.4f}",
    "percent": lambda x: f"{x:.1f}",
    "share": lambda x: f"{x:.4f}",  # from 0 to 1, such as R squared
}


def _number(x):
    """Six figures, or fewer if they say it exactly, so that 5166 means 5166 and 5166.00 was rounded."""
    short = draw.show_number(x)
    if float(x).is_integer() or not 1e-4 <= abs(x) < 1e9 or float(short.replace(",", "")) == x:
        return short
    return f"{x:,.{max(0, 5 - math.floor(math.log10(abs(x))))}f}" if abs(x) >= 10_000 else f"{x:.{5 - math.floor(math.log10(abs(x)))}f}"


ROWS_SHOWN = 1000  # of a data table that is put in a report


@dataclass(frozen=True)
class OutputColumn:
    """A column of an output table: its name for programs, how to show its values, and its heading for people."""

    name: str
    format: str = "number"
    heading: str = ""

    def __post_init__(self):
        if not self.heading:
            object.__setattr__(self, "heading", self.name.replace("_", " "))

    def show(self, value):
        if value is None:
            return ""
        return value if isinstance(value, str) else FORMATS[self.format](value)


@dataclass(frozen=True)
class OutputTable:
    """A table of results. rows holds a list of values for each row, in the order of the columns. None is an empty place."""

    title: str
    columns: tuple
    rows: tuple

    def __post_init__(self):
        rows = tuple(tuple(None if isinstance(x, float) and not math.isfinite(x) else x for x in r) for r in self.rows)
        object.__setattr__(self, "rows", rows)
        if any(len(r) != len(self.columns) for r in rows):
            raise ValueError(f"Every row of {self.title} needs {len(self.columns)} values.")

    def shown(self):
        """The values as text."""
        return [[c.show(x) for c, x in zip(self.columns, r)] for r in self.rows]

    def text(self):
        lines = [[c.heading for c in self.columns], *([_one_line(x) for x in r] for r in self.shown())]
        wide = [max(len(r[i]) for r in lines) for i in range(len(self.columns))]
        out = ["  ".join(x.ljust(w) if c.format == "text" else x.rjust(w) for x, w, c in zip(r, wide, self.columns)).rstrip()
               for r in lines]
        return "\n".join([self.title, *out] if self.title else out)

    def markdown(self):
        def line(cells):
            return "| " + " | ".join(cells) + " |"
        out = [f"**{safe(self.title)}**", ""] if self.title else []
        out += [line(safe(c.heading) for c in self.columns), line("---" if c.format == "text" else "---:" for c in self.columns)]
        return "\n".join(out + [line(map(safe, r)) for r in self.shown()])

    def html(self):
        def cell(tag, c, x):
            kind = "" if c.format == "text" else ' class="n"'
            return f"<{tag}{kind}>{escape(x)}</{tag}>"
        head = "".join(cell("th", c, c.heading) for c in self.columns)
        body = "".join("<tr>" + "".join(cell("td", c, x) for c, x in zip(self.columns, r)) + "</tr>" for r in self.shown())
        title = f"<caption>{escape(self.title)}</caption>" if self.title else ""
        return f"<table>{title}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    def describe(self):
        return {"kind": "table", "title": self.title, "columns": [{"name": c.name, "heading": c.heading} for c in self.columns],
                "rows": [list(r) for r in self.rows]}


@dataclass(frozen=True)
class Heading:
    text: str
    level: int = 2


@dataclass(frozen=True)
class Words:
    """A paragraph. Fly's own words are plain. Those that a person adds are Markdown."""

    text: str
    is_markdown: bool = False


@dataclass(frozen=True)
class Picture:
    """A graph. in_window says that GraphIt can open it, because it shows a table that is open.

    A graph that GraphIt can't make is an object with svg(dark) and origin, which is None.
    """

    graph: object
    title: str
    in_window: bool = True

    def svg(self, dark=False):
        from .graph import Drawing, Graph
        return Drawing(self.graph, dark=dark).picture() if isinstance(self.graph, Graph) else self.graph.svg(dark)


def output_table_of(table):
    """The values of a data table as an output table."""
    if table.row_count > ROWS_SHOWN:
        raise StatError(f'"{table.name}" has {table.row_count:,} rows, and a table in a report can have {ROWS_SHOWN:,}. '
                        "Make a smaller one with subset or summarize.")

    def one(c, x):
        if c.type == "number" and c.decimals is not None and x is not None:
            return v.show(x, c.decimals)
        return v.show(x) if c.type != "number" and x is not None else x
    columns = tuple(OutputColumn(c.name, "number" if c.type == "number" else "text", c.name) for c in table._state.columns)
    values = [[one(c, v.to_python(x)) for x in c.data] for c in table._state.columns]
    return OutputTable(table.name, columns, tuple(zip(*values)))


# ---------------------------------------------------------------- Markdown

def _one_line(text):
    return re.sub(r"\s+", " ", text)


def safe(text):
    """Text written so that Markdown shows it as it is."""
    text = re.sub(r"([\\`*<>\[\]|~#&$])", r"\\\1", _one_line(str(text)))
    text = re.sub(r"(?<![^\W_])_|_(?![^\W_])", r"\\_", text)  # an underscore inside a word means nothing in Markdown
    return re.sub(r"^(\s*)([-+](?=\s)|\d+(?=[.)]\s))", lambda m: m[1] + ("\\" + m[2] if m[2] in "-+" else m[2] + "\\"), text)


def markdown_to_html(text):
    """The parts of Markdown that reports need: headings, lists, bold, italic and code. Anything else is shown as written."""
    def inline(x):
        parts = re.split(r"`([^`]+)`", x)
        for i, part in enumerate(parts):
            part = escape(part)
            if i % 2:
                parts[i] = f"<code>{part}</code>"
                continue
            part = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", part)
            parts[i] = re.sub(r"\*(?=\S)(.+?)(?<=\S)\*", r"<em>\1</em>", part)
        return "".join(parts)
    out, words, items = [], [], []

    def finish():
        if words:
            out.append(f"<p>{inline(' '.join(words))}</p>")
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
        words.clear()
        items.clear()
    for line in text.splitlines():
        line = line.strip()
        if m := re.match(r"(#{1,6})\s+(.*)", line):
            finish()
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
        elif m := re.match(r"[-*+]\s+(.*)", line):
            if words:
                finish()
            items.append(m[1])
        elif not line:
            finish()
        elif items:
            items[-1] += " " + line
        else:
            words.append(line)
    finish()
    return "".join(out)


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body {{ font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; color: #1b2230;
  max-width: 1000px; margin: 32px auto; padding: 0 20px; }}
h1 {{ font-size: 24px; }} h2 {{ font-size: 19px; margin-top: 32px; }}
table {{ border-collapse: collapse; margin: 16px 0; font-variant-numeric: tabular-nums; }}
caption {{ text-align: left; font-weight: 600; padding-bottom: 4px; }}
th, td {{ padding: 3px 12px 3px 0; text-align: left; border-bottom: 1px solid #d5d9e0; }}
.n {{ text-align: right; }}
figure {{ display: inline-block; margin: 12px 8px 12px 0; }} svg {{ max-width: 100%; height: auto; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


# ---------------------------------------------------------------- the report

class Report:
    """Words, output tables and graphs in order. Make an empty one with fly.report(title); analyses give a full one."""

    def __init__(self, title, parts=(), origin=None, table=None, analysis=None):
        if not isinstance(title, str) or not title.strip():
            raise StatError("A report needs a title.")
        self.title, self.parts, self.origin = title.strip(), list(parts), origin
        self.table = table  # what was analyzed, if it is the result of an analysis
        self.version = table.version if table is not None else None
        self.analysis = analysis  # the name of the analysis and its settings
        self.log = None  # where to write down what is done to a report that a script puts together
        self.variable = None

    @property
    def code(self):
        """The line of Fly code that makes this report."""
        return self.origin

    @property
    def outdated(self):
        """Has the table that was analyzed changed since?"""
        return self.table is not None and self.table.version != self.version

    # ---- commands

    def add(self, item):
        """Put something at the end of the report.

        item: Text, which can use Markdown, or a graph, a table, or another report such as an analysis.
        """
        from .graph import Graph
        from .table import Table
        line = None
        if isinstance(item, Report):
            if item is self:
                raise StatError("A report can't be added to itself.")
            inside = [replace(x, level=min(x.level + 1, 6)) if isinstance(x, Heading) else x for x in item.parts]
            new, line = [Heading(item.title), *inside], item.variable or item.origin
        elif isinstance(item, Table):
            new, line = [output_table_of(item)], item.variable if item.workspace is not None else item.origin
        elif isinstance(item, Graph):
            frozen = copy.copy(item)
            frozen.table = copy.copy(item.table)
            new, line = [Picture(frozen, "Graph", in_window=item.table.workspace is not None)], item.origin
        elif isinstance(item, str):
            if not item.strip():
                raise StatError("There is no text to add.")
            new, line = [Words(str(item), is_markdown=True)], code(str(item))
        else:
            raise StatError("A report can hold text, graphs, tables and other reports.")
        self.parts += new
        if self.log is not None:
            self._warn_of_changes(self.log, item)
            self.log.append(f"{self.variable}.add({line})")
        return self

    def output_table(self, title):
        """One of the report's tables of results as a data table, with exact values, for further work.

        If several parts of the report have a table with this title, their rows are put together. The column called
        section says which part each row came from.

        title: The title of the table, such as "Estimates".
        """
        from .table import Table, _guess_type
        found, section, titles = [], self.title, {}
        for x in self.parts:
            if isinstance(x, Heading):
                section = x.text
            elif isinstance(x, OutputTable):
                titles[x.title] = None
                if x.title == title:
                    found.append((section, x))
        if not found:
            has = f" It has: {', '.join(titles)}." if titles else " It has no tables."
            raise StatError(f'This report has no table called "{title}".{suggest(title, titles)}{has}')
        names = list(dict.fromkeys(c.name for _, t in found for c in t.columns))
        formats = {c.name: c.format for _, t in found for c in t.columns}
        values = {n: [] for n in names}
        for _, t in found:
            for r in t.rows:
                row = dict(zip((c.name for c in t.columns), r))
                for n in names:
                    values[n].append(row.get(n))
        sections = [s for s, t in found for _ in t.rows]
        made = [Column(Table._clear("section", names), "text", v.to_array(sections, "text"))]
        for n in names:
            type = "text" if formats[n] == "text" else _guess_type(values[n])
            if type == "text":
                values[n] = [None if x is None else x if isinstance(x, str) else v.show(x) for x in values[n]]
            made.append(Column(n, type, v.to_array(values[n], type)))
        out = Table(title, made)
        made_by = self.variable or self.origin
        if made_by and not self.outdated:  # otherwise the script has to hold the values themselves
            out.origin = f"{made_by}.output_table({code(title)})"
        return out

    def markdown(self):
        """The report as Markdown text. Graphs are named but not included; save keeps them as pictures."""
        return self._markdown(lambda i, p: f"*{safe(p.title)}*")

    def save(self, path):
        """Save the report, replacing any file already there.

        path: Where to save. The name must end in .md for Markdown, with the graphs as pictures in a folder beside it,
            or in .html for a web page with everything in one file.
        """
        ending = str(path).lower().rpartition(".")[2] if isinstance(path, (str, Path)) else ""
        if ending not in ("md", "html"):
            raise StatError("Reports are saved as Markdown or as a web page, so the file name must end in .md or .html.")
        to = Path(path).expanduser()
        try:
            if ending == "html":
                to.write_text(PAGE.format(title=escape(self.title), body=self.html()), encoding="utf-8")
            else:
                folder, pictures = to.with_name(to.stem + "_pictures"), {}

                def place(i, picture):
                    name = f"graph_{i}.svg"
                    pictures[name] = picture.svg()
                    return f"![{safe(picture.title)}](<{folder.name}/{name}>)"
                text = self._markdown(place)
                if pictures:
                    folder.mkdir(exist_ok=True)
                    for name, svg in pictures.items():
                        (folder / name).write_text(svg, encoding="utf-8")
                to.write_text(text, encoding="utf-8")
        except OSError as e:
            raise StatError(f'Can\'t save "{path}": {e.strerror}.') from None
        log = self.log if self.log is not None else self.table.log if self.table is not None else None
        if log is not None:
            self._warn_of_changes(log, self)
            log.append(f"{self.variable or self.origin}.save({code(str(path))})")
        return self

    def show(self):
        """Show the report in your web browser."""
        with tempfile.NamedTemporaryFile("w", suffix=".html", prefix="fly-report-", delete=False, encoding="utf-8") as f:
            f.write(PAGE.format(title=escape(self.title), body=self.html()))
        webbrowser.open(Path(f.name).as_uri())
        return self

    @staticmethod
    def _warn_of_changes(log, item):
        """Say so in the script if running it again would give other results than this report holds."""
        if isinstance(item, Report) and item.outdated:
            log.append(f'# "{item.table.name}" changed after the next analysis was made, so this line may now give other results.')

    # ---- ways to write it

    def _markdown(self, place):
        out, i = [f"# {safe(self.title)}"], 0
        for x in self.parts:
            if isinstance(x, Heading):
                out.append(f"{'#' * x.level} {safe(x.text)}")
            elif isinstance(x, Words):
                out.append(x.text.strip("\n") if x.is_markdown else safe(x.text))
            elif isinstance(x, Picture):
                i += 1
                out.append(place(i, x))
            else:
                out.append(x.markdown())
        return "\n\n".join(out) + "\n"

    def html(self, dark=False):
        """The report as HTML, without the head of a page."""
        out, i = [f"<h1>{escape(self.title)}</h1>"], 0
        for x in self.parts:
            if isinstance(x, Heading):
                out.append(f"<h{x.level}>{escape(x.text)}</h{x.level}>")
            elif isinstance(x, Words):
                out.append(markdown_to_html(x.text) if x.is_markdown else f"<p>{escape(x.text)}</p>")
            elif isinstance(x, Picture):
                # each picture names its own clip paths, which must differ within one page
                svg = re.sub(r'(<clipPath id="|clip-path="url\(#)', rf"\g<1>r{i}-", x.svg(dark))
                out.append(f'<figure data-graph="{i}">{svg}</figure>')
                i += 1
            else:
                out.append(x.html())
        return "\n".join(out)

    @property
    def pictures(self):
        return [x for x in self.parts if isinstance(x, Picture)]

    def text(self):
        out = [self.title]
        for x in self.parts:
            if isinstance(x, Heading):
                out.append(f"{x.text}\n{'-' * len(x.text)}")
            elif isinstance(x, Words):
                out.append(x.text.strip("\n"))
            elif isinstance(x, OutputTable):
                out.append(x.text())
        return "\n\n".join(out)

    def __repr__(self):
        return self.text()

    def _repr_html_(self):
        return self.html()

    def describe(self):
        """The whole report for other programs."""
        def one(x):
            if isinstance(x, Heading):
                return {"kind": "heading", "text": x.text, "level": x.level}
            if isinstance(x, Words):
                return {"kind": "text", "text": x.text}
            if isinstance(x, Picture):
                return {"kind": "graph", "title": x.title, "svg": x.svg(), "code": x.graph.origin}
            return x.describe()
        return {"title": self.title, "code": self.origin, "markdown": self.markdown(), "parts": [one(x) for x in self.parts]}


REPORT_COMMANDS = {name: Command(getattr(Report, name), "Reports", kind) for name, kind in
                   (("add", "other"), ("output_table", "query"), ("markdown", "query"), ("save", "other"), ("show", "other"))}
