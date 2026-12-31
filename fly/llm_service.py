"""Where a company's own Claude service is, and how to reach it.

Everything here is filled in by the person and kept with Fly's settings on their
computer. Nothing about any company belongs in Fly's code, documentation or tests.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .errors import StatError
from .llm_sign_in import QUIET
from .settings import read_settings, write_setting

SERVICE_SETTINGS = {
    "address": "Where the service is, starting with https://. Fly adds /v1/messages to it",
    "key_header": "The name of the header that carries your key. Leave it empty if the service takes a key as Anthropic does",
    "token_script": "A Python script on this computer that prints a token, for a service that needs one with each request",
    "script_variables": "Environment variables for that script, written NAME=value, with commas between them",
    "models": "The names of the models the service has, with commas between them. The first is the usual one",
}


def split(text):
    return [x.strip() for x in text.split(",") if x.strip()]


class CompanyService:
    TOKEN_VARIABLE = "COMPANY_LLM_TOKEN"  # a token in this environment variable is used without running the script

    @property
    def settings(self):
        saved = read_settings().get("llm_service")
        saved = saved if isinstance(saved, dict) else {}
        return {k: saved[k] if isinstance(saved.get(k), str) else "" for k in SERVICE_SETTINGS}

    @property
    def model_names(self):
        return split(self.settings["models"])

    def change(self, **changes):
        """Check and keep the settings that are given. The others stay as they are."""
        new = self.settings
        for k, x in changes.items():
            if x is not None:
                if not isinstance(x, str) or not x.isprintable():
                    raise StatError(f"{k} must be text on one line.")
                new[k] = x.strip()
        if new["address"]:
            self.check_address(new["address"])
        if new["key_header"] and not re.fullmatch(r"[A-Za-z0-9-]+", new["key_header"]):
            raise StatError("A header's name has only letters, digits and hyphens, such as x-api-key.")
        if new["token_script"]:
            if not Path(new["token_script"]).expanduser().is_file():
                raise StatError(f'There is no file "{new["token_script"]}".')
            if not new["key_header"]:
                raise StatError("With a token script, the key needs a header of its own. Fill in key_header too.")
        self.variables(new)
        for name in split(new["models"]):
            if not re.fullmatch(r"[\w.:@/\-]{1,200}", name):
                raise StatError(f'"{name}" is not a model\'s name. Put commas between the names.')
        write_setting("llm_service", new)
        if self.settings != new:
            raise StatError("Fly could not write its settings file, so these settings were not kept.")

    @staticmethod
    def check_address(address):
        try:
            found = urlsplit(address)
            good = found.scheme == "https" and found.hostname or found.scheme == "http" and found.hostname in ("127.0.0.1", "localhost")
            good = good and not (found.username or found.password or found.query or found.fragment)
        except ValueError:
            good = False
        if not good:
            raise StatError("The address must start with https:// and hold no password, ? or #.")

    @staticmethod
    def variables(settings):
        out = {}
        for x in split(settings["script_variables"]):
            name, equals, value = x.partition("=")
            if not equals or not re.fullmatch(r"\w+", name.strip()):
                raise StatError("Write the script's variables as NAME=value, with commas between them.")
            out[name.strip()] = value.strip()
        return out

    def token(self, settings):
        found = os.environ.get(self.TOKEN_VARIABLE, "").strip()
        if found or not settings["token_script"]:
            return found
        path = Path(settings["token_script"]).expanduser()
        problem = f"The token script {path} did not give a token. Run it in a terminal to see why."
        try:
            token = subprocess.run([sys.executable, str(path)], env={**os.environ, **self.variables(settings)}, capture_output=True,
                                   stdin=subprocess.DEVNULL, text=True, timeout=120, check=True, creationflags=QUIET).stdout.strip()
        except (OSError, ValueError, subprocess.SubprocessError):
            raise StatError(problem) from None
        if not token or not token.isascii() or any(c.isspace() for c in token):  # a message, not a token
            raise StatError(problem)
        return token

    def client(self, key):
        import anthropic
        settings = self.settings
        if not settings["address"]:
            raise StatError("Fill in the address of your company's service first.")
        if not settings["key_header"]:
            return anthropic.Anthropic(base_url=settings["address"], api_key=key)
        token = self.token(settings)
        headers = {settings["key_header"]: key}
        if token:
            return anthropic.Anthropic(base_url=settings["address"], auth_token=token, default_headers=headers)
        # With no token, the SDK still insists on a key of its own. The same key is all it may have.
        return anthropic.Anthropic(base_url=settings["address"], api_key=key, default_headers=headers)
