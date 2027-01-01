"""The web API, which other programs and the Fly window both use.

The server only listens on this computer, and every request must carry the
token that was made when it started.
"""

import datetime as dt
import json
import os
import secrets
import string
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import numpy as np

from . import __version__, designs, file_search, language, llm_keys, stats
from . import formula as fx
from . import values as v
from .commands import COMMANDS, bind
from .errors import StatError, suggest
from .graph import GRAPH_COMMANDS, GRAPH_TYPES, STATISTICS, Drawing, Graph
from .llm import ASK_FIRST, SHARE, Conversation, analysis_for_window, graph_for_window, provider_called
from .report import REPORT_COMMANDS, Report
from .settings import read_settings, write_setting
from .table import Table

GUI = Path(__file__).parent / "gui"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/graph.js": ("graph.js", "text/javascript"),
          "/analysis.js": ("analysis.js", "text/javascript"), "/model.js": ("model.js", "text/javascript"),
          "/design.js": ("design.js", "text/javascript"),
          "/llm.js": ("llm.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
SAMPLE = str(file_search.SAMPLE)
MAX_ROWS = 10_000
MAX_BODY = 200_000_000


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def plain(value):
    """Prepare any value for JSON. Dates become text; whole numbers lose their .0."""
    if isinstance(value, Table):
        return table_info(value) if value.workspace else {
            "columns": [{"name": c.name, "type": c.type} for c in value._state.columns],
            "rows": rows_of(value, 0, value.row_count)}
    if isinstance(value, Graph):
        return value.describe()
    if isinstance(value, Report):
        return plain(value.describe())
    if isinstance(value, dict):
        return {str(k) if k is not None else "": plain(x) for k, x in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(x) for x in value]
    if isinstance(value, dt.date):
        return v.show(value)
    if isinstance(value, float):
        return int(value) if value.is_integer() and abs(value) < 1e15 else value
    return value


def rows_of(table, start, stop):
    columns = [[plain(v.to_python(x)) for x in c.data[start:stop]] for c in table._state.columns]
    return [list(r) for r in zip(*columns)] if columns else [[] for _ in range(start, min(stop, table.row_count))]


def table_info(t):
    s = t._state
    return {"name": t.name, "variable": t.variable, "rows": t.row_count, "selected": int(s.selected.sum()),
            "excluded": int(s.excluded.sum()), "can_undo": t.can_undo, "can_redo": t.can_redo, "version": t.version,
            "unsaved": t.unsaved, "design": plain(t.design),
            "notes": t.notes, "unclear": t.unclear, "columns": [plain(t.column_settings(c.name)) for c in s.columns]}


def catalogue():
    """Everything the software can do, for programs that want to look it up."""
    return {"version": __version__,
            "commands": [plain(c.describe()) for c in COMMANDS.values()],
            "graph_commands": [plain(c.describe()) for c in GRAPH_COMMANDS.values()],
            "report_commands": [plain(c.describe()) for c in REPORT_COMMANDS.values()],
            "graph_types": [{"name": k, "description": d} for k, d in GRAPH_TYPES.items()], "graph_statistics": list(STATISTICS),
            "functions": [plain(c.describe()) for _, c in language.BUILTINS.values()],
            "formula_functions": [{"name": f.name, "signature": f.signature, "group": f.group,
                                   "description": f.description} for f in fx.FUNCTIONS.values()],
            "statistics": [{"name": k, "description": d} for k, (d, _) in stats.STATISTICS.items()],
            "llm_share": [{"name": k, "description": d} for k, d in SHARE.items()],
            "llm_ask_first": [{"name": k, "description": d} for k, d in ASK_FIRST.items()]}


class Session:
    """One workspace, shared by everything connected to the server."""

    def __init__(self, remember=False):
        self.output = []
        self.remember = remember  # keep the folder that Open starts in for next time
        self.open_folder = read_settings().get("open_folder") if remember else None
        self.interpreter = language.Interpreter(write=self.output.append)
        self.workspace = self.interpreter.workspace
        self.lock = threading.RLock()
        self.llm = self.interpreter._llm = Conversation(self.interpreter, remember)
        self.llm.lock, self.llm.after_step = self.lock, self.note_folder

    # ---- what each address does

    def get(self, parts, query):
        match parts:
            case ["commands"]:
                return catalogue()
            case ["state"]:
                return {"tables": [table_info(t) for t in self.workspace.tables], "script": self.short_script(),
                        "folder": os.getcwd()}
            case ["script"]:
                return {"script": self.workspace.script}
            case ["files"]:
                return folder(query["folder"]) if "folder" in query else self.start_folder()
            case ["places"]:
                return places()
            case ["tables"]:
                return [table_info(t) for t in self.workspace.tables]
            case ["tables", name]:
                return table_info(self.find(name))
            case ["tables", name, "rows"]:
                t = self.find(name)
                start, count = number(query, "start", 1), number(query, "count", 100)
                if start < 1 or not 0 <= count <= MAX_ROWS:
                    raise Problem(400, f"start must be at least 1, and count from 0 to {MAX_ROWS}.")
                stop, s = start - 1 + count, t._state
                return {"start": start, "columns": t.column_names, "rows": rows_of(t, start - 1, stop),
                        "selected": (np.flatnonzero(s.selected[start - 1:stop]) + start).tolist(),
                        "excluded": (np.flatnonzero(s.excluded[start - 1:stop]) + start).tolist()}
        raise Problem(404, "There is nothing at this address.")

    def get_llm(self, parts):
        """What the LLM is doing. This and the next are answered while a step is running, so that it can be watched and stopped."""
        match parts:
            case []:
                return self.llm.describe()
            case ["sent"]:
                return {"text": self.llm.sent_text}
        raise Problem(404, "There is nothing at this address.")

    def post_llm(self, parts, body):
        def only(*names):
            for k in body:
                if k not in names:
                    raise Problem(400, f'There is no setting called "{k}" here.{suggest(k, names)}')
            return [body.get(k) for k in names]
        match parts:
            case ["settings"]:
                provider, model, share, ask_first = only("provider", "model", "share", "ask_first")
                self.llm.set(provider=provider, model=model, share=share, ask_first=ask_first)
            case ["key"]:
                provider, key = only("provider", "key")
                provider = provider_called(provider)
                self.llm.save_key(provider, key) if key else llm_keys.remove_key(provider)
            case ["ask"]:
                self.llm.start(*only("request"))
            case ["answer"]:
                self.llm.answer(*only("step", "agree"))
            case ["stop"]:
                self.llm.stop()
            case ["new"]:
                self.llm.start_again()
            case _:
                raise Problem(404, "There is nothing at this address.")
        return self.llm.describe()

    def post(self, parts, body):
        try:
            return self.change(parts, body)
        finally:
            self.note_folder()

    def note_folder(self):
        """Make Open start where a file was last opened from. The sample data doesn't count."""
        path, self.workspace.last_opened = self.workspace.last_opened, None
        if path and os.path.dirname(path) not in (SAMPLE, self.open_folder):
            self.open_folder = os.path.dirname(path)
            if self.remember:
                write_setting("open_folder", self.open_folder)

    def start_folder(self):
        """The folder that Open starts in, if it can still be looked in."""
        if isinstance(self.open_folder, str):
            try:
                return folder(self.open_folder)
            except Problem:
                pass
        return folder(os.getcwd())

    def change(self, parts, body):
        match parts:
            case ["open"]:
                return plain(self.built_in("open", body))
            case ["tables"]:
                return plain(self.built_in("table", body))
            case ["designs", name]:
                return plain(self.built_in(self.design_function(name, more=("fractional_factorial_sizes",)), body))
            case ["draw_design"]:
                return self.draw_design(body)
            case ["save_script"]:
                return plain(self.built_in("save_script", body)) or {}
            case ["run"]:
                if not isinstance(body.get("script"), str):
                    raise Problem(400, 'Send the script as {"script": "..."}.')
                return self.run(body["script"], body.get("echo", True))
            case ["tables", name, "draw_graph"]:
                return self.draw_graph(self.find(name), body)
            case ["tables", name, "save_graph"]:
                body = dict(body)
                path, replace = body.pop("path", None), body.pop("replace", True)
                return save_unless_there(self.find(name).graph(**body), path, replace)
            case ["tables", name, "draw_report"]:
                report = self.analysis(name, body, "dark")
                return plain({"html": report.html(bool(body.get("dark"))), "code": report.code,
                              "graphs": [self.without_look(p.graph) if p.in_window else None for p in report.pictures]})
            case ["tables", name, "save_report"]:
                return save_unless_there(self.analysis(name, body, "path", "replace"), body.get("path"), body.get("replace", True))
            case ["tables", name, command]:
                t = self.find(name)
                if command not in COMMANDS:
                    raise Problem(404, f'There is no command called "{command}".{suggest(command, COMMANDS)}')
                if "other" in body:
                    body = {**body, "other": self.find(body["other"])}
                return {"result": plain(getattr(t, command)(**body))}
        raise Problem(404, "There is nothing at this address.")

    @staticmethod
    def without_look(graph):
        """The settings of a graph in a report, without its size and title, for opening it in GraphIt."""
        return {k: x for k, x in graph_for_window(graph)["settings"].items() if k not in ("title", "width", "height")}

    def analysis(self, name, body, *more):
        """The report of the analysis that a request describes: {"analysis": "one_variable_analysis", "settings": {...}}."""
        for k in body:
            if k not in ("analysis", "settings", *more):
                raise Problem(400, f'There is no setting called "{k}" here.{suggest(k, ("analysis", "settings", *more))}')
        analyses = [c.name for c in COMMANDS.values() if c.group == "Analyses"]
        if body.get("analysis") not in analyses or not isinstance(body.get("settings"), dict):
            raise Problem(400, f"Send the analysis, which is {' or '.join(analyses)}, and its settings.")
        return getattr(self.find(name), body["analysis"])(**body["settings"])

    @staticmethod
    def design_function(name, more=()):
        names = [*(f.__name__ for f in designs.DESIGN_FUNCTIONS), *more]
        if name not in names:
            raise Problem(404, f'There is no design called "{name}".{suggest(str(name), names)} There are: {", ".join(names)}.')
        return name

    def draw_design(self, body):
        """The report of a design that is not made yet: {"design": "full_factorial_design", "settings": {...}}."""
        for k in body:
            if k not in ("design", "settings", "dark"):
                raise Problem(400, f'There is no setting called "{k}" here.{suggest(k, ("design", "settings", "dark"))}')
        if not isinstance(body.get("settings"), dict):
            raise Problem(400, "Send the design and its settings.")
        name = self.design_function(body.get("design"))
        bound = bind(getattr(designs, name), name, (), body["settings"], skip_self=False)
        table = getattr(designs, name)(*bound.args, **bound.kwargs)
        return {"html": table.evaluate_design().html(bool(body.get("dark"))), "code": table.origin, "runs": table.row_count}

    @staticmethod
    def draw_graph(table, body):
        """A graph with what the window needs to answer the pointer. The graph is for looking at, so it isn't recorded.

        A type of graph, or stacking, that no longer suits the columns gives way to one that does.
        """
        body = dict(body)
        dark = bool(body.pop("dark", False))
        try:
            graph = table.graph(**body)
        except StatError:
            simpler = {k: x for k, x in body.items() if k not in ("graph_type", "stacked")}
            if simpler == body:
                raise
            graph = table.graph(**simpler)
        drawing = Drawing(graph, selection=True, dark=dark)
        if graph.settings["stacked"] and not drawing.stackable:
            graph = table.graph(**{k: x for k, x in body.items() if k != "stacked"})
        return plain({**drawing.for_window(), "code": graph.code})

    def short_script(self):
        """The script for showing on screen, with very long lines cut. The script address gives all of it."""
        return "".join(line[:1000] + (f" ... ({len(line) - 1000:,} more characters)" if len(line) > 1000 else "") + "\n"
                       for line in self.workspace.log)

    def find(self, name):
        try:
            return self.workspace.find(name)
        except StatError as e:
            raise Problem(404, str(e)) from None

    def built_in(self, name, body):
        function = language.BUILTINS[name][0]
        bound = bind(function, name, (self.interpreter,), body)
        return function(*bound.args, **bound.kwargs)

    def echo(self, value):
        if isinstance(value, Graph):
            self.graph, self.shown_analysis = graph_for_window(value), None
        if isinstance(value, Report) and value.analysis:
            self.graph, self.shown_analysis = None, analysis_for_window(value)
        if not (isinstance(value, Table) and value.workspace):  # open tables can be looked at already
            self.output.append(language.show(value))

    def run(self, script, echo):
        self.output.clear()
        self.graph = self.shown_analysis = None
        self.interpreter.cancelled = False
        error, line = None, None
        try:
            self.interpreter.run(script, echo=self.echo if echo else None)
        except language.Stopped:
            error = "Stopped."
        except StatError as e:
            error, line = str(e), getattr(e, "line", None)
        return {"output": "\n".join(self.output), "error": error, "line": line, **({"graph": self.graph} if self.graph else {}),
                **({"analysis": self.shown_analysis} if self.shown_analysis else {})}


def save_unless_there(item, path, replace):
    """Save a graph or report, but leave a file that is already there alone unless it may be replaced."""
    if not replace and isinstance(path, str) and os.path.exists(os.path.expanduser(path)):
        return {"saved": False}
    item.save(path)
    return {"saved": True}


def number(query, name, usual):
    try:
        return int(query.get(name, usual))
    except ValueError:
        raise Problem(400, f"{name} must be a whole number.") from None


def folder(path):
    """The folders and openable files in a folder."""
    here = Path(path).expanduser().resolve()
    try:
        entries = sorted(here.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        raise Problem(400, f'Can\'t look in "{path}".') from None
    folders, files = [], []
    for p in entries:
        if p.name.startswith("."):
            continue
        try:
            if p.is_dir():
                folders.append(p.name)
            elif p.suffix.lower() in file_search.ENDINGS:
                files.append({"name": p.name, "bytes": p.stat().st_size})
        except OSError:
            continue
    return {"folder": str(here), "parent": str(here.parent), "folders": folders, "files": files,
            "separator": os.sep, "sample": SAMPLE}


def places():
    """Where looking for a file can begin: the home folder, and the top of each disk."""
    drives = [f"{letter}:\\" for letter in string.ascii_uppercase if os.path.exists(f"{letter}:\\")] if os.name == "nt" else []
    tops = [{"name": d, "folder": d} for d in drives] or [{"name": "Computer", "folder": os.path.abspath(os.sep)}]
    try:
        home = Path.home().resolve()
    except (OSError, RuntimeError):
        return tops
    return [{"name": f"Home ({home.name})" if home.name else "Home", "folder": str(home)}, *tops]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Fly"
    sys_version = ""

    def do_GET(self):
        self.answer("GET")

    def do_POST(self):
        self.answer("POST")

    def answer(self, method):
        url = urlsplit(self.path)
        try:
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                raise Problem(403, "Fly only answers requests from this computer.")
            if method == "GET" and url.path in STATIC:
                name, kind = STATIC[url.path]
                return self.send(200, (GUI / name).read_bytes(), kind)
            parts = [unquote(p) for p in url.path.strip("/").split("/")]
            if parts[0] != "api":
                raise Problem(404, "There is nothing at this address.")
            if not secrets.compare_digest(self.headers.get("X-Fly-Token", "").encode(), self.server.token.encode()):
                raise Problem(401, "Send the token that Fly showed when it started, in the X-Fly-Token header.")
            session = self.server.session
            if method == "GET":
                query = {k: x[-1] for k, x in parse_qs(url.query).items()}
                if parts[1:2] == ["llm"]:
                    result = session.get_llm(parts[2:])
                else:
                    with session.lock:
                        result = session.get(parts[1:], query)
            else:
                body = self.body()
                if parts[1:] == ["stop"]:  # answered while a script is still running
                    session.interpreter.cancelled = True
                    result = {}
                elif parts[1:] == ["quit"]:
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    result = {}
                elif parts[1:2] == ["llm"]:
                    result = session.post_llm(parts[2:], body)
                else:
                    with session.lock:
                        result = session.post(parts[1:], body)
            self.reply(200, result)
        except Problem as e:
            self.reply(e.status, {"error": str(e)})
        except StatError as e:
            unclear = getattr(e, "unclear", None)
            self.reply(400, {"error": str(e), **({"unclear": unclear} if unclear else {})})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:
            self.reply(500, {"error": f"Something went wrong inside Fly ({type(e).__name__}: {e}). Nothing was changed."})

    def body(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_BODY:
            self.close_connection = True
            raise Problem(413, "The request is too large.")
        raw = self.rfile.read(size)
        try:
            out = json.loads(raw or b"{}")
        except ValueError:
            raise Problem(400, "The request is not valid JSON.") from None
        if not isinstance(out, dict):
            raise Problem(400, "Send the settings as a JSON object.")
        return out

    def reply(self, status, value):
        self.send(status, json.dumps(value, ensure_ascii=False, allow_nan=False).encode(), "application/json")

    def send(self, status, data, kind):
        if status >= 400 and self.command == "POST":
            self.close_connection = True  # the body may not have been read
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def make_server(port=0, token=None, remember=False):
    """A server on this computer, not yet running. Port 0 picks any free port."""
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.token = token or secrets.token_urlsafe(24)
    server.session = Session(remember)
    return server
