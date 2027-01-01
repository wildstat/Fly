"""Finding a data file by its name, for a person or an LLM that doesn't know which folder it is in."""

import os
import re
import time
from collections import deque
from pathlib import Path

from .errors import StatError

ENDINGS = (".flytable", ".xlsx", ".xlsm", ".csv", ".tsv", ".txt")  # what open can read
SAMPLE = Path(__file__).parent / "sample"
MOST_SECONDS = 20
MOST_FILES = 100


def find_files(name, folder=None, first=(), stopped=lambda: False):
    """The paths of the data files with this name, in a folder and the folders inside it.

    Without a folder, the usual places are looked in, one after the other, starting with those in first. The first place that
    has the file is enough. Files whose names only contain the name count if no place has one that fits. stopped() becomes true
    when the person no longer wants the answer: what was found so far is then given back.
    """
    wanted = _plain(name)
    if not wanted:
        raise StatError("Give the name of the file to look for.")
    whole = name.strip().lower().endswith(ENDINGS)
    if folder is not None:
        places = [Path(folder).expanduser()]
        if not places[0].is_dir():
            raise StatError(f'There is no folder "{folder}".')
    else:
        places = usual_places(first)
    end, seen, similar = time.monotonic() + MOST_SECONDS, set(), []
    for place in places:
        fits = []
        for path in _files(place, seen):
            if path is None or path.suffix.lower() not in ENDINGS:  # None is for a folder, so that time is looked at there too
                if stopped():
                    return []
                if time.monotonic() > end:
                    if fits or similar:
                        return [str(p) for p in (fits or similar)[:MOST_FILES]]
                    raise StatError(f'Looking for "{name}" took too long. Say which folder to look in.')
                continue
            has = _plain(path.name if whole else path.stem)
            if has == wanted:
                fits.append(path)
            elif wanted in has:
                similar.append(path)
        if fits:
            return [str(p) for p in fits[:MOST_FILES]]
    return [str(p) for p in similar[:MOST_FILES]]


def usual_places(first=()):
    """Where people keep files. The home folder comes last, as it holds most of the others and much besides."""
    places = [Path(p) for p in first if isinstance(p, str)]
    try:
        home = Path.home()
        here = Path.cwd()
    except (OSError, RuntimeError):
        return places
    if here != home and here not in home.parents:  # otherwise it is the whole home folder, or more
        places.append(here)
    return [p for p in (*places, home / "Desktop", home / "Documents", home / "Downloads",
                        home / "Library" / "CloudStorage",  # Dropbox, OneDrive and Google Drive on a Mac
                        home / "Library" / "Mobile Documents" / "com~apple~CloudDocs", home) if p.is_dir()]


def _plain(name):
    """A name without what people leave out or change when they say it: capitals, spaces, _ and -."""
    return re.sub(r"[\s_\-]+", "", name).casefold()


def _files(place, seen):
    """Every file in a folder and those inside it, nearest first, with None for each folder. Links are not followed."""
    waiting = deque([place.resolve()])
    home = Path.home().resolve()
    while waiting:
        here = waiting.popleft()
        if here in seen:
            continue
        seen.add(here)
        yield None
        try:
            entries = sorted(os.scandir(here), key=lambda e: e.name.lower())
        except OSError:  # it can't be looked in, or the person did not allow it
            continue
        for e in entries:
            if e.name.startswith((".", "$", "~$")):  # Excel makes a small ~$ file beside one that it has open
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    # These hold the insides of programs, not the person's files
                    if e.name not in ("node_modules", "__pycache__", "site-packages") and not e.name.endswith((".app", ".photoslibrary")) \
                            and not (here == home and e.name in ("Library", "AppData")):
                        waiting.append(here / e.name)
                elif e.is_file():
                    yield here / e.name
            except OSError:
                continue
