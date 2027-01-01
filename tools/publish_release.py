"""Publishes the release for Fly's version on GitHub, unless that version already has one.

    python tools/publish_release.py          show the release, and publish nothing
    python tools/publish_release.py publish  publish it from the commit that is checked out

GitHub runs the second one after the tests pass on main. It uses GitHub's own command, gh, and needs nothing installed.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
REPOSITORY = "wildstat/Fly"
INTRODUCTION = """\
Fly is a statistical analysis program with a window, a terminal, batch mode, its own language and an API.

**To install:** follow the steps for Mac, Windows or Linux in the [README](https://github.com/wildstat/Fly#readme). \
Under **Assets** below, download **Source code (zip)**.
"""


def current_version():
    """Read the version without importing Fly, which would need its packages installed."""
    return re.search(r'^__version__ = "(.+)"$', (ROOT / "fly/__init__.py").read_text(encoding="utf-8"), re.MULTILINE).group(1)


def release_notes(version):
    page = (ROOT / "docs/release-notes.md").read_text(encoding="utf-8")
    found = re.search(rf"^## {re.escape(version)}\n(.*?)(?=^## |\Z)", page, re.MULTILINE | re.DOTALL)
    if not found or not found.group(1).strip():
        raise SystemExit(f"docs/release-notes.md needs a section named: ## {version}")
    return found.group(1).strip()


def release(version, commit):
    """The release as GitHub's API takes it."""
    return {
        "tag_name": f"v{version}",
        "target_commitish": commit,
        "name": f"Fly {version}",
        "body": f"{INTRODUCTION}\n{release_notes(version)}\n",
        # "legacy" lets GitHub choose the latest by date and version number, so that a slow run of an older version can't take over.
        "make_latest": "legacy",
    }


def run(*command, text=None):
    return subprocess.run(command, input=text, capture_output=True, encoding="utf-8", cwd=ROOT)


def exists(address):
    """Ask GitHub whether something exists. Any answer but yes or "not found" stops the program."""
    answer = run("gh", "api", address)
    if answer.returncode and "HTTP 404" not in answer.stderr:
        raise SystemExit(f"Could not ask GitHub about {address}: {answer.stderr.strip()}")
    return not answer.returncode


def publish(version, commit):
    tag = f"v{version}"
    if exists(f"repos/{REPOSITORY}/releases/tags/{tag}"):
        return f"{tag} already has a release. Nothing to publish."
    if exists(f"repos/{REPOSITORY}/git/ref/tags/{tag}"):
        raise SystemExit(f"The tag {tag} exists without a release, and may hold other code. Publish it by hand, or delete the tag.")
    answer = run("gh", "api", "-X", "POST", f"repos/{REPOSITORY}/releases", "--input", "-", text=json.dumps(release(version, commit)))
    if answer.returncode:
        raise SystemExit(f'Could not publish {tag}: {answer.stderr.strip()}\nSee "Releasing a version" in docs/development.md.')
    return f"Published {json.loads(answer.stdout)['html_url']}"


if __name__ == "__main__":
    version, commit = current_version(), run("git", "rev-parse", "HEAD").stdout.strip()
    if sys.argv[1:] == ["publish"]:
        print(publish(version, commit))
    elif not sys.argv[1:]:
        planned = release(version, commit)
        print(f"{planned['name']}, tag {planned['tag_name']}, from commit {commit}\n\n{planned['body']}")
    else:
        raise SystemExit(__doc__)
