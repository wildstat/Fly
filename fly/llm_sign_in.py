"""Signing in to an LLM's company in the browser, in place of a key.

Anthropic's own program, ant, does the signing in (OAuth) and keeps what comes of
it. Fly starts that program, and Anthropic's Python package uses the result and
renews it. Fly never sees the password, and never reads the file that holds the
sign-in. Fly has a folder of its own for it, so signing in here does not change
what any other program on the computer uses, or who pays for it.
"""

import atexit
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from . import settings
from .errors import StatError

QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # on Windows, don't open a console


class ClaudeSignIn:
    """Signs in to a Claude Console organization, which pays for the use."""

    HELP = "https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart"
    DOWNLOADS = "https://github.com/anthropics/anthropic-cli/releases"

    def __init__(self):
        self._lock = threading.Lock()
        self._running = None  # the ant program, while the person is in the browser
        self._cancelled = False
        self._problem = ""
        self._checked = {}  # path of a program: (when it was changed, is it Anthropic's?)
        self._who = (None, "")  # when the sign-in was changed, and whose it is
        atexit.register(self.cancel)

    # ---- the program

    @property
    def folder(self):
        return settings.settings_file().parent / "anthropic"

    @property
    def _kept(self):
        """The file with the sign-in. Fly looks at whether it is there, and never at what is in it."""
        return self.folder / "credentials" / "default.json"

    @property
    def _made(self):
        """The file that says what the sign-in is for. It holds no secret."""
        return self.folder / "configs" / "default.json"

    def program(self):
        """The command that starts ant, as a list, or None. Another program, Apache Ant, has the same name."""
        home = Path.home()
        places = [Path(sys.executable).parent, *map(Path, os.environ.get("PATH", "").split(os.pathsep)),
                  home / ".local" / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), home / "go" / "bin"]
        for place in places:
            path = place / ("ant.exe" if sys.platform == "win32" else "ant")
            # A name without a full path would mean the folder Fly was started in, where anyone may have put a file
            if path.is_absolute() and os.access(path, os.X_OK) and path.is_file() and self._is_anthropic(path):
                return [str(path)]
        return None

    def _is_anthropic(self, path):
        changed = path.stat().st_mtime_ns
        if self._checked.get(path, (None,))[0] != changed:
            try:
                said = subprocess.run([path, "--version"], capture_output=True, stdin=subprocess.DEVNULL, timeout=20,
                                      env=self._environment(), creationflags=QUIET).stdout
            except (OSError, subprocess.SubprocessError):
                said = b""
            self._checked[path] = (changed, re.match(rb"ant version \d", said) is not None)
        return self._checked[path][1]

    def _environment(self):
        """The computer's environment, but with Fly's folder, and without a key or anything else that ant would use instead."""
        return {**{k: x for k, x in os.environ.items() if not k.upper().startswith("ANTHROPIC_")},
                "ANTHROPIC_CONFIG_DIR": str(self.folder)}

    def _command(self, *words):
        program = self.program()
        if not program:
            raise StatError(f"Signing in needs Anthropic's program ant, which is not on this computer. {self.how_to_install}")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return [*program, "auth", *words]

    @property
    def how_to_install(self):
        if sys.platform == "win32":
            return (f"Get the file that ends in windows_amd64.zip from {self.DOWNLOADS}, open it, and copy ant.exe to "
                    f"{Path(sys.executable).parent}")
        return "To install it, run this in a terminal: curl -fsSL https://platform.claude.com/install/ant.sh | sh"

    # ---- signing in and out

    def describe(self):
        """How things stand: state is "signed_in", "signed_out" or "waiting" (for the person to finish in the browser)."""
        waiting = self._running is not None
        signed_in = self._kept.is_file()
        ready = signed_in or self.program() is not None
        return {"state": "waiting" if waiting else "signed_in" if signed_in else "signed_out",
                "who": self.who() if signed_in and not waiting else "", "problem": self._problem,
                "to_install": "" if ready else self.how_to_install, "help_page": self.HELP}

    def who(self):
        """The organization and person signed in, as ant tells it, such as "to Example Lab as ana@example.com"."""
        try:
            changed = self._kept.stat().st_mtime_ns
            if self._who[0] != changed:
                program, found = self.program(), None
                if program:
                    said = subprocess.run([*program, "auth", "status"], capture_output=True, stdin=subprocess.DEVNULL, timeout=20,
                                          env=self._environment(), creationflags=QUIET).stdout.decode("utf-8", "replace")
                    found = re.search(r"^ *Logged in (.+?)\r?$", said, re.MULTILINE)
                self._who = (changed, found[1] if found else "")
        except (OSError, subprocess.SubprocessError):
            return ""
        return self._who[1]

    def start(self, done):
        """Open the browser for signing in, without waiting. done() is called if the person signs in."""
        with self._lock:
            if self._running is not None:
                raise StatError("Finish signing in in the browser first, or cancel it.")
            command = self._command("login")
            self._problem, self._cancelled = "", False
            try:
                running = self._running = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    env=self._environment(), creationflags=QUIET)
            except OSError as e:
                raise StatError(f"Anthropic's program ant did not start: {e.strerror}.") from None

        def follow():
            last, problem = "", ""
            for line in running.stderr:
                line = line.decode("utf-8", "replace").strip()
                if "couldn't launch browser" in line:
                    problem = 'Fly could not open a browser. Use sign_in_llm("claude") in the terminal, which shows a link.'
                    running.terminate()
                last = line or last
            running.stderr.close()
            failed = running.wait()
            if failed and not self._cancelled:
                self._problem = problem or f"The sign-in did not finish. Anthropic's program says: {last}"
            self._running = None
            if not failed:
                try:
                    done()
                except StatError as e:
                    self._problem = f"You are signed in, but the sign-in is not in use yet. {e}"
        threading.Thread(target=follow, daemon=True).start()

    def cancel(self):
        running = self._running
        if running is not None:
            self._cancelled = True
            running.terminate()

    def sign_in_from_terminal(self):
        """Sign in and wait. ant talks to the person itself, and also shows a link for a computer without a browser."""
        if self._running is not None:
            raise StatError("Finish signing in in the browser first, or cancel it.")
        self._problem = ""
        if subprocess.run(self._command("login"), env=self._environment()).returncode:
            raise StatError("The sign-in did not finish.")

    def sign_out(self):
        """End the sign-in, here and at Anthropic."""
        self.cancel()
        self._problem = ""
        if not self._kept.is_file():
            return
        try:
            subprocess.run(self._command("logout"), capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
                           env=self._environment(), creationflags=QUIET)
        except (OSError, subprocess.SubprocessError):
            pass
        if self._kept.is_file():
            raise StatError(f"Anthropic's program ant could not sign out. To sign out by hand, delete {self._kept}")
        self._made.unlink(missing_ok=True)  # it names the organization, and the next sign-in may be to another

    # ---- using it

    def config(self):
        """What Anthropic's Python package needs to find the sign-in, send it and renew it."""
        try:
            found = json.loads(self._made.read_text(encoding="utf-8"))
            return {**found, "authentication": {**found["authentication"], "credentials_path": str(self._kept)}}
        except (OSError, ValueError, KeyError, TypeError):
            raise StatError("The sign-in can't be read. Sign out, then sign in again.") from None
