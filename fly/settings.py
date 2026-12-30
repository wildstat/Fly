"""What Fly remembers from one time it is used to the next."""

import json
import os
import sys
from pathlib import Path


def settings_file():
    """Where the settings are kept, in the usual place for each system."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "Fly" / "settings.json"


def read_settings():
    """The settings, or none if there are none yet or the file is damaged."""
    try:
        found = json.loads(settings_file().read_text(encoding="utf-8"))
    except (OSError, ValueError, RuntimeError):
        return {}
    return found if isinstance(found, dict) else {}


def write_setting(name, value):
    """Remember one setting. Forgetting is harmless, so a failure to write is ignored."""
    try:
        path = settings_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        waiting = path.with_name(f"{path.name}.{os.getpid()}.part")
        waiting.write_text(json.dumps({**read_settings(), name: value}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(waiting, path)
    except (OSError, RuntimeError):
        pass
