import re
import subprocess
import sys
import urllib.request

import fly
from fly.cli import completions
from fly.language import Interpreter

FLY = [sys.executable, "-m", "fly"]


def call(*args, text=""):
    p = subprocess.run([*FLY, *map(str, args)], input=text, capture_output=True, text=True, timeout=60, encoding="utf-8")
    return p.returncode, p.stdout, p.stderr


def test_batch(tmp_path):
    script = tmp_path / "s.fly"
    script.write_text('print("got", arguments)\nt = open(arguments[1])\nprint(t.row_count)\n')
    assert call("run", script, fly.sample(), "-x") == (0, f'got {{"{fly.sample()}", "-x"}}\n344\n', "")
    assert call("run", "-c", "print(1 + 1)")[1] == "2\n"
    assert call("run", "-", text="print(3)")[1] == "3\n"


def test_batch_errors_have_a_status_and_a_line(tmp_path):
    script = tmp_path / "s.fly"
    script.write_text("x = 1\nprint(nope)\n")
    code, out, err = call("run", script)
    assert code == 1 and out == "" and err.startswith("Error: s.fly, line 2: Nothing is called")
    assert call("run", tmp_path / "none.fly")[0] == 1
    assert call("run")[0] == 1


def test_terminal():
    code, out, _ = call("terminal", fly.sample(), text='penguins.row_count\nx = {1,\n2}\nx\nif 1 = 1\nprint("yes")\nend\nnope\n"abc\n\nquit\n')
    assert code == 0 and "344" in out and "{1, 2}" in out and "yes" in out and 'Nothing is called "nope"' in out and "not closed" in out


def test_terminal_shows_notes_about_cells_once():
    script = 't = table("t", {"a": {missing, missing}})\nt.set_cells(1, "a", "1,234")\nprint(5)\nt.set_cells(1, "a", "1,5")\n'
    out = call("terminal", text=script)[1]
    assert out.count("Note:") == 1 and "could be 1234 or 1.234" in out


def test_terminal_shows_notes_about_a_file(tmp_path):
    (tmp_path / "x.csv").write_text("a;b\n1,5;2\n")
    out = call("terminal", tmp_path / "x.csv", text="1\n")[1]
    assert out.count('Note: "a" was read with a decimal comma') == 1


def test_unclear_numbers_in_a_script_have_one_note_for_each_line(tmp_path):
    script = tmp_path / "s.fly"
    script.write_text('for x in {"1,234", "5,678", "1,5"}\nprint(number(x))\nend\nprint(number({"1,234", "2"}, ","))\n'
                      't = table("t", {"c": {"1,234"}})\nt.add_column("n", formula: number(c))\n')
    code, out, err = call("run", script)
    assert code == 0 and out.split("\n")[:4] == ["missing", "missing", "1.5", "{1.234, 2}"] and "Note" not in out
    assert err.count("Note: ") == 2 and err.startswith("Note: 1 value could be read two ways") and 'In the formula for "n"' in err
    out = call("terminal", text='number("1,234")\nnumber("1,234")\n')[1]
    assert out.count("Note: ") == 2


def test_completions():
    i = Interpreter()
    i.run(f'p = open("{fly.sample().replace(chr(92), "/")}")')
    assert completions(i, "p.sort", "sort") == ["sort_rows("]
    assert completions(i, 'p.sort_rows("body', "body") == ["body_mass_g"]
    assert "median(" in completions(i, "p.select_rows(me", "me")
    assert completions(i, 'p.add_column("x", formula: log(body', "body") == ["body_mass_g"]
    assert completions(i, "p.select_rows(year > $argu", "argu") == ["arguments"]
    assert completions(i, "wh", "wh") == ["while"]


def test_window_and_api_start():
    for args in (["gui", "--no-browser", fly.sample()], ["api", "--port", "0"]):
        p = subprocess.Popen([*FLY, *args], stdout=subprocess.PIPE, text=True)
        try:
            port = re.search(r"127.0.0.1:(\d+)", p.stdout.readline()).group(1)
            assert b"<title>Fly</title>" in urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10).read()
        finally:
            p.terminate()
            p.wait(10)
            p.stdout.close()


def test_version_and_help():
    assert fly.__version__ in call("--version")[1]
    assert "fly run" in call("--help")[1]
