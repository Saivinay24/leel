"""Desk: an optional board of what is due, shown in the phone app.

Leel does not own the ledger. A Desk is a folder you point Leel at (`LEEL_DESK`,
or "desk" in the dashboard config) that holds a `desk.py` exposing four calls:

    sync() -> dict                      the ledger, {"items": [{"status": ...}, ...]}
    board(ledger, live=True) -> str     a full HTML page
    resolve(key) -> str                 an item id, or SystemExit on no single match
    append_event(id, op, by=..., **f)   record a correction

Nothing set means no Desk: the phone shows no button and the routes answer 404.
The folder is your own code run as you, the same trust as the config naming it.
A path that is not absolute is taken from your home folder.

A desk.py is somebody's script, so nothing it does may take the phone app down:
it runs on its own two threads with a time limit (`LEEL_DESK_TIMEOUT`, seconds,
default 8), and `sys.exit()` inside it is an error here, not an exit.
"""
from __future__ import annotations

import importlib.util
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..config import env as config_env
from .paths import CONFIG

OPS = ("done", "drop", "checked", "note", "reopen")
_cache: tuple[str, tuple, object] | None = None
# Its own small pool: a desk that hangs fills these two threads and nothing else.
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="leel-desk")


class DeskError(RuntimeError):
    """The user's desk.py failed. Carries a short message that is safe to show."""


def timeout() -> float:
    try:
        return max(0.1, float(config_env("DESK_TIMEOUT") or 8))
    except ValueError:
        return 8.0


def _guard(fn, *a, **kw):
    """Call into desk.py. `sys.exit()` there must never reach the server: on the
    event loop a SystemExit stops the whole app."""
    try:
        return fn(*a, **kw)
    except SystemExit as e:
        raise DeskError(f"desk.py exited: {e}") from None


def folder() -> Path | None:
    raw = config_env("DESK")
    if raw is None:
        try:
            raw = json.loads(CONFIG.read_text()).get("desk")
        except (OSError, ValueError, AttributeError):
            raw = None
    if not raw or not isinstance(raw, str):
        return None
    p = Path(raw).expanduser()
    if not p.is_absolute():            # the app's working directory is not something a user chooses
        p = Path.home() / p
    return p if (p / "desk.py").is_file() else None


def module():
    """The user's desk.py, reloaded when the file changes. None when no Desk is set."""
    global _cache
    p = folder()
    if p is None:
        return None
    src = p / "desk.py"
    st = src.stat()
    stamp = (st.st_mtime_ns, st.st_size)
    if _cache and _cache[0] == str(src) and _cache[1] == stamp:
        return _cache[2]
    spec = importlib.util.spec_from_file_location("leel_user_desk", src)
    mod = importlib.util.module_from_spec(spec)
    _guard(spec.loader.exec_module, mod)
    _cache = (str(src), stamp, mod)
    return mod


def _ledger(mod) -> dict:
    led = _guard(mod.sync)
    if not isinstance(led, dict):
        raise DeskError("desk.py sync() did not return a ledger")
    return led


def _items(led: dict) -> list[dict]:
    items = led.get("items")
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def state() -> dict:
    """What the phone's button needs: is there a Desk, and how much is pressing."""
    mod = module()
    if mod is None:
        return {"on": False}
    items = _items(_ledger(mod))
    count = lambda s: sum(1 for i in items if i.get("status") == s)      # noqa: E731
    return {"on": True, "soon": count("soon"), "unknown": count("unknown")}


def rev() -> str | None:
    """A short string that changes when the ledger does. The open board polls it."""
    mod = module()
    return None if mod is None else str(_ledger(mod).get("rev", ""))


def page() -> str | None:
    mod = module()
    if mod is None:
        return None
    html = _guard(mod.board, _ledger(mod), live=True)
    if not isinstance(html, str):
        raise DeskError("desk.py board() did not return a page")
    return html


def event(item: str, op: str, note: str = "", by: str = "phone") -> str:
    """Record one tap. Returns the item id it landed on. ValueError on anything off."""
    mod = module()
    if mod is None:
        raise LookupError("no desk")
    if op not in OPS:
        raise ValueError(f"unknown op {op!r}")
    try:
        item_id = mod.resolve(str(item))
    except SystemExit as e:                     # the desk's own "no single match"
        raise ValueError(str(e)) from None
    if not isinstance(item_id, str):
        raise ValueError("no single match")
    note = str(note or "")[:500]
    extra: dict = {}
    if op == "done" and note:
        extra["proof"] = note
    if op in ("done", "drop"):
        extra["due"] = next((i.get("due") for i in _items(_ledger(mod)) if i.get("id") == item_id), None)
    _guard(mod.append_event, item_id, op, by=by, note=note, **extra)
    _guard(mod.sync)
    return item_id
