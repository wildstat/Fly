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


def test_a_mistake_in_fly_does_not_end_the_conversation(run, fake_llm, monkeypatch):
    """Every call gets a result whatever goes wrong, as providers refuse to go on without one."""
    def broken(*args):
        raise ValueError("secret detail")
    monkeypatch.setattr(llm, "describe_tables", lambda tables: "No tables.")
    monkeypatch.setattr(llm, "reasons_to_ask", broken)
    fake_llm.answers = [["1", "2"], "Sorry."]
    assert ask(run) == "Sorry."
    assert [r.failed for r in fake_llm.asked[-1]["turns"][-1].results] == [True, True]
    assert "ValueError" in fake_llm.heard() and "secret" not in fake_llm.heard()
    assert [e["state"] for e in steps(run)] == ["failed", "failed"]


@pytest.mark.parametrize("problem", [language.Stopped(), KeyboardInterrupt(), StatError("no")])
def test_a_step_that_is_cut_short_does_not_end_the_conversation(run, fake_llm, problem):
    def approve(step):
        raise problem
    fake_llm.answers = [['penguins.save("x.csv")', "2"], "Hello again."]
    with pytest.raises(type(problem)):
        run.llm.ask("save it", approve)
    assert len(run.llm.turns[-1].results) == 2 and steps(run)[0]["state"] == "failed"
    assert ask(run) == "Hello again." and run.llm.state == "ready"


def test_the_llm_sees_its_own_words_but_no_data(run, fake_llm):
    fake_llm.answers = [['stop("No file was found.")'], ['x = penguins.column_values("island")[1]\nif x = "Torgersen"\n  stop(x)\nend'], "Done."]
    ask(run)
    assert "No file was found." in fake_llm.heard(1) and "not shared with you" in fake_llm.heard(2)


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
    (tmp_path / "clinic_visits.csv").write_text("a\n1\n")
    monkeypatch.chdir(tmp_path)
    examples = re.findall(r"```fly\n(.*?)```", llm.instructions("names"), re.DOTALL)
    assert len(examples) == 3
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
    assert run.shown[-1] == '{"provider": "fake", "model": "fake-small", "share": "names", "ask_first": "every_step"}'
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
    assert f"Your API key is saved in {llm_keys.PLACE}." in out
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


def test_where_the_key_is_said_to_be(monkeypatch, api):
    place = {"darwin": "this Mac's Keychain", "win32": "Windows Credential Manager"}.get(sys.platform, "this computer's keyring")
    assert llm_keys.PLACE == place
    assert api("llm")["key_note"] == ""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "abc")
    assert api("llm")["key_note"] == "Your API key comes from the environment variable ANTHROPIC_API_KEY."


def test_without_a_password_store(password_store, monkeypatch):
    def fail(*args):
        raise RuntimeError("no store")
    monkeypatch.setattr(password_store, "get_password", fail)
    monkeypatch.setattr(password_store, "set_password", fail)
    claude = llm_providers.PROVIDERS["claude"]
    assert llm_keys.find_key(claude) == (None, None)
    assert llm_keys.save_key(claude, "abc") == "memory" and llm_keys.find_key(claude) == ("abc", "memory")
    assert "is not saved" in llm_keys.key_note(claude, "memory")
    llm_keys.remove_key(claude)
    assert llm_keys.find_key(claude) == (None, None)


def test_a_key_is_needed(run):
    with pytest.raises(StatError, match="Claude needs a key from Anthropic"):
        ask(run)
    assert run.llm.state == "ready" and run.llm.events == []


def test_settings_from_another_version_keep_what_still_holds():
    settings.write_setting("llm", {"provider": "gone", "model": "its-model", "connect_with": "sign_in", "share": "results", "ask_first": "every_step"})
    now = language.Interpreter().llm.settings
    assert (now["provider"], now["model"]) == ("claude", "claude-opus-5-6")
    assert (now["share"], now["ask_first"]) == ("results", "every_step")


def test_a_key_that_goes_missing_is_not_replaced_by_another_sign_in(run, anthropic, monkeypatch):
    """Without a key, Anthropic's Python package would use a sign-in that belongs to another program."""
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "someone-elses")
    found = iter([("test-key", "environment"), (None, None)])
    monkeypatch.setattr(llm_keys, "find_key", lambda provider: next(found))
    with pytest.raises(StatError, match="was removed"):
        ask(run)
    assert anthropic.requests == []


@pytest.mark.parametrize("saved", ["text", {"provider": "gone"}, {"share": 5}, {"model": ["x"]}, {"other": 1}])
def test_damaged_settings_give_the_usual_ones(saved):
    settings.write_setting("llm", saved)
    assert language.Interpreter().llm.settings == {"provider": "claude", "model": "claude-opus-5-6", "share": "names", "ask_first": "saving"}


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
        if status == 200:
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


def test_turns_become_messages():
    assert llm_providers.Claude.message(Turn("tools", results=(Result("a", "no", True),))) == {
        "role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "no", "is_error": True}]}


# ---------------------------------------------------------------- ChatGPT and Grok, with a stand-in for their servers

class Responses(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.requests.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"]))), self.path))
        status, answer = self.server.answers.pop(0)
        if status == 200:
            kind = "text/event-stream"
            data = "".join(f"event: {e['type']}\ndata: {json.dumps({**e, 'sequence_number': i})}\n\n" for i, e in enumerate(answer)).encode()
        else:
            data, kind = json.dumps(answer).encode(), "application/json"
        self.send_response(status)
        for k, x in (("Content-Type", kind), ("Content-Length", str(len(data))), ("x-should-retry", "false")):
            self.send_header(k, x)
        self.end_headers()
        self.wfile.write(data)


def response(*output, status="completed", **more):
    whole = {"id": "r", "object": "response", "created_at": 1, "model": "m", "output": list(output), "status": status, "error": None,
             "incomplete_details": None, "instructions": None, "metadata": {}, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], **more}
    return 200, [{"type": "response.created", "response": {**whole, "status": "in_progress", "output": []}}, {"type": f"response.{status}", "response": whole}]


def says(text, kind="output_text"):
    part = {"type": kind, "text": text, "annotations": []} if kind == "output_text" else {"type": kind, "refusal": text}
    return {"type": "message", "id": "m1", "role": "assistant", "status": "completed", "phase": "final_answer", "content": [part]}


def calls(script, arguments=None):
    return {"type": "function_call", "id": "f1", "call_id": "c1", "name": "run_fly_script", "status": "completed",
            "arguments": arguments or json.dumps({"purpose": "Count", "script": script})}


@pytest.fixture(params=["chatgpt", "grok"])
def other(request, monkeypatch, password_store, run):
    """ChatGPT or Grok, chosen and with a key."""
    s = HTTPServer(("127.0.0.1", 0), Responses)
    s.requests, s.answers = [], []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{s.server_address[1]}/v1"
    s.provider = llm_providers.PROVIDERS[request.param]
    s.move = lambda to: monkeypatch.setenv("OPENAI_BASE_URL", to) if request.param == "chatgpt" else monkeypatch.setattr(s.provider, "address", to)
    s.move(address)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv(s.provider.key_variable, "test-key")
    run.llm.set(provider=request.param)
    yield s
    s.shutdown()
    s.server_close()


def test_chatgpt_and_grok(run, other):
    thought = {"type": "reasoning", "id": "t1", "summary": [], "encrypted_content": "abc"}
    call = calls("print(penguins.row_count)")
    other.answers = [response(thought, call), response(says("There are 344.")), response(says("Yes."))]
    run.llm.set(share="results")
    assert ask(run, "how many?") == "There are 344." and ask(run, "sure?") == "Yes."
    (headers, first, path), (_, second, _), (_, third, _) = other.requests
    assert path == "/v1/responses" and "Bearer test-key" in headers.values()
    assert first["model"] == other.provider.models[0].name and first["stream"] and first["tools"][0]["name"] == "run_fly_script"
    assert first["store"] is False and first["include"] == ["reasoning.encrypted_content"]
    assert first["input"] == [{"role": "user", "content": first["input"][0]["content"]}] and "how many?" in first["input"][0]["content"]
    assert second["instructions"] == first["instructions"] and second["tools"] == first["tools"]
    assert second["input"][:3] == [*first["input"], thought, call]  # the LLM's own turn is given back unchanged
    assert second["input"][3]["call_id"] == "c1" and "344" in second["input"][3]["output"]
    assert third["input"][:5] == [*second["input"], says("There are 344.")]


@pytest.mark.parametrize("answer, message", [
    ((401, {"error": {"message": "bad test-key"}}), "did not accept the key"),
    ((400, {"code": "invalid-argument", "error": "Incorrect API key provided."}), "did not accept the key"),
    ((403, {"code": "x", "error": "The team is blocked"}), "not allowed to do that.*The team is blocked"),
    ((404, {"error": {"message": "no"}}), "has no model called"),
    ((429, {"error": {"message": "No credit is left", "code": "credit_balance_exhausted"}}), "reached its limit: No credit is left"),
    ((400, {"error": {"message": "x", "code": "context_length_exceeded"}}), "too long for the model"),
    ((400, {"error": {"message": "Bad setting"}}), "It says: Bad setting"), ((422, "odd"), "It says: odd"), ((400, {}), "It says: error 400"),
    ((503, {"error": {"message": "busy"}}), "having a problem"),
    ((200, [{"type": "error", "error": {"message": "It broke"}}]), "could not finish.*It broke"), ((200, []), "stopped before it had finished"),
    (response(status="failed", error={"code": "server_error", "message": "It fell over"}), "It fell over"),
    (response(status="incomplete", incomplete_details={"reason": "content_filter"}), "declined"),
    (response(status="incomplete", incomplete_details={"reason": "tired"}), "stopped early .tired"),
    (response(says("I can't", "refusal")), "declined"), (response(calls("", "{half")), "could not be read"),
])
def test_chatgpt_and_grok_problems(run, other, answer, message):
    other.answers = [answer]
    with pytest.raises(StatError, match=message) as e:
        ask(run)
    assert "test-key" not in str(e.value) and run.llm.turns == []


def test_chatgpt_and_grok_never_run_half_a_script(run, other):
    other.answers = [response(calls("penguins.delete_rows(1)"), status="incomplete", incomplete_details={"reason": "max_output_tokens"})]
    with pytest.raises(StatError, match="too long to finish"):
        ask(run)
    assert steps(run) == [] and run.workspace.tables[0].row_count == 344


def test_chatgpt_and_grok_cannot_be_reached(run, other):
    other.move("http://127.0.0.1:1/v1")
    with pytest.raises(StatError, match=f"Can't reach {other.provider.company}"):
        ask(run)


def test_what_is_meant_for_openai_is_not_sent_to_grok(run, other, monkeypatch):
    for name, value in (("OPENAI_ORG_ID", "our-group"), ("OPENAI_PROJECT_ID", "our-project"), ("OPENAI_CUSTOM_HEADERS", "X-Pass: our-pass"),
                        ("OPENAI_ADMIN_KEY", "our-admin")):
        monkeypatch.setenv(name, value)
    other.answers = [response(says("Hello."))]
    ask(run)
    if other.provider.name == "grok":
        assert "our-" not in str(other.requests[0][0])


def test_each_provider_has_its_own_key(run, password_store):
    providers = [llm_providers.PROVIDERS[n] for n in ("claude", "chatgpt", "grok")]
    for p in providers:
        run.llm.save_key(p, f"{p.name}-key")
    assert [llm_keys.find_key(p)[0] for p in providers] == ["claude-key", "chatgpt-key", "grok-key"]
    llm_keys.remove_key(providers[1])
    assert [llm_keys.find_key(p)[0] for p in providers] == ["claude-key", None, "grok-key"]


def test_a_new_key_starts_a_new_conversation(run, fake_llm):
    run.llm.set(provider="fake")
    fake_llm.answers = ["Hello."]
    ask(run)
    run.llm.save_key(llm_providers.PROVIDERS["grok"], "abc")
    assert run.llm.turns
    run.llm.save_key(fake_llm, "abc")
    assert not run.llm.turns and not run.llm.events


# ---------------------------------------------------------------- opening a file by its name

SEARCH = '''found = {}
for folder in {"", "data/", "~/", "~/Documents/", "~/Downloads/", "~/Desktop/"}
  for ending in {".flytable", ".csv", ".tsv", ".txt"}
    path = join_text(folder, "clinic_visits", ending)
    if file_exists(path) = 1
      found = join_lists(found, path)
    end
  end
end
if size(found) = 0
  stop("No clinic_visits file was found in the places searched.")
end
if size(found) > 1
  print(found)
  stop("More than one clinic_visits file was found.")
end
clinic_visits = open(found[1])
print(clinic_visits)'''
FIND = '''found = find_files("clinic_visits")
print(found)
if size(found) = 0
  stop("No file was found.")
end
clinic_visits = open(found[1])'''


@pytest.fixture
def dropbox(tmp_path, monkeypatch):
    """A home folder like a Mac's, with a file deep inside Dropbox."""
    home = tmp_path / "home"
    folder = home / "Library" / "CloudStorage" / "Dropbox" / "Research" / "Visits" / "files-to-open"
    folder.mkdir(parents=True)
    (folder / "clinic_visits.csv").write_text("Patient ID,Age\n00001,22\n00002,20\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(home)
    return folder


@pytest.mark.parametrize("name", ["claude", "chatgpt", "grok"])
def test_opening_a_file_by_its_name(run, dropbox, monkeypatch, name):
    """A conversation that a person had: the second step failed inside Fly, and then nothing more could be asked."""
    provider = llm_providers.PROVIDERS[name]
    monkeypatch.setenv(provider.key_variable, "test-key")
    s = HTTPServer(("127.0.0.1", 0), Anthropic if name == "claude" else Responses)
    s.requests, s.answers, number = [], [], iter("abcdef")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{s.server_address[1]}"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", address)
    monkeypatch.setenv("OPENAI_BASE_URL", address + "/v1")
    monkeypatch.setattr(llm_providers.PROVIDERS["grok"], "address", address + "/v1")

    def step(script):
        if name != "claude":
            return response({**calls(script), "call_id": next(number)})
        return 200, ([{"type": "tool_use", "id": next(number), "name": "run_fly_script", "input": {"purpose": "", "script": script}}], "tool_use")

    def reply(text):
        return response(says(text)) if name != "claude" else (200, ([{"type": "text", "text": text}], "end_turn"))
    s.answers = [step('print(list_files("~/*clinic_visits*"))'), step(SEARCH), reply("No file was found. Which folder is it in?"),
                 step(FIND), reply("It is open."), step('clinic_visits.graph("Age")'), reply("Here it is.")]
    run.llm.set(provider=name)
    try:
        assert ask(run, "open the clinic_visits data file") == "No file was found. Which folder is it in?"
        assert "No clinic_visits file was found in the places searched." in json.dumps(s.requests[-1][1])
        assert ask(run, "it is in the Dropbox folders, under Research") == "It is open."
        assert ask(run, "make a graph of the data that is informative") == "Here it is."
    finally:
        s.shutdown()
        s.server_close()
    assert [e["state"] for e in steps(run)] == ["done", "failed", "done", "done"] and steps(run)[-1]["graph"]
    assert [t.name for t in run.workspace.tables] == ["penguins", "clinic_visits"]
    sent = json.dumps([body for _, body, *_ in s.requests])
    assert "files-to-open" not in sent and "00001" not in sent  # only names of tables and columns are shared
    for _, body, *_ in s.requests:  # a result comes straight after each call
        items = [x for m in body.get("messages", ()) for x in (m["content"] if isinstance(m["content"], list) else [])] or body.get("input", [])
        asked = [x.get("call_id") or x.get("id") for x in items if x.get("type") in ("tool_use", "function_call")]
        got = [x.get("call_id") or x.get("tool_use_id") for x in items if x.get("type") in ("tool_result", "function_call_output")]
        assert asked == got
