import json
import sys
import threading
import urllib.error
import urllib.request

import keyring
import keyring.backend
import pytest

import fly
from fly import llm_keys, llm_providers, settings
from fly.llm_sign_in import ClaudeSignIn
from fly.server import make_server


@pytest.fixture
def penguins():
    return fly.open(fly.sample())


@pytest.fixture
def people():
    return fly.table("people", {"name": ["Ana", "Ben", "Cy", None], "age": [34, 51, None, 28], "sex": ["F", "M", "M", "F"]})


def contents(t):
    """Everything about a table, for comparing two of them."""
    return (t.name, t.row_count, t.selected_rows, t.excluded_rows,
            [(t.column_settings(c), t.column_values(c)) for c in t.column_names])


class Client:
    """Talks to the API the way another program would."""

    def __init__(self, port, token="test-token"):
        self.address, self.token = f"http://127.0.0.1:{port}/api/", token

    def __call__(self, path, body=None, expect=200, **headers):
        request = urllib.request.Request(self.address + path, None if body is None else json.dumps(body).encode(),
                                         {"X-Fly-Token": self.token, **headers})
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                status, data = reply.status, json.load(reply)
        except urllib.error.HTTPError as e:
            status, data = e.code, json.load(e)
        assert status == expect, data
        return data


@pytest.fixture
def server():
    s = make_server(token="test-token")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def api(server):
    return Client(server.server_address[1])


# ---- LLMs. No test talks to a real one, reads this computer's keys or changes its settings.

class PasswordStore(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        self.kept = {}

    def get_password(self, service, name):
        return self.kept.get((service, name))

    def set_password(self, service, name, password):
        self.kept[service, name] = password

    def delete_password(self, service, name):
        del self.kept[service, name]


@pytest.fixture(autouse=True)
def password_store(monkeypatch, tmp_path_factory):
    folder = tmp_path_factory.mktemp("settings")
    monkeypatch.setattr(settings, "settings_file", lambda: folder / "settings.json")
    monkeypatch.setattr(llm_keys, "_found", {})
    monkeypatch.delenv("COMPANY_LLM_TOKEN", raising=False)
    for p in llm_providers.PROVIDERS.values():
        monkeypatch.delenv(p.key_variable, raising=False)
    monkeypatch.setattr(llm_providers.Claude, "sign_in", signing := ClaudeSignIn())
    monkeypatch.setattr(signing, "program", lambda: None)
    before, store = keyring.get_keyring(), PasswordStore()
    keyring.set_keyring(store)
    yield store
    keyring.set_keyring(before)


# Does what Anthropic's program ant does, as far as Fly can tell. A file called "how" beside it says how the sign-in goes.
FAKE_ANT = """
import json, os, sys, time
from pathlib import Path
folder, how = Path(os.environ["ANTHROPIC_CONFIG_DIR"]), Path(__file__).with_name("how").read_text()
kept, made = folder / "credentials" / "default.json", folder / "configs" / "default.json"
assert not any(k in os.environ for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL")) and sys.argv[1] == "auth"
if sys.argv[2] == "login":
    if how == "no browser":
        print("(couldn't launch browser automatically: none)", file=sys.stderr, flush=True)
    if how in ("wait", "no browser"):
        time.sleep(30)
    if how == "refuse":
        sys.exit("access_denied")
    for p in (kept, made):
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    made.write_text(json.dumps({"version": "1.0", "authentication": {"type": "user_oauth", "client_id": "test-client"}, "workspace_id": "wrkspc_1"}))
    kept.write_text(json.dumps({"version": "1.0", "type": "oauth_token", "access_token": "test-token-1", "refresh_token": "test-refresh",
                                "expires_at": int(time.time()) + (3600 if how == "work" else -10)}))
    made.chmod(0o600)
    kept.chmod(0o600)
elif sys.argv[2] == "logout":
    kept.unlink()
elif kept.exists():
    print("Credentials\\n  Logged in to Example Lab as ana@example.com")
"""


@pytest.fixture
def ant(monkeypatch, tmp_path, password_store):
    """A stand-in for the program that signs in to Anthropic. Call it to say how the next sign-in goes."""
    program, how = tmp_path / "ant.py", tmp_path / "how"
    program.write_text(FAKE_ANT, encoding="utf-8")
    how.write_text("work")
    monkeypatch.setattr(llm_providers.PROVIDERS["claude"].sign_in, "program", lambda: [sys.executable, str(program)])
    yield how.write_text
    llm_providers.PROVIDERS["claude"].sign_in.cancel()


class FakeLLM(llm_providers.Provider):
    """An LLM whose answers are written beforehand: text for a reply, or a list of scripts to run."""

    name, title, company = "fake", "Fake", "Fake Company"
    key_variable, key_page = "FAKE_LLM_KEY", "https://example.com/keys"
    models = (llm_providers.Model("fake-large", "Large", "Best"), llm_providers.Model("fake-small", "Small", "Cheap"))

    def __init__(self):
        self.answers, self.asked, self.wait = [], [], None

    def reply(self, key, model, instructions, tools, turns, stopped):
        self.asked.append({"key": key, "model": model, "instructions": instructions, "turns": turns})
        answer = self.answers.pop(0)
        if self.wait:
            self.wait.wait(10)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, str):
            return llm_providers.Turn("llm", answer, raw=answer)
        calls = tuple(llm_providers.Call(f"call {i}", "run_fly_script", {"purpose": f"Step {i}", "script": s}) for i, s in enumerate(answer))
        return llm_providers.Turn("llm", "", calls=calls, raw=answer)

    def heard(self, i=-1):
        """What the last turn told the LLM."""
        turn = self.asked[i]["turns"][-1]
        return turn.text or "\n".join(r.text for r in turn.results)


@pytest.fixture
def fake_llm(monkeypatch, password_store):
    """A second provider beside Claude, already chosen and with a key."""
    fake = FakeLLM()
    monkeypatch.setitem(llm_providers.PROVIDERS, "fake", fake)
    monkeypatch.setenv("FAKE_LLM_KEY", "fake-key")
    settings.write_setting("llm", {"provider": "fake"})
    return fake
