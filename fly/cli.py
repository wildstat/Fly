"""The fly command: window, terminal, batch and web API."""

import argparse
import getpass
import sys
import webbrowser
from weakref import WeakKeyDictionary

from . import __version__, language
from .errors import StatError

ABOUT = """Fly: simple, consistent statistical analysis.

  fly                          open the window
  fly penguins.csv             open the window with a file
  fly terminal penguins.csv    type commands one at a time
  fly run report.fly a b c     run a script; it sees a, b and c in the list called arguments
  fly run -c "print(1 + 1)"    run one line
  fly api                      let other programs use Fly through its web API
"""


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("gui", "terminal", "run", "api", "-h", "--help", "--version"):
        argv.insert(0, "gui")
    parser = argparse.ArgumentParser(prog="fly", description=ABOUT, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"Fly {__version__}")
    modes = parser.add_subparsers(dest="mode")
    gui = modes.add_parser("gui", help="open the window")
    gui.add_argument("files", nargs="*")
    gui.add_argument("--port", type=int, default=0)
    gui.add_argument("--no-browser", action="store_true", help="show the address instead of opening it")
    terminal = modes.add_parser("terminal", help="type commands one at a time")
    terminal.add_argument("files", nargs="*")
    batch = modes.add_parser("run", help="run a script")
    batch.add_argument("-c", dest="code", metavar="CODE", help="run this code instead of a file")
    batch.add_argument("rest", nargs=argparse.REMAINDER, metavar="script and its arguments")
    api = modes.add_parser("api", help="start the web API")
    api.add_argument("--port", type=int, default=8765)
    api.add_argument("--token", help="use this token instead of a new random one")
    options = parser.parse_args(argv)
    try:
        return {"gui": run_gui, "terminal": run_terminal, "run": run_batch, "api": run_api}[options.mode](options)
    except StatError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"Error: {e.strerror or e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def run_batch(options):
    rest = options.rest
    if options.code is None and not rest:
        raise StatError("Say which script to run, such as: fly run report.fly")
    interpreter = language.Interpreter(arguments=rest if options.code is not None else rest[1:])
    _show_notes(interpreter, sys.stderr)  # apart from what the script prints
    if options.code is not None:
        interpreter.run(options.code)
    elif rest[0] == "-":
        interpreter.run(sys.stdin.read())
    else:
        interpreter.file(rest[0])
    return 0


def _show_notes(interpreter, out):
    """Write each note about a table or a calculation once, after the step that made it. Returns what writes the new ones."""
    told = WeakKeyDictionary()  # how many of each table's notes have been shown

    def tell():
        for t in interpreter.workspace.tables:
            for note in t.notes[told.get(t, 0):]:
                print(f"Note: {note}", file=out)
            told[t] = len(t.notes)

    interpreter.after_step = tell
    interpreter.note = lambda text: print(f"Note: {text}", file=out)
    return tell


def _open_files(interpreter, files):
    for path in files:
        interpreter._get_run(("run", "open", [("literal", path)], {}, 1), None)


def _start(server, files, message):
    _open_files(server.session.interpreter, files)
    server.session.note_folder()
    print(message, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def run_gui(options):
    from .server import make_server
    server = make_server(options.port, remember=True)
    address = f"http://127.0.0.1:{server.server_address[1]}/#{server.token}"
    if not options.no_browser:
        webbrowser.open(address)
    return _start(server, options.files, f"Fly is open at {address}\nPress Ctrl+C here to quit.")


def run_api(options):
    from .server import make_server
    server = make_server(options.port, options.token)
    port = server.server_address[1]
    return _start(server, [], f"Fly's web API is at http://127.0.0.1:{port}/api\nToken: {server.token}\nPress Ctrl+C to stop.")


def completions(interpreter, line, word):
    """What could come next, for the Tab key."""
    from . import formula as fx
    from .commands import COMMANDS
    before = line[:len(line) - len(word)]
    if before.endswith("."):
        options = [c + "(" for c in COMMANDS] + list(language.FACTS)
    elif before.endswith("$"):
        options = [*interpreter.variables, *(t.variable for t in interpreter.workspace.tables)]
    elif before.count('"') % 2 or language.inside_formula(before):
        options = [c for t in interpreter.workspace.tables for c in t.column_names]
        if not before.count('"') % 2:
            options += [f + "(" for f in fx.FUNCTIONS]
    else:
        options = [*interpreter.variables, *(t.variable for t in interpreter.workspace.tables), "print(",
                   *(b + "(" for b in language.BUILTINS), *(f + "(" for f in fx.FUNCTIONS), *language.KEYWORDS]
    return sorted({o for o in options if o.startswith(word)})


def _join_llm(interpreter, read):
    """Let ask_llm show its steps in the terminal and ask about them."""
    def tell(step):
        if step["state"] == "failed":
            return print(f"Error: {step['error']}")
        print(f"{interpreter.llm.provider.title}: {step['purpose'] or 'Running a step.'}")
        print("\n".join(f"  | {line}" for line in step["script"].splitlines()))

    def approve(step):
        print(" ".join(step["reasons"]))
        while True:
            try:
                answer = read("Run this step? yes or no: ").strip().lower()
            except EOFError:
                return False
            if answer in ("yes", "y", "no", "n"):
                return answer[0] == "y"
    interpreter.approve, interpreter.tell = approve, tell
    interpreter.tell_value = lambda x: print(language.show(x))
    interpreter.read_secret = getpass.getpass


def run_terminal(options, read=None):
    interpreter = language.Interpreter()
    if read is None:
        read = input
        try:
            import readline
            found = []

            def complete(word, i):
                if i == 0:
                    found[:] = completions(interpreter, readline.get_line_buffer()[:readline.get_endidx()], word)
                return found[i] if i < len(found) else None
            readline.set_completer(complete)
            readline.set_completer_delims(" \t\n\"'{}[]()=<>+-*/^,.:$")
            # macOS usually has libedit in place of readline, which is set up differently
            libedit = "libedit" in (readline.__doc__ or "") or getattr(readline, "backend", "") == "editline"
            readline.parse_and_bind("bind ^I rl_complete" if libedit else "tab: complete")
        except ImportError:
            pass
    _join_llm(interpreter, read)
    print(f'Fly {__version__}. Write help() for help, or quit to leave.')
    _open_files(interpreter, options.files)
    tell = _show_notes(interpreter, sys.stdout)
    for table in interpreter.workspace.tables:
        print(f"{table.variable} = {table}")
    tell()
    waiting = ""
    while True:
        try:
            line = read("...  " if waiting else "fly> ")
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            waiting = ""
            continue
        if not waiting and line.strip() in ("quit", "exit", "quit()", "exit()"):
            return 0
        source = waiting + line + "\n"
        try:
            interpreter.run(source, echo=lambda x: print(language.show(x)))
            waiting = ""
        except language.Incomplete as e:
            if waiting and not line.strip():  # an empty line gives up on an unfinished step
                print(f"Error: {e.message}")
                waiting = ""
            else:
                waiting = source
        except StatError as e:
            print(f"Error: {getattr(e, 'message', e)}")
            waiting = ""
        except KeyboardInterrupt:
            print("Stopped.")
            waiting = ""
