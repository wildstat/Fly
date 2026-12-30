"""The keys that LLM providers ask for.

A key is kept in the password store of the computer: Keychain on a Mac,
Credential Manager on Windows, Secret Service on Linux. It is never written to
a file, a script or a message.
"""

import os

from .errors import StatError

SERVICE = "Fly LLM key"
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
            raise StatError("The computer's password store did not let Fly remove the key. Remove it there.") from None
    _found[provider.name] = (None, None)
