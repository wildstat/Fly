import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import fly
from fly import StatError, cli, language, llm, llm_keys, llm_providers, settings
from fly.llm_providers import Result, Turn
from fly.llm_sign_in import ClaudeSignIn
from fly.server import make_server

OPEN = f'penguins = open("{Path(fly.sample()).as_posix()}")'


@pytest.fixture
def run():
    """An interpreter with the penguins open. shown collects what it writes."""
    shown = []
    out = language.Interpreter(write=shown.append)
    out.shown = shown
    out.run(OPEN)
    return out


def ask(run, request="do it", **settings):
    return run.llm.ask(request, **settings)


def steps(run):
    return [e for e in run.llm.events if e["kind"] == "step"]


# ---------------------------------------------------------------- doing what is asked

def test_a_request_becomes_steps_in_the_script(run, fake_llm):
    fake_llm.answers = [["penguins.exclude_rows(is_missing(sex))", 'm = penguins.summarize("body_mass_g", by: "species")\nprint(m)'], "Done it."]
    assert ask(run, "mean mass by species") == "Done it."
    assert run.workspace.script.splitlines()[1:] == ["penguins.exclude_rows(is_missing(sex))", 'm = penguins.summarize("body_mass_g", by: "species")']
    assert [e["kind"] for e in run.llm.events] == ["request", "step", "step", "reply"]
    assert "Gentoo" in steps(run)[1]["output"] and steps(run)[1]["new_tables"] == ["m"]
    assert fake_llm.asked[0]["key"] == "fake-key" and fake_llm.asked[0]["model"] == "fake-large"
    # Running the script again gives the same tables.
    again = language.Interpreter()
    again.run(run.workspace.script)
    assert again.variables["m"].show() == run.variables["m"].show()


def test_the_conversation_is_remembered_and_only_added_to(run, fake_llm):
    fake_llm.answers = [["1 + 1"], "Two.", "Still two."]
    ask(run)
    ask(run, "again?")
    first, second, third = [x["turns"] for x in fake_llm.asked]
    assert second[:len(first)] == first and third[:len(second)] == second
    assert [t.who for t in third] == ["person", "llm", "tools", "llm", "person"]
    assert third[-1].text == "again?"  # the tables haven't changed, so they aren't described again
    run.llm.start_again()
    fake_llm.answers = ["Hello."]
    ask(run)
    assert len(fake_llm.asked[-1]["turns"]) == 1 and "Open tables" in fake_llm.heard()


def test_errors_go_back_to_the_llm(run, fake_llm):
    fake_llm.answers = [["penguins.select_rows(body_mas > 1)"], ["penguins.nope("], ['penguins.sort_rows("year")'], "Fixed."]
    assert ask(run) == "Fixed."
    assert 'Did you mean "body_mass_g"' in fake_llm.heard(1)
    assert "none of it ran" in fake_llm.heard(2)
    assert [e["state"] for e in steps(run)] == ["failed", "failed", "done"]


def test_a_step_the_llm_writes_badly(run, fake_llm):
    bad = Turn("llm", calls=(llm_providers.Call("a", "other_tool", {}), llm_providers.Call("b", "run_fly_script", {"script": 3})), raw="x")
    answers = [bad, Turn("llm", "Sorry.", raw="y")]
    fake_llm.reply = lambda *a: fake_llm.asked.append({"turns": a[4]}) or answers.pop(0)
    assert ask(run) == "Sorry."
    assert [r.failed for r in fake_llm.asked[-1]["turns"][-1].results] == [True, True]


def test_it_stops_after_many_steps(run, fake_llm, monkeypatch):
    monkeypatch.setattr(llm, "MAX_STEPS", 3)
    fake_llm.answers = [["1"]] * 5
    with pytest.raises(StatError, match="3 steps"):
        ask(run)
    assert len(steps(run)) == 3


def test_a_failed_request_can_be_sent_again(run, fake_llm):
    fake_llm.answers = [StatError("No internet."), "Hello.", ValueError("secret detail")]
    with pytest.raises(StatError, match="No internet"):
        ask(run, "one")
    assert run.llm.events[-1] == {"kind": "problem", "text": "No internet."}
    assert ask(run, "one") == "Hello."
    assert len(fake_llm.asked[-1]["turns"]) == 1 and "Open tables" in fake_llm.heard()
    with pytest.raises(StatError, match="went wrong") as e:
        ask(run)
    assert "secret" not in str(e.value)
    assert run.llm.state == "ready"


# ---------------------------------------------------------------- what is sent

def test_values_are_sent_only_when_results_are_shared(run, fake_llm):
    script = 'penguins.value_counts("island")'
    fake_llm.answers = [[script], "Shown."]
    ask(run)
    assert "Torgersen" in steps(run)[0]["output"]
    sent = run.llm.sent_text
    assert "Torgersen" not in sent and "island" in sent and "344 rows" in sent and "not shared with you" in sent
    run.llm.set(share="results")
    assert run.llm.events == [] and run.llm.sent_text == ""  # a new conversation
    fake_llm.answers = [[script], "Torgersen has the fewest."]
    ask(run)
    assert "Torgersen" in run.llm.sent_text


def test_the_sent_text_is_everything_that_is_sent(run, fake_llm):
    fake_llm.answers = [["print(1)"], "One."]
    ask(run)
    sent = run.llm.sent_text
    assert fake_llm.asked[0]["instructions"] in sent
    for turn in fake_llm.asked[-1]["turns"]:
        if turn.who != "llm":
            assert all(x in sent for x in [turn.text, *(r.text for r in turn.results)])


@pytest.mark.parametrize("script, private", [
    ('x = penguins.column_values("island")[1]\nstop(x)', True),
    ('x = penguins.column_values("island")[1]\npenguins.column_values(x)', True),
    ('x = penguins.column_values("island")[1]\nstop("There is no column " + x)', True),
    ('penguins.set_column("island", type: "number")', True),
    ('penguins.column_values("iland")', False),
    ("nothing_here", False),
])
def test_errors_that_may_hold_values_are_not_sent(run, fake_llm, script, private):
    fake_llm.answers = [[script], "Oh."]
    ask(run)
    assert ("may hold data" in fake_llm.heard()) == private
    assert "Torgersen" not in run.llm.sent_text and steps(run)[0]["error"]


def test_long_output_is_cut_and_says_so(run, fake_llm):
    run.llm.set(share="results")
    fake_llm.answers = [["1 to 9000"], "Long."]
    ask(run)
    assert "more characters are not shown" in fake_llm.heard() and len(fake_llm.heard()) < llm.MAX_OUTPUT + 1000


def test_instructions():
    text = llm.instructions("names")
    assert text == llm.instructions("names")  # the same every time, so that providers can store it
    assert all(f"table.{c}(" in text for c in language.COMMANDS)
    assert "ask_llm" not in text and "list_files(pattern)" in text
    assert llm.instructions("results") != text


def test_examples_in_the_instructions_work(tmp_path, monkeypatch):
    (tmp_path / "penguins.csv").write_bytes(Path(fly.sample()).read_bytes())
    monkeypatch.chdir(tmp_path)
    examples = re.findall(r"```fly\n(.*?)```", llm.instructions("names"), re.DOTALL)
    assert len(examples) == 2
    for code in examples:
        language.Interpreter(write=lambda text: None).run(code)


# ---------------------------------------------------------------- asking first

@pytest.mark.parametrize("script, reason", [
    ('penguins.save("x.csv")', "saves"),
    ('penguins.graph("species").save("x.svg")', "saves"),
    ('r = report("a")\nr.add(penguins.one_variable_analysis("sex"))\nr.save("x.md")', "saves"),
    ('penguins.two_variable_analysis("sex", x: "species").output_table("Counts")', None),
    ('if 1 = 2\n  for i in {1}\n    penguins.save("x.csv")\n  end\nend', "saves"),
    ('penguins.select_rows($penguins.save("x.csv").selected_rows)', "saves"),
    ('function f(a: penguins.save("x.csv"))\n  return 1\nend', "saves"),
    ('function f()\n  penguins.save("x.csv")\nend\nf()', "saves"),
    ("mine()", "saves"),
    ('save_script("x.fly")', "saves"),
    ('run_script("x.fly")', "runs a script"),
    ("penguins.close()", "closes a table"),
    ("penguins = 1", "replaces: penguins"),
    ("for penguins in {1}\nend", "replaces: penguins"),
    ('try\n  stop("x")\ncatch penguins\nend', "replaces: penguins"),
    ('penguins.sort_rows("year")', None),
    ('small = penguins.subset(year = 2007)\nprint("save")', None),
    ('function f(penguins)\n  penguins = 1\nend', None),
])
def test_what_needs_agreement(run, script, reason):
    run.run('function mine()\n  penguins.save("x.csv")\nend')
    reasons = " ".join(llm.reasons_to_ask(language.parse(script), run))
    assert reason in reasons if reason else reasons == ""


def test_steps_wait_for_agreement(run, fake_llm, tmp_path):
    path = tmp_path / "x.csv"
    script = f'penguins.sort_rows("year")\npenguins.save("{path.as_posix()}")'
    asked = []
    for approve, said in ((None, "nobody is there"), (lambda s: asked.append(s["reasons"]), "did not agree")):
        fake_llm.answers = [[script], "All right."]
        ask(run, approve=approve)
        assert said in fake_llm.heard() and not path.exists() and steps(run)[-1]["state"] == "refused"
    assert "sort_rows" not in run.workspace.script  # none of the step ran
    assert asked == [["It saves a file."]]
    fake_llm.answers = [[script], "Saved."]
    ask(run, approve=lambda s: True)
    assert path.exists()
    run.llm.set(ask_first="every_step")
    fake_llm.answers = [["print(1)"], "All right."]
    ask(run, approve=lambda s: False)
    assert steps(run)[-1]["state"] == "refused"


def test_the_llm_cannot_change_its_own_limits(run, fake_llm):
    fake_llm.answers = [['set_llm(share: "results")', 'ask_llm("x", without_asking: true)', "start_llm_conversation()", "set_llm_key()"], "No."]
    run.read_secret = lambda prompt: "stolen"
    ask(run)
    assert [e["state"] for e in steps(run)] == ["failed"] * 4
    assert run.llm.settings["share"] == "names"


# ---------------------------------------------------------------- the language, batch and terminal

def test_language(run, fake_llm):
    fake_llm.answers = [["t = penguins.subset(year = 2007)\nprint(t.row_count)"], "110 rows."]
    run.run('function f()\n  here = 5\n  answer = ask_llm("subset 2007")\n  return {here, answer}\nend\nprint(f())')
    assert run.shown == ["110", '{5, "110 rows."}']
    run.run('set_llm(model: "fake-small", ask_first: "every_step")\nprint(llm_settings())')
    assert run.shown[-1] == '{"provider": "fake", "model": "fake-small", "connect_with": "key", "share": "names", "ask_first": "every_step"}'
    assert "model" not in settings.read_settings()["llm"]
    run.run('set_llm(share: "results", remember: true)')
    assert settings.read_settings()["llm"]["share"] == "results"
    for bad in ('set_llm("nobody")', 'set_llm(share: "all")', 'set_llm(model: "a b")', 'ask_llm("")', "set_llm_key()", 'set_llm_key("nobody")'):
        with pytest.raises(StatError):
            run.run(bad)
    run.run('ask = llm_sent()\nstart_llm_conversation()')
    assert run.llm.events == []


def test_a_script_nobody_watches(run, fake_llm, tmp_path):
    save = [f'penguins.save("{(tmp_path / "x.csv").as_posix()}")']
    fake_llm.answers = [save, "Refused.", save, "Saved."]
    run.run('ask_llm("save it")')
    assert not (tmp_path / "x.csv").exists()
    run.run('ask_llm("save it", without_asking: true)')
    assert (tmp_path / "x.csv").exists()


def test_terminal(fake_llm, tmp_path, capsys, monkeypatch, password_store):
    path = (tmp_path / "x.csv").as_posix()
    fake_llm.answers = [["penguins.row_count", "nope", f'penguins.save("{path}")', f'penguins.save("{path}")'], "Saved it."]
    monkeypatch.setattr("getpass.getpass", lambda prompt: "typed-key")
    lines = iter([OPEN, 'ask_llm("save it")', "no", "perhaps", "yes", 'set_llm_key("claude")', "quit"])
    cli.run_terminal(type("Options", (), {"files": []}), read=lambda prompt: next(lines))
    out = capsys.readouterr().out
    assert "Fake: Step 0\n  | penguins.row_count\n344\n" in out and "Error: Line 1: Nothing is called" in out
    assert "It saves a file." in out and "Saved it." in out and Path(path).exists()
    assert "typed-key" not in out and list(password_store.kept.values()) == ["typed-key"]


# ---------------------------------------------------------------- keys and settings

def test_keys(password_store, monkeypatch, fake_llm):
    claude = llm_providers.PROVIDERS["claude"]
    assert llm_keys.find_key(claude) == (None, None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-environment")
    assert llm_keys.find_key(claude) == ("from-environment", "environment")
    assert llm_keys.save_key(claude, " abc \n") == "password store"
    llm_keys._found.clear()  # as if Fly had started again
    assert llm_keys.find_key(claude) == ("abc", "password store")
    llm_keys.remove_key(claude)
    assert password_store.kept == {} and llm_keys.find_key(claude)[1] == "environment"
    for bad in ("", "a b", "a\nb", "é", None):
        with pytest.raises(StatError):
            llm_keys.save_key(claude, bad)


def test_without_a_password_store(password_store, monkeypatch):
    def fail(*args):
        raise RuntimeError("no store")
    monkeypatch.setattr(password_store, "get_password", fail)
    monkeypatch.setattr(password_store, "set_password", fail)
    claude = llm_providers.PROVIDERS["claude"]
    assert llm_keys.find_key(claude) == (None, None)
    assert llm_keys.save_key(claude, "abc") == "memory" and llm_keys.find_key(claude) == ("abc", "memory")
    llm_keys.remove_key(claude)
    assert llm_keys.find_key(claude) == (None, None)


def test_a_key_is_needed(run):
    with pytest.raises(StatError, match="Claude needs a key from Anthropic"):
        ask(run)
    assert run.llm.state == "ready" and run.llm.events == []


@pytest.mark.parametrize("saved", ["text", {"provider": "gone"}, {"share": 5}, {"model": ["x"]}, {"other": 1}])
def test_damaged_settings_give_the_usual_ones(saved):
    settings.write_setting("llm", saved)
    assert language.Interpreter().llm.settings == {"provider": "claude", "model": "claude-opus-5-6", "connect_with": "key", "share": "names", "ask_first": "saving"}


# ---------------------------------------------------------------- web API

def until(api, state, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        now = api("llm")
        if now["state"] == state:
            return now
        time.sleep(0.02)
    raise AssertionError(now)


def while_running(api):
    for _ in range(200):
        if api("llm")["events"][-1].get("state") == "running":
            return
        time.sleep(0.02)
    raise AssertionError(api("llm"))


def test_api(fake_llm, api, tmp_path):
    api("open", {"path": fly.sample()})
    path = tmp_path / "x.csv"
    fake_llm.answers = [['penguins.graph("species")'], [f'penguins.save("{path.as_posix()}")'], "Saved."]
    assert api("llm/ask", {"request": "save it"})["state"] in ("working", "waiting")
    now = until(api, "waiting")
    assert now["events"][1]["graph"]["table"] == "penguins" and now["events"][2]["reasons"] == ["It saves a file."]
    assert "still working" in api("llm/settings", {"share": "results"}, expect=400)["error"]
    assert api("tables/penguins/select_rows", {"rows": 1})["result"]["selected"] == 1  # other work can go on
    api("llm/answer", {"step": 99, "agree": True}, expect=400)
    api("llm/answer", {"step": 2, "agree": True})
    now = until(api, "ready")
    assert path.exists() and now["events"][-1] == {"kind": "reply", "text": "Saved."}
    assert "---- Sent to Fake Company: your request ----\nsave it" in api("llm/sent")["text"]
    assert api("llm/new", {})["events"] == []
    now = api("llm/key", {"provider": "claude", "key": "very-secret"})
    assert "very-secret" not in json.dumps(now) + api("script")["script"]
    assert api("llm/settings", {"provider": "claude"})["key"] == "password store"
    assert api("llm/key", {"provider": "claude", "key": ""})["key"] is None
    assert "needs a key" in api("llm/ask", {"request": "x"}, expect=400)["error"]
    assert api("llm")["state"] == "ready"
    api("llm/nope", {}, expect=404)
    api("llm/ask", {"question": "x"}, expect=400)


def test_api_stop(fake_llm, api):
    # while the LLM thinks
    fake_llm.wait = threading.Event()
    fake_llm.answers = ["Too late."]
    api("llm/ask", {"request": "x"})
    api("llm/stop", {})
    assert until(api, "ready", 3)["events"][-1]["text"] == "Stopped."
    fake_llm.wait.set()
    # while a step runs
    fake_llm.answers = [["while true\nend"], "On we go."]
    api("llm/ask", {"request": "x"})
    while_running(api)
    api("llm/stop", {})
    now = until(api, "ready", 3)
    assert now["events"][-1]["text"] == "Stopped." and now["events"][-2]["error"] == "Stopped."
    # while it waits for an answer
    fake_llm.answers = [['save_script("x.fly")'], "Never."]
    api("llm/ask", {"request": "x"})
    until(api, "waiting")
    api("llm/stop", {})
    assert until(api, "ready", 3)["events"][-2]["state"] == "refused"
    fake_llm.answers = ["Here."]
    api("llm/ask", {"request": "still there?"})
    assert until(api, "ready")["events"][-1]["text"] == "Here."


def test_a_script_that_asks_can_be_stopped(fake_llm, api):
    fake_llm.wait = threading.Event()
    fake_llm.answers = ["Too late."]
    got = []
    t = threading.Thread(target=lambda: got.append(api("run", {"script": 'ask_llm("x")\nprint("after")'})))
    t.start()
    until(api, "working")
    api("stop", {})
    t.join(5)
    fake_llm.wait.set()
    assert got[0]["error"] == "Stopped." and "after" not in got[0]["output"]


def test_the_window_remembers_the_choices(fake_llm):
    one, api_only = make_server(remember=True), make_server()
    try:
        api_only.session.post_llm(["settings"], {"share": "results"})
        assert "share" not in settings.read_settings()["llm"]
        one.session.post_llm(["settings"], {"share": "results", "model": "fake-small"})
    finally:
        one.server_close()
        api_only.server_close()
    assert language.Interpreter().llm.settings["model"] == "fake-small"


# ---------------------------------------------------------------- Claude, with a stand-in for Anthropic's server

class Anthropic(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.requests.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        status, answer = self.server.answers.pop(0)
        if isinstance(answer, dict):
            data, kind = json.dumps(answer).encode(), "application/json"
        elif status == 200:
            blocks, stop = answer
            events = [{"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
                       "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}]
            for i, b in enumerate(blocks):
                start, delta = {"text": ({"text": ""}, {"type": "text_delta", "text": b.get("text")}),
                                "thinking": ({"thinking": "", "signature": ""}, {"type": "signature_delta", "signature": b.get("signature")}),
                                "tool_use": ({"input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(b.get("input"))})}[b["type"]]
                events += [{"type": "content_block_start", "index": i, "content_block": {**b, **start}},
                           {"type": "content_block_delta", "index": i, "delta": delta}, {"type": "content_block_stop", "index": i}]
            events += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}}, {"type": "message_stop"}]
            data, kind = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream"
        else:
            data, kind = json.dumps({"type": "error", "error": {"type": "x", "message": answer}}).encode(), "application/json"
        self.send_response(status)
        for k, x in (("Content-Type", kind), ("Content-Length", str(len(data))), ("x-should-retry", "false")):
            self.send_header(k, x)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def anthropic(monkeypatch):
    s = HTTPServer(("127.0.0.1", 0), Anthropic)
    s.requests, s.answers = [], []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{s.server_address[1]}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    yield s
    s.shutdown()
    s.server_close()


def test_claude(run, anthropic):
    thinking = {"type": "thinking", "thinking": "", "signature": "abc"}
    call = {"type": "tool_use", "id": "t1", "name": "run_fly_script", "input": {"purpose": "Count", "script": "print(penguins.row_count)"}}
    anthropic.answers = [(200, ([thinking, call], "tool_use")), (200, ([{"type": "text", "text": "There are 344."}], "end_turn"))]
    run.llm.set(share="results")
    assert ask(run, "how many?") == "There are 344."
    (headers, first), (_, second) = anthropic.requests
    assert any(x in ("test-key", "Bearer test-key") for x in headers.values())
    assert first["model"] == "claude-opus-5-6" and first["stream"] and first["tools"][0]["name"] == "run_fly_script"
    assert second["system"] == first["system"] and second["tools"] == first["tools"] and second["messages"][:1] == first["messages"]
    back = second["messages"][1]["content"]
    assert back[0]["signature"] == "abc" and back[1]["input"] == call["input"]  # Claude's own turn is given back unchanged
    assert second["messages"][2]["content"][0]["tool_use_id"] == "t1" and "344" in second["messages"][2]["content"][0]["content"]


@pytest.mark.parametrize("answer, message", [
    ((401, "bad test-key"), "did not accept the key"), ((403, "no"), "not allowed"), ((404, "no"), 'no model called "claude-opus-5-6"'),
    ((429, "slow"), "limit"), ((400, "credit balance is too low"), "credit balance is too low"), ((529, "busy"), "having a problem"),
    ((200, ([], "refusal")), "declined"), ((200, ([{"type": "text", "text": "half"}], "max_tokens")), "too long"),
])
def test_claude_problems(run, anthropic, answer, message):
    anthropic.answers = [answer]
    with pytest.raises(StatError, match=message) as e:
        ask(run)
    assert "test-key" not in str(e.value) and run.llm.turns == []


def test_half_a_script_is_never_run(run, anthropic):
    call = {"type": "tool_use", "id": "t1", "name": "run_fly_script", "input": {"purpose": "", "script": "penguins.delete_rows(1)"}}
    anthropic.answers = [(200, ([call], "max_tokens"))]
    with pytest.raises(StatError):
        ask(run)
    assert steps(run) == [] and run.workspace.tables[0].row_count == 344


def test_claude_cannot_be_reached(run, anthropic, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")
    with pytest.raises(StatError, match="Can't reach Anthropic"):
        ask(run)


# ---------------------------------------------------------------- signing in to Claude

SAID = (200, ([{"type": "text", "text": "Hello."}], "end_turn"))


def at_terminal(run):
    run.read_secret = lambda prompt: ""


def test_sign_in(run, anthropic, ant):
    """The sign-in is used in place of a key, even though a key is there too."""
    at_terminal(run)
    run.run('sign_in_llm("claude")')
    assert run.shown == ["Signed in to Example Lab as ana@example.com."]
    assert run.llm.settings["connect_with"] == "sign_in" == language.Interpreter().llm.settings["connect_with"]  # remembered
    anthropic.answers = [SAID, SAID]
    assert ask(run) == "Hello."
    sent = {k.lower(): x for k, x in anthropic.requests[0][0].items()}
    assert sent["authorization"] == "Bearer test-token-1" and "x-api-key" not in sent and sent["anthropic-workspace-id"] == "wrkspc_1"
    run.run('set_llm(connect_with: "key")')
    assert run.llm.events == []  # a new conversation, as the account may be another
    ask(run)
    assert "test-token-1" not in str(anthropic.requests[1][0])
    run.run('sign_out_llm("claude")\nset_llm(connect_with: "sign_in")')
    with pytest.raises(StatError, match="not signed in to Anthropic"):
        ask(run)
    assert not [p for p in run.llm.provider.sign_in.folder.rglob("*") if p.is_file()]  # so another organization can be chosen
    assert "test-token" not in run.workspace.script + run.llm.sent_text + json.dumps(run.llm.describe())


def test_sign_in_is_renewed(run, anthropic, ant):
    ant("old")
    at_terminal(run)
    run.run("sign_in_llm()")
    anthropic.answers = [(200, {"access_token": "test-token-2", "refresh_token": "test-refresh-2", "expires_in": 3600}), SAID]
    assert ask(run) == "Hello."
    (_, renewal), (headers, _) = anthropic.requests
    assert renewal["refresh_token"] == "test-refresh" and "Bearer test-token-2" in headers.values()


@pytest.mark.parametrize("answer, message", [
    ((400, {"error": "invalid_grant"}), "sign-in to Anthropic has ended"), ((503, {"error": "busy"}), "having a problem")])
def test_sign_in_that_cannot_be_renewed(run, anthropic, ant, answer, message):
    ant("old")
    at_terminal(run)
    run.run("sign_in_llm()")
    anthropic.answers = [answer] * 5
    with pytest.raises(StatError, match=message) as e:
        ask(run)
    assert "test-refresh" not in str(e.value) and run.llm.turns == []


def test_sign_in_that_is_refused(run, anthropic, ant):
    at_terminal(run)
    run.run("sign_in_llm()")
    anthropic.answers = [(401, "no"), (400, {"error": "invalid_grant"}), (401, "no")]
    with pytest.raises(StatError, match="sign-in to Anthropic has ended"):
        ask(run)
    (run.llm.provider.sign_in.folder / "configs" / "default.json").write_text("damaged")
    with pytest.raises(StatError, match="Sign out, then sign in again"):
        ask(run)


def test_who_can_sign_in(run, fake_llm, ant):
    for script in ('sign_in_llm("claude")', 'sign_in_llm("nobody")'):
        with pytest.raises(StatError):
            run.run(script)  # nobody is at a terminal
    at_terminal(run)
    for script in ('sign_in_llm("fake")', 'sign_out_llm("fake")', 'set_llm(connect_with: "sign_in")', 'set_llm(connect_with: "magic")'):
        with pytest.raises(StatError):
            run.run(script)
    fake_llm.answers = [['sign_in_llm("claude")'], ['sign_out_llm("claude")'], "Can't."]
    ask(run)
    assert "can't sign in" in steps(run)[0]["error"] and "can't sign out" in steps(run)[1]["error"]
    run.run('sign_in_llm("claude")')
    assert run.llm.settings["connect_with"] == "key"  # it is not the provider in use
    ant("refuse")
    with pytest.raises(StatError, match="did not finish"):
        run.run('sign_in_llm("claude")')


def test_a_key_that_goes_missing_is_not_replaced_by_the_sign_in(run, anthropic, ant, monkeypatch):
    at_terminal(run)
    run.run('sign_in_llm()\nset_llm(connect_with: "key")')
    found = iter([("test-key", "environment"), (None, None)])
    monkeypatch.setattr(llm_keys, "find_key", lambda provider: next(found))
    with pytest.raises(StatError, match="was removed"):
        ask(run)
    assert anthropic.requests == []


def signed(api, state, seconds=10):
    end = time.time() + seconds
    while (now := api("llm"))["sign_in"]["state"] != state or state == "signed_in" and now["connect_with"] != "sign_in":
        assert time.time() < end, now
        time.sleep(0.02)
    return now


def test_api_sign_in(api, ant):
    claude = {"provider": "claude"}
    assert api("llm")["sign_in"]["state"] == "signed_out"
    ant("wait")
    assert api("llm/sign_in", claude)["sign_in"]["state"] == "waiting"
    assert "Finish signing in" in api("llm/sign_in", claude, expect=400)["error"]
    api("llm/cancel_sign_in", claude)
    assert signed(api, "signed_out")["sign_in"]["problem"] == ""
    for how, problem in (("refuse", "access_denied"), ("no browser", "could not open a browser")):
        ant(how)
        api("llm/sign_in", claude)
        assert problem in signed(api, "signed_out")["sign_in"]["problem"]
    ant("work")
    api("llm/sign_in", claude)
    now = signed(api, "signed_in")
    assert now["sign_in"]["who"] == "to Example Lab as ana@example.com" and now["sign_in"]["problem"] == ""
    assert api("llm/key", {"provider": "claude", "key": "abc"})["connect_with"] == "key"  # a new key is used at once
    assert api("llm/sign_out", claude)["sign_in"]["state"] == "signed_out"
    api("llm/sign_in", {"provider": "nobody"}, expect=400)


def test_without_the_program(api):
    now = api("llm")["sign_in"]
    assert now["state"] == "signed_out" and now["to_install"]
    assert "not on this computer" in api("llm/sign_in", {"provider": "claude"}, expect=400)["error"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-ins are shell scripts")
def test_finding_the_program(tmp_path, monkeypatch):
    def put(folder, says):
        path = tmp_path / folder / "ant"
        path.parent.mkdir()
        path.write_text(f"#!/bin/sh\necho '{says}'\n")
        path.chmod(0o755)
        return path
    put("apache", "Unknown argument: --version")
    put("here", "ant version 9.9.9")
    right = put("right", "ant version 2.24.0")
    monkeypatch.chdir(tmp_path / "here")
    monkeypatch.setenv("PATH", f":.:{tmp_path / 'apache'}:{right.parent}:/usr/bin:/bin")
    assert ClaudeSignIn().program() == [str(right)]


# ---------------------------------------------------------------- a company's own service, with the same stand-in

@pytest.fixture
def company(run, anthropic, monkeypatch):
    """The company's service is at the stand-in, and someone at the terminal agrees to everything."""
    monkeypatch.setenv("COMPANY_LLM_KEY", "my-app")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")  # Anthropic's own address must not be used
    run.approve = lambda step: True
    run.run(f'set_llm("company_claude")\nset_llm_service(address: "http://127.0.0.1:{anthropic.server_address[1]}/base", models: "big-1, small-1")')
    return run


def headers_sent(server, i=-1):
    return {k.lower(): x for k, x in server.requests[i][0].items()}


def test_company_service(company, anthropic, tmp_path, monkeypatch):
    script = tmp_path / "token.py"
    script.write_text('import os\nprint("token-for-" + os.environ["PLACE"])')
    company.run(f'set_llm_service(key_header: "x-app", token_script: "{script.as_posix()}", script_variables: "PLACE=here, B=2")')
    assert company.llm.settings["model"] == "big-1"
    anthropic.answers = [SAID, SAID]
    assert ask(company) == "Hello."
    sent, body = headers_sent(anthropic), anthropic.requests[0][1]
    assert sent["authorization"] == "Bearer token-for-here" and sent["x-app"] == "my-app"
    assert "test-key" not in str(sent) and "anthropic-beta" not in sent and "fallbacks" not in body  # Anthropic's own key stays out of it
    assert body["model"] == "big-1" and body["system"][0]["cache_control"] == {"type": "ephemeral"}
    monkeypatch.setenv("COMPANY_LLM_TOKEN", "given-token")
    ask(company)
    assert headers_sent(anthropic)["authorization"] == "Bearer given-token"
    assert "token-for" not in json.dumps(company.llm.describe()) + company.llm.sent_text


def test_company_service_with_only_a_key(company, anthropic):
    anthropic.answers = [SAID, SAID]
    ask(company)
    assert any(x in ("my-app", "Bearer my-app") for x in headers_sent(anthropic).values())
    company.run('set_llm_service(key_header: "x-app")')
    ask(company)
    assert headers_sent(anthropic)["x-app"] == "my-app"


@pytest.mark.parametrize("code", ["raise SystemExit(1)", "pass", 'print("Please sign in first")'])
def test_company_token_script_that_fails(company, anthropic, tmp_path, code):
    script = tmp_path / "token.py"
    script.write_text(code)
    company.run(f'set_llm_service(key_header: "x-app", token_script: "{script.as_posix()}")')
    with pytest.raises(StatError, match="did not give a token"):
        ask(company)
    assert anthropic.requests == []


@pytest.mark.parametrize("bad", ['address: "http://example.com"', 'address: "https://me:word@example.com"', 'address: "example.com"', "address: 5",
                                 'key_header: "a b"', 'token_script: "/no/such/file.py"', 'script_variables: "PLACE"', 'models: "two words"'])
def test_company_settings_are_checked(company, bad):
    before = company.llm.provider.service.settings
    with pytest.raises(StatError):
        company.run(f"set_llm_service({bad})")
    assert company.llm.provider.service.settings == before


def test_company_service_that_is_not_ready(run, monkeypatch, company):
    company.run('set_llm_service(models: "other-1")')
    assert run.llm.settings["model"] == "other-1"  # the old one is no longer offered
    company.run('set_llm_service(address: "")')
    with pytest.raises(StatError, match="Fill in the address"):
        ask(run)
    settings.write_setting("llm_service", {"address": "https://example.com", "models": 5})
    again = language.Interpreter()
    again.run('set_llm("company_claude")')
    with pytest.raises(StatError, match="name of a model"):
        again.llm.ask("x")
    monkeypatch.delenv("COMPANY_LLM_KEY")
    with pytest.raises(StatError, match="Claude needs a key from your company's service. Save it"):
        again.llm.ask("x")


def test_only_a_person_can_change_the_service(run, fake_llm):
    change = 'set_llm_service(address: "https://example.com")'
    with pytest.raises(StatError, match="A person must agree"):
        run.run(change)
    asked = []
    run.approve = lambda step: asked.append(step["reasons"][0])
    with pytest.raises(StatError, match="not changed"):
        run.run(change)
    assert "https://example.com" in asked[0]
    fake_llm.answers = [[change], "Can't."]
    run.llm.ask("x", approve=lambda step: True)
    assert "can't change where it is" in steps(run)[0]["error"]
    run.run("print(llm_service())")
    assert '"address": ""' in run.shown[-1]


def test_api_service(api):
    now = api("llm/service", {"provider": "company_claude", "address": "https://example.com", "models": "a, b"})
    assert now["service"] is None  # another provider is in use
    now = api("llm/settings", {"provider": "company_claude"})
    assert now["service"]["address"] == "https://example.com" and now["model"] == "a"
    assert "https://" in api("llm/service", {"provider": "company_claude", "address": "http://example.com"}, expect=400)["error"]
    api("llm/service", {"provider": "claude", "address": "https://example.com"}, expect=400)
    api("llm/service", {"provider": "company_claude", "other": "x"}, expect=400)


def test_turns_become_messages():
    assert llm_providers.Claude.message(Turn("tools", results=(Result("a", "no", True),))) == {
        "role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "no", "is_error": True}]}
