import importlib.metadata
import re
import runpy
import shutil
from pathlib import Path

import pytest

import fly
from fly import language
from fly.commands import COMMANDS
from fly.report import REPORT_COMMANDS

ROOT = Path(__file__).parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
EXAMPLES = [(p.name, code, output) for p in PAGES for code, output in
            re.findall(r"```fly\n(.*?)```(?:\n\n```output\n(.*?)```)?", p.read_text(encoding="utf-8"), re.DOTALL)]


@pytest.mark.parametrize("page, code, output", EXAMPLES)
def test_examples_work(page, code, output, tmp_path, monkeypatch):
    shutil.copy(fly.sample(), tmp_path / "penguins.csv")
    monkeypatch.chdir(tmp_path)
    shown = []
    language.Interpreter(write=shown.append, arguments=["penguins.csv"]).run(code)
    if output:
        assert "\n".join(shown) == output.strip()


def test_python_example_works():
    code = re.search(r"```python\n(.*?)```", (ROOT / "docs/api.md").read_text(encoding="utf-8"), re.DOTALL).group(1)
    exec(code, {})


def test_reference_is_up_to_date():
    fresh = runpy.run_path(str(ROOT / "tools/write_reference.py"))["reference"]()
    assert (ROOT / "docs/reference.md").read_text(encoding="utf-8") == fresh, "Run: python tools/write_reference.py"


def test_everything_has_a_description():
    for c in [*COMMANDS.values(), *(c for _, c in language.BUILTINS.values()), *REPORT_COMMANDS.values()]:
        assert c.summary, c.name
        for p in c.parameters:
            assert p["description"], f"{c.name}: {p['name']}"


def test_links_work():
    for page in PAGES:
        for link in re.findall(r"\]\((?!http)([^)#]+)", page.read_text(encoding="utf-8")):
            assert (page.parent / link).exists(), f"{page.name}: {link}"


def test_license_goes_with_the_install():
    # Run from the repository, Python also finds the build's leftover .egg-info, which holds no license files.
    found = importlib.metadata.distributions(name="fly-stats")
    installed = next(d for d in found if d.read_text("METADATA"))
    assert installed.metadata["License-Expression"] == "Apache-2.0"
    for name in ["LICENSE", "NOTICE"]:
        assert installed.read_text(f"licenses/{name}") == (ROOT / name).read_text(encoding="utf-8")


def test_install_steps_name_this_version():
    page = (ROOT / "README.md").read_text(encoding="utf-8")
    assert set(re.findall(r"fly_stats-(.+?)-py3-none-any\.whl", page)) == {fly.__version__}
