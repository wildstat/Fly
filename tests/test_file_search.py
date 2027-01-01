"""Finding data files by name."""

import os

import pytest

from fly import StatError, file_search, language, settings


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for path in ("Documents/Study One/clinic visits.csv", "Library/CloudStorage/Dropbox/Research/clinic_visits.csv", "Library/Secret/hidden.csv",
                 ".private/hidden.csv", "Work/node_modules/hidden.csv", "Work/Clinic-Visits-old.tsv", "Work/weather.csv", "Work/weather.pdf"):
        (home / path).parent.mkdir(parents=True, exist_ok=True)
        (home / path).write_text("a\n1\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(home)
    return home.resolve()


def found(home, *args, **settings):
    return [os.path.relpath(p, home).replace(os.sep, "/") for p in file_search.find_files(*args, **settings)]


def test_find_files(home):
    assert found(home, "clinic_visits") == ["Documents/Study One/clinic visits.csv"]  # the first place that has it
    assert found(home, "Clinic Visits.CSV") == ["Documents/Study One/clinic visits.csv"]
    assert found(home, "clinic_visits", folder="~/Library/CloudStorage") == ["Library/CloudStorage/Dropbox/Research/clinic_visits.csv"]
    assert found(home, "clinic_visits", first=[str(home / "Library/CloudStorage/Dropbox/Research"), None]) == ["Library/CloudStorage/Dropbox/Research/clinic_visits.csv"]
    assert found(home, "visits old") == found(home, "old") == ["Work/Clinic-Visits-old.tsv"]
    assert found(home, "weather") == ["Work/weather.csv"]
    assert found(home, "hidden") == found(home, "nothing") == []


def test_places_that_cannot_be_used(home, monkeypatch):
    with pytest.raises(StatError, match='no folder "~/Nowhere"'):
        file_search.find_files("x", folder="~/Nowhere")
    with pytest.raises(StatError, match="Give the name"):
        file_search.find_files(" _")
    monkeypatch.setattr(file_search, "MOST_SECONDS", -1)
    with pytest.raises(StatError, match="took too long"):
        file_search.find_files("weather")
    assert file_search.find_files("weather", stopped=lambda: True) == []


def test_in_a_script(home):
    shown = []
    run = language.Interpreter(write=shown.append)
    run.run('open("~/Library/CloudStorage/Dropbox/Research/clinic_visits.csv")\nprint(find_files("clinic visits"))')
    assert "Dropbox" in shown[0]  # where a file was last opened comes first
    settings.write_setting("open_folder", str(home / "Library/CloudStorage"))
    assert "Dropbox" in language.show(language.Interpreter().value(language.parse('find_files("clinic visits")')[0][2]))
