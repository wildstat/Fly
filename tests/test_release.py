import json
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

import fly

ROOT = Path(__file__).parent.parent
TAG = f"v{fly.__version__}"


@pytest.fixture
def tool():
    return runpy.run_path(str(ROOT / "tools/publish_release.py"))


def pretend_github(tool, monkeypatch, existing=(), error="gh: Not Found (HTTP 404)", publish_error=""):
    """Answer in place of GitHub, and collect what would have been published."""
    published = []

    def run(*command, text=None):
        if "POST" in command:
            if publish_error:
                return SimpleNamespace(returncode=1, stdout="", stderr=publish_error)
            published.append(json.loads(text))
            return SimpleNamespace(returncode=0, stdout='{"html_url": "the address"}', stderr="")
        found = any(command[-1].endswith(e) for e in existing)
        return SimpleNamespace(returncode=int(not found), stdout="{}", stderr="" if found else error)

    monkeypatch.setitem(tool["publish"].__globals__, "run", run)
    return published


def test_this_version_has_release_notes(tool):
    assert tool["current_version"]() == fly.__version__
    assert tool["release_notes"](fly.__version__)


def test_notes_hold_only_their_own_version(tool):
    notes = tool["release_notes"]("0.12.2")
    assert notes.startswith("**New in 0.12.2**") and "0.11.0**" in notes
    assert "**New in 0.11.0**" not in notes and "## " not in notes


@pytest.mark.parametrize("version", ["99.0.0", "0.12", "0x12.2"])
def test_missing_notes_stop_the_release(tool, version):
    with pytest.raises(SystemExit, match="needs a section"):
        tool["release"](version, "abc")


def test_new_version_is_published_from_the_tested_commit(tool, monkeypatch):
    published = pretend_github(tool, monkeypatch)
    assert tool["publish"](fly.__version__, "abc") == "Published the address"
    [release] = published
    assert (release["tag_name"], release["target_commitish"], release["name"]) == (TAG, "abc", f"Fly {fly.__version__}")
    assert "#readme" in release["body"] and tool["release_notes"](fly.__version__) in release["body"]


def test_released_version_is_not_published_again(tool, monkeypatch):
    published = pretend_github(tool, monkeypatch, existing=[f"releases/tags/{TAG}"])
    assert "Nothing to publish" in tool["publish"](fly.__version__, "abc")
    assert not published


def test_tag_without_a_release_stops_with_an_error(tool, monkeypatch):
    published = pretend_github(tool, monkeypatch, existing=[f"git/ref/tags/{TAG}"])
    with pytest.raises(SystemExit, match="exists without a release"):
        tool["publish"](fly.__version__, "abc")
    assert not published


def test_github_errors_are_not_taken_for_a_new_version(tool, monkeypatch):
    published = pretend_github(tool, monkeypatch, error="gh: Server Error (HTTP 502)")
    with pytest.raises(SystemExit, match="Could not ask GitHub"):
        tool["publish"](fly.__version__, "abc")
    assert not published


def test_failed_publishing_is_an_error(tool, monkeypatch):
    pretend_github(tool, monkeypatch, publish_error="gh: Forbidden (HTTP 403)")
    with pytest.raises(SystemExit, match="HTTP 403"):
        tool["publish"](fly.__version__, "abc")
