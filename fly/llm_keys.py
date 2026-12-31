"""The keys that LLM providers ask for.

A key is kept in the password store of the computer: Keychain on a Mac,
Credential Manager on Windows, Secret Service on Linux. It is never written to
a file, a script or a message.
"""

import os
import sys

from .errors import StatError

SERVICE = "Fly LLM key"
PLACE = {"darwin": "this Mac's Keychain", "win32": "Windows Credential Manager"}.get(sys.platform, "this computer's keyring")
_found = {}  # provider name: (key, where it is kept), so the password store is asked only once


def find_key(provider):
    """The key for a provider and where it is kept, or (None, None)."""
    if provider.name not in _found:
        try:
            import keyring
            _found[provider.name] = (keyring.get_password(SERVICE, provider.name), "password store")
        except Exception:  # each system's store has its own errors, and none of them should stop Fly
            _found[provider.name] = (None, None)
    key, where = _found[provider.name]
    if key:
        return key, where
    key = os.environ.get(provider.key_variable, "").strip()
    return (key, "environment") if key else (None, None)


def key_note(provider, where):
    """Where the key is, in words for the person. where is as find_key gives it."""
    if where == "password store":
        return f"Your API key is saved in {PLACE}. You don't need to enter it again."
    if where == "memory":
        return f"Fly can't use {PLACE}, so your API key is not saved. You will need to enter it again the next time you open Fly."
    if where == "environment":
        return f"Your API key comes from the environment variable {provider.key_variable}."
    return ""


def save_key(provider, key):
    """Keep a key. Without a password store it lasts only until Fly quits. Returns where it is kept."""
    key = key.strip() if isinstance(key, str) else ""
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise StatError("That is not a key. Copy the whole key and nothing else.")
    where = "password store"
    try:
        import keyring
        keyring.set_password(SERVICE, provider.name, key)
    except Exception:
        where = "memory"
    _found[provider.name] = (key, where)
    return where


def remove_key(provider):
    """Forget a key that was saved."""
    _found.pop(provider.name, None)
    kept = find_key(provider)[1] == "password store"
    if kept:
        try:
            import keyring
            keyring.delete_password(SERVICE, provider.name)
        except Exception:
            raise StatError(f"Fly was not allowed to remove the key from {PLACE}. Remove it there.") from None
    _found[provider.name] = (None, None)
