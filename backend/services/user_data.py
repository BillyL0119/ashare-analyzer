"""
Per-account documents: data/accounts/<id>.json holds what one signed-in person keeps on the server, namely their
watchlist (synced between devices), price alerts, notifications and browser push subscriptions.

<id> is services.auth.uid_hash (a salted hash of the Supabase user id), never an e-mail address. Every write goes
through update(), which holds one lock for the folder, so the two backend copies and the alert checker never
interleave a read and a write. Files are replaced atomically.
"""

import fcntl
import json
import os
import re
from contextlib import contextmanager

_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "accounts")
_ID = re.compile(r"^[0-9a-f]{16}$")


def set_dir(path: str) -> None:
    """Tests point the store at a temporary folder."""
    global _DIR
    _DIR = path


def _path(uid: str) -> str:
    if not _ID.match(uid or ""):
        raise ValueError("bad account id")
    return os.path.join(_DIR, f"{uid}.json")


def read(uid: str) -> dict:
    try:
        with open(_path(uid), encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@contextmanager
def _locked():
    os.makedirs(_DIR, exist_ok=True)
    with open(os.path.join(_DIR, ".lock"), "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def _write(uid: str, doc: dict) -> None:
    p = _path(uid)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, p)


def update(uid: str, fn):
    """Run fn(doc) on the account's document under the lock and save it if fn changed it. Returns fn's result."""
    with _locked():
        doc = read(uid)
        before = json.dumps(doc, sort_keys=True)
        out = fn(doc)
        if json.dumps(doc, sort_keys=True) != before:
            _write(uid, doc)
        return out


def all_ids() -> list:
    try:
        names = os.listdir(_DIR)
    except FileNotFoundError:
        return []
    return sorted(n[:-5] for n in names if n.endswith(".json") and _ID.match(n[:-5]))
