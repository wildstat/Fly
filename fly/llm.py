"""Telling an LLM what to do in Fly.

The person writes a request in plain words. The LLM answers by running scripts
in the Fly language, so it can do what a script can do and nothing else, and
everything it does is in the script that Fly keeps.

    Conversation  what was said and done, and the choices about it
    llm_providers how to talk to each company's LLMs
    llm_keys      where the keys are kept
    llm_sign_in   signing in without a key
    llm_service   where a company's own service is
"""

import copy
import queue
import re
import threading
from pathlib import Path

from . import language, llm_keys
from .commands import COMMANDS
from .errors import StatError, choose, suggest
from .formula import FUNCTIONS
from .graph import GRAPH_COMMANDS, GRAPH_TYPES, Graph
from .llm_providers import PROVIDERS, Result, Turn
from .report import REPORT_COMMANDS, Report
from .settings import read_settings, write_setting
from .stats import STATISTICS
from .table import Table

SHARE = {"names": "Names only: of tables and columns, with their settings and the number of rows",
         "results": "Names, and everything its scripts show, which can include your data"}
ASK_FIRST = {"saving": "Before saving a file, running a script file, or closing or replacing a table",
             "every_step": "Before every step"}
CONNECT_WITH = {"key": "With a key, which the provider charges for", "sign_in": "By signing in to the provider in the browser"}
MAX_STEPS = 40  # in answer to one request
MAX_OUTPUT = 20_000  # characters of a step's output that are sent or shown
MAX_COLUMNS = 300  # columns described for each table
TOOL = {"name": "run_fly_script",
        "description": "Run a script in the Fly language on the person's open tables. Variables and tables last from one script to the "
                       "next. Answers with what the script showed, if the person shares that, and with any error.",
        "settings": {"type": "object", "additionalProperties": False, "required": ["purpose", "script"], "properties": {
            "purpose": {"type": "string", "description": "What this script does, in one short sentence for the person."},
            "script": {"type": "string", "description": "The script, with one step on each line."}}}}
LLM_FUNCTIONS = ("ask_llm", "set_llm", "set_llm_key", "sign_in_llm", "sign_out_llm", "set_llm_service", "llm_service",
                 "start_llm_conversation", "llm_settings", "llm_sent")


def instructions(share):
    """What the LLM is told before anything else. It is the same for every request, so providers can store it."""
    help_for = language.help_text
    out = [(Path(__file__).parent / "llm_instructions.md").read_text(encoding="utf-8").rstrip(), "", "# Commands for a table", ""]
    for name in COMMANDS:
        out += [help_for(name), ""]
    out += ["# Commands for a graph", ""] + [f"graph.{n}: {c.summary}" for n, c in GRAPH_COMMANDS.items()]
    out += ["", "# Commands for a report", ""]
    for name in REPORT_COMMANDS:
        out += [f"report.{name}: {REPORT_COMMANDS[name].summary}",
                *[f"  {p['name']}: {p['description']}" for p in REPORT_COMMANDS[name].parameters]]
    out += ["", "# Types of graph", ""] + [f"{n}: {d}" for n, d in GRAPH_TYPES.items()]
    out += ["", "# Statistics for summarize", ""] + [f"{n}: {d}" for n, (d, _) in STATISTICS.items()]
    out += ["", "# Functions for scripts", ""]
    for name in language.BUILTINS:
        if name not in LLM_FUNCTIONS and name != "help":
            out += [help_for(name), ""]
    out += ["# Functions for scripts and formulas", ""] + [f"{f.signature}: {f.description}" for f in FUNCTIONS.values()]
    out += ["", "# What you can see", "",
            "The person shares what your scripts show, so you see it too." if share == "results" else
            "The person shares only names with you. You are told whether a script ran, but not what it showed. The person does see it. "
            "So show the results that answer the request, say what is shown and how to read it, and never guess at the values. If you "
            'need to see results, say that pressing "Names and results" lets you.']
    return "\n".join(out) + "\n"


def describe_tables(tables):
    """What the LLM is told about the open tables: names and settings, but no values."""
    if not tables:
        return "No tables are open."
    out = ["Open tables:"]
    for t in tables:
        s = t._state
        out.append(f'{t.variable} (called "{t.name}"): {t.row_count} rows, '
                   f"{int(s.selected.sum())} selected, {int(s.excluded.sum())} excluded")
        for c in s.columns[:MAX_COLUMNS]:
            facts = [c.type, c.measure, c.units and f"units {c.units}", c.formula and f"formula {c.formula}", c.description]
            out.append(f'  "{c.name}": {", ".join(filter(None, facts))}')
        if len(s.columns) > MAX_COLUMNS:
            out.append(f"  and {len(s.columns) - MAX_COLUMNS} more columns")
    return "\n".join(out)


def reasons_to_ask(steps, interpreter):
    """Why the person should agree to these steps first. The steps are those of a script that has been read but not run.

    Fly's language can't make up a command's name while it runs, so reading the steps finds every one.
    """
    commands, runs, given = set(), set(), []

    def look(node, inside=False):
        if isinstance(node, dict):
            node = list(node.values())
        if isinstance(node, list):
            for x in node:
                look(x, inside)
        if not isinstance(node, tuple) or not node or node[0] in ("literal", "formula"):
            return
        kind = node[0]
        if kind == "rows":
            look(language.row_value(node[1]), inside)
        elif kind == "function":
            look([usual for _, usual in node[3]], inside)
            look(node[4], True)
        else:
            if kind == "command":
                commands.add(node[2])
            elif kind == "run" and node[1] not in runs:
                runs.add(node[1])
                if node[1] in interpreter.functions:
                    look(interpreter.functions[node[1]].body, True)
            elif kind in ("assign", "for", "assign_item") and not inside:
                given.append(node[2])
            elif kind == "try" and not inside:
                given.append(node[3])
            for x in node[1:]:
                look(x, inside)
    look(steps)
    replaced = [t.name for t in interpreter.workspace.tables if t.variable in given]
    return [reason for reason, needed in (
        ("It saves a file.", "save" in commands or "save_script" in runs), ("It runs a script file.", "run_script" in runs),
        ("It closes a table.", "close" in commands), (f"It closes and replaces: {', '.join(replaced)}.", replaced)) if needed]


_ABOUT_NAMES = re.compile(
    r"There is no (column|command|function|help|open table) |There is already a |Nothing is called |There are two columns |A table has no |"
    r"\w+ (has no setting|needs the name|is a (table )?command|has no named)|\w+: .* Its settings are")


def error_for_llm(error, known, share):
    """An error in words that hold no data, unless results are shared. known is text that the LLM has seen already."""
    message, line = getattr(error, "message", str(error)), getattr(error, "line", None)
    if share == "results" or isinstance(error, language.Incomplete) or (
            _ABOUT_NAMES.match(message) and all(x in known for x in re.findall(r'"([^"]*)"', message))):
        return str(error)
    return f"There was an error on line {line}. The person can see the message, but it may hold data, so it is not shared with you."


def shorten(text):
    if len(text) <= MAX_OUTPUT:
        return text
    return f"{text[:MAX_OUTPUT]}\n... ({len(text) - MAX_OUTPUT:,} more characters are not shown)"


def graph_for_window(graph):
    return {"table": graph.table.variable, "settings": {k: x for k, x in graph.settings.items() if x is not None}}


def analysis_for_window(report):
    name, settings = report.analysis
    return {"table": report.table.variable, "analysis": name, "settings": settings}


class Conversation:
    """One conversation with an LLM about the tables of one interpreter.

    events is what the person sees: a list of {"kind": "request", "step", "reply" or "problem", ...}.
    turns is what the provider sees. It is only ever added to, because some models check that nothing in it was changed.
    """

    def __init__(self, interpreter, remember=False):
        self.interpreter = interpreter
        self.remember = remember  # keep the settings for next time
        self.lock = threading.RLock()  # held while a step runs. A server puts its own here.
        self.after_step = lambda: None
        self._working = threading.Lock()
        self._running = False  # is a step of the LLM's running now?
        self.stopping = False
        self._answered, self._answer, self._asked = threading.Event(), False, None
        saved = read_settings().get("llm")
        self.settings = {"provider": next(iter(PROVIDERS)), "model": None, "connect_with": "key", "share": "names", "ask_first": "saving"}
        try:
            self.change(**{k: x for k, x in saved.items() if k in self.settings and x != ""} if isinstance(saved, dict) else {})
        except StatError:  # the file was damaged, or is from another version of Fly
            self.change()
        self._clear()

    def _clear(self):
        self.events, self.turns, self.sent, self._told = [], [], [], None

    # ---- choices

    @property
    def provider(self):
        return PROVIDERS[self.settings["provider"]]

    def change(self, provider=None, model=None, connect_with=None, share=None, ask_first=None):
        new = dict(self.settings)
        if provider is not None:
            new["provider"] = choose(provider, PROVIDERS, "provider")
            if provider != self.settings["provider"]:
                new["model"] = None
        if model is not None:
            model = model.strip() if isinstance(model, str) else ""
            if not re.fullmatch(r"[\w.:@/\-]{1,200}", model):
                raise StatError('Give the model by its name, such as "claude-opus-5-6".')
            new["model"] = model
        models = PROVIDERS[new["provider"]].models
        new["model"] = new["model"] or (models[0].name if models else "")
        if connect_with is not None:
            new["connect_with"] = choose(connect_with, CONNECT_WITH, "way to connect")
        if new["connect_with"] == "sign_in" and not PROVIDERS[new["provider"]].sign_in:
            if connect_with is not None:
                raise StatError(f'{PROVIDERS[new["provider"]].title} can be used only with a key.')
            new["connect_with"] = "key"
        if share is not None:
            new["share"] = choose(share, SHARE, "choice of what to share")
        if ask_first is not None:
            new["ask_first"] = choose(ask_first, ASK_FIRST, "choice of when to ask first")
        self.settings = new

    def set(self, remember=None, **choices):
        """Change the settings. A new conversation starts if the LLM, or what it can see, is no longer the same."""
        with self._alone():
            before = self.settings
            self.change(**choices)
            if any(before[k] != self.settings[k] for k in ("provider", "model", "connect_with", "share")):
                self._clear()
            if self.remember if remember is None else remember:
                write_setting("llm", self.settings)

    def _connect(self, provider, how):
        """Use a key that was just saved, or a sign-in that was just made. It is remembered, as the key or sign-in is."""
        if provider is self.provider:
            changed = self.settings["connect_with"] != how
            self.change(connect_with=how)
            saved = read_settings().get("llm")
            write_setting("llm", {**(saved if isinstance(saved, dict) else self.settings), "connect_with": how})
            if changed or how == "sign_in":  # what one account's LLM thought can't be sent to another
                self._clear()

    def save_key(self, provider, key):
        """Keep a key and use it. Returns where it is kept."""
        with self._alone():
            where = llm_keys.save_key(provider, key)
            self._connect(provider, "key")
            return where

    def sign_in(self, provider, wait=False):
        """Sign in to a provider in the browser, and use that."""
        if not provider.sign_in:
            raise StatError(f"{provider.title} can be used only with a key.")

        def done():
            with self._alone():
                self._connect(provider, "sign_in")
        with self._alone():
            if not wait:
                return provider.sign_in.start(done)
            provider.sign_in.sign_in_from_terminal()
        done()

    def set_service(self, provider, **changes):
        """Say where a company's own service is. Whoever answers there gets the key, so an LLM or a script can't do this alone."""
        if not provider.service:
            raise StatError(f"{provider.title} from {provider.company} has no such settings.")
        with self._alone():
            offered = [m.name for m in provider.models]
            provider.service.change(**changes)
            if provider is self.provider:
                now = [m.name for m in provider.models]
                if now and (not self.settings["model"] or self.settings["model"] in offered and self.settings["model"] not in now):
                    self.change(model=now[0])
                    if self.remember:
                        write_setting("llm", self.settings)
                self._clear()

    def sign_out(self, provider):
        if not provider.sign_in:
            raise StatError(f"{provider.title} can be used only with a key.")
        with self._alone():
            provider.sign_in.sign_out()

    def start_again(self):
        with self._alone():
            self._clear()

    def _alone(self):
        """Hold the conversation, or explain that it is busy."""
        if not self._working.acquire(blocking=False):
            raise StatError("The LLM is still working. Wait for it, or press Stop first.")
        return _Release(self._working)

    @property
    def is_running_a_step(self):
        return self._running

    @property
    def state(self):
        return "waiting" if self._asked is not None else "working" if self._working.locked() else "ready"

    def describe(self):
        """Everything the window shows about the LLM. The key itself is never included."""
        return {**self.settings, "state": self.state, "stopping": self.stopping and self._working.locked(),
                "key": llm_keys.find_key(self.provider)[1],
                "service": self.provider.service and self.provider.service.settings,
                "sign_in": self.provider.sign_in and self.provider.sign_in.describe(), "events": copy.deepcopy(self.events),
                "providers": [{"name": p.name, "title": p.title, "company": p.company, "key_page": p.key_page,
                               "key_variable": p.key_variable, "models": [vars(m) for m in p.models]} for p in PROVIDERS.values()]}

    @property
    def sent_text(self):
        """Everything sent to the provider in this conversation, as text."""
        return "\n\n".join(f"---- {what} ----\n{text}" for what, text in self.sent)

    # ---- asking

    def ask(self, request, approve=None, tell=None, forward=None, echo=None, inside=False):
        """Send a request, run the steps the LLM asks for, and return its answer.

        approve(step) says whether a step may run. Without it, steps that need agreement are refused.
        tell(event) hears of each step before it runs, and again if it fails. forward(text) hears what it prints. echo does the
        same for lines that are just values. inside means that a script is waiting for the answer.
        """
        if self._running:
            raise StatError("An LLM can't ask an LLM.")
        with self._alone():
            self._check(request)
            self.stopping = False
            return self._work(request.strip(), approve, tell or (lambda event: None), forward, echo, inside)

    def start(self, request):
        """Ask without waiting for the answer. The window looks at the events to follow it."""
        hold = self._alone()
        try:
            self._check(request)
            self.stopping = False
        except BaseException:
            hold.__exit__()
            raise

        def work():
            with hold:
                try:
                    self._work(request.strip(), self._wait_for_answer, lambda event: None, None, None, False)
                except (StatError, language.Stopped):
                    pass  # it is in the events already
        threading.Thread(target=work, daemon=True).start()

    def _check(self, request):
        if not isinstance(request, str) or not request.strip():
            raise StatError("Write what you want the LLM to do first.")
        p = self.provider
        if p.service and not p.service.settings["address"]:
            raise StatError("Fill in the address of your company's service in the LLM panel, or with set_llm_service in the terminal.")
        if self.settings["connect_with"] == "sign_in":
            if p.sign_in.describe()["state"] != "signed_in":
                raise StatError(f'You are not signed in to {p.company}. Press "Sign in" in the LLM panel, or use sign_in_llm("{p.name}") '
                                "in the terminal.")
        elif not llm_keys.find_key(p)[0]:
            where = f"Get one at {p.key_page}, then save" if p.key_page else "Save"
            raise StatError(f"{p.title} needs a key from {p.company}. {where} it in the LLM panel "
                            f'or with set_llm_key("{p.name}") in the terminal.' + (
                                " You can also sign in instead." if p.sign_in else ""))

        if not self.settings["model"]:
            raise StatError("Write the name of a model first, in the LLM panel or with set_llm.")

    def _work(self, request, approve, tell, forward, echo, inside):
        stopped = lambda: self.stopping or inside and self.interpreter.cancelled
        self.events.append({"kind": "request", "text": request})
        try:
            before = len(self.turns)
            with self.lock:
                self._say(Turn("person", self._with_tables(request)))
            for _ in range(MAX_STEPS):
                try:
                    turn = self._reply(stopped)
                except BaseException:
                    if self.turns[-1].who == "person":  # nothing came of the request, so it can be sent again
                        del self.turns[before:]
                        self._told = None
                    raise
                self.turns.append(turn)
                if not turn.calls:
                    answer = turn.text or f"{self.provider.title} gave no answer."
                    self.events.append({"kind": "reply", "text": answer})
                    return answer
                if turn.text:
                    self.events.append({"kind": "reply", "text": turn.text})
                results = []
                for call in turn.calls:
                    text, failed = ("The person stopped this before it ran.", True) if stopped() else \
                        self._step(call, approve, tell, forward, echo, inside)
                    results.append(Result(call.id, text, failed))
                with self.lock:
                    results[-1] = Result(results[-1].id, self._with_tables(results[-1].text), results[-1].failed)
                self._say(Turn("tools", results=tuple(results)))
                if stopped():
                    raise language.Stopped()
            raise StatError(f"{self.provider.title} has run {MAX_STEPS} steps without finishing. Ask it to carry on if that is right.")
        except language.Stopped:
            self.events.append({"kind": "problem", "text": "Stopped."})
            raise
        except StatError as e:
            self.events.append({"kind": "problem", "text": str(e)})
            raise
        except Exception as e:
            message = f"Something went wrong inside Fly ({type(e).__name__})."
            self.events.append({"kind": "problem", "text": message})
            raise StatError(message) from e

    def _with_tables(self, text):
        """Add what the open tables are now, if that has changed since the LLM was last told."""
        now = describe_tables(self.interpreter.workspace.tables)
        if now == self._told:
            return text
        self._told = now
        return f"{text}\n\n[From Fly, not the person] {now}"

    def _say(self, turn):
        self.turns.append(turn)

    def _reply(self, stopped):
        """Ask the provider in another thread, so that Stop works at once however slow the network is."""
        self._note_sent()
        done, given_up = queue.Queue(), threading.Event()
        key = None
        if self.settings["connect_with"] == "key":
            key = llm_keys.find_key(self.provider)[0]
            if not key:
                raise StatError(f"The key for {self.provider.title} was removed.")
        provider, model, turns = self.provider, self.settings["model"], list(self.turns)
        told = instructions(self.settings["share"])

        def work():
            try:
                done.put((provider.reply(key, model, told, [TOOL], turns, given_up.is_set), None))
            except BaseException as e:
                done.put((None, e))
        threading.Thread(target=work, daemon=True).start()
        try:
            while not stopped():
                try:
                    turn, problem = done.get(timeout=0.1)
                except queue.Empty:
                    continue
                if problem:
                    raise problem
                return turn
            raise language.Stopped()
        finally:
            given_up.set()

    def _note_sent(self):
        company = self.provider.company
        if not self.sent:
            self.sent.append((f"Instructions sent to {company} with each request", instructions(self.settings["share"])))
        turn = self.turns[-1]
        if turn.who == "person":
            self.sent.append((f"Sent to {company}: your request", turn.text))
        for r in turn.results:
            self.sent.append((f"Sent to {company}: what came of a step", r.text))

    # ---- steps

    def _step(self, call, approve, tell, forward, echo, inside):
        """Run one script for the LLM. Returns what to tell it, and whether the step failed."""
        script, purpose = (call.settings.get(k) if isinstance(call.settings, dict) else None for k in ("script", "purpose"))
        if call.tool != TOOL["name"] or not isinstance(script, str) or not script.strip():
            return f"The only tool is {TOOL['name']}, and it needs a script.", True
        step = {"kind": "step", "number": len(self.events), "purpose": purpose if isinstance(purpose, str) else "",
                "script": script.strip("\n"), "output": "", "error": None, "graph": None, "analysis": None, "new_tables": [],
                "state": "running", "reasons": []}
        self.events.append(step)
        try:
            steps = language.parse(script)
        except StatError as e:
            step.update(state="failed", error=str(e))
            tell(step)
            return f"The script can't be read, so none of it ran. {e}", True
        with self.lock:
            step["reasons"] = reasons_to_ask(steps, self.interpreter)
        if self.settings["ask_first"] == "every_step" and not step["reasons"]:
            step["reasons"] = ["You chose to be asked before every step."]
        tell(step)
        if step["reasons"] and not (approve and approve(step)):
            step["state"] = "refused"
            return ("The person did not agree to this step, so none of it ran. Don't try to do it another way." if approve else
                    "This step needs a person to agree to it, and nobody is there to ask, so none of it ran."), True
        with self.lock:
            step["state"] = "running"
            error = self._run(step, forward, echo, inside)
            self.after_step()
            names = describe_tables(self.interpreter.workspace.tables)
        step["state"] = "failed" if error else "done"
        if error:
            tell(step)
        share = self.settings["share"]
        out = [error_for_llm(error, f"{script}\n{names}", share) + " The steps before that line were done."] if error else ["It ran."]
        if share == "results":
            out += [f"It showed:\n{step['output']}" if step["output"] else "It showed nothing."]
        elif step["output"]:
            out += ["What it showed was given to the person, and is not shared with you."]
        return "\n".join(out), bool(error)

    def _run(self, step, forward, echo, inside):
        """Run a step's script, collecting what it shows. Returns its error, if it had one."""
        run, shown = self.interpreter, []

        def write(text):
            shown.append(text)
            if forward:
                forward(text)

        def value(x):
            if isinstance(x, Graph):
                step["graph"], step["analysis"] = graph_for_window(x), None
            if isinstance(x, Report) and x.analysis:
                step["graph"], step["analysis"] = None, analysis_for_window(x)
            if not (isinstance(x, Table) and x.workspace):  # the window shows open tables already
                shown.append(language.show(x))
                if echo:
                    echo(x)
        open_before = list(run.workspace.tables)
        before = run.write, run.scopes, run.workspace.naming
        run.write, run.scopes, run.workspace.naming = write, [], None
        self._running = True
        if not inside:
            run.cancelled = False
        try:
            if self.stopping:
                raise language.Stopped()
            run.run(step["script"], echo=value)
        except language.Stopped:
            step["error"] = "Stopped."
            return StatError("The person stopped this.")
        except StatError as e:
            step["error"] = str(e)
            return e
        finally:
            self._running = False
            run.write, run.scopes, run.workspace.naming = before
            step["new_tables"] = [t.variable for t in run.workspace.tables if not any(t is x for x in open_before)]
            step["output"] = shorten("\n".join(shown))

    # ---- while it works

    def stop(self):
        self.stopping = True
        if self._running:
            self.interpreter.cancelled = True

    def _wait_for_answer(self, step):
        self._answered.clear()
        self._answer, self._asked = False, step["number"]
        step["state"] = "waiting"
        try:
            while not self._answered.wait(0.1):
                if self.stopping:
                    return False
            return self._answer
        finally:
            self._asked = None

    def answer(self, number, agree):
        """The person agrees to the step that is waiting, or doesn't."""
        if self._asked is None or number != self._asked:
            raise StatError("That step is not waiting for an answer.")
        self._answer = agree is True
        self._answered.set()


class _Release:
    """Lets go of a lock when the work is over, in whichever thread that is."""

    def __init__(self, lock):
        self.lock = lock

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        self.lock.release()


def provider_called(name):
    if name not in PROVIDERS:
        raise StatError(f'Fly has no LLM provider called "{name}".{suggest(name, PROVIDERS)} It has: {", ".join(PROVIDERS)}.')
    return PROVIDERS[name]
