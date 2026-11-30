"""
localauth: the per-launch secret that keeps other local programs out of the window.

The window listens on 127.0.0.1. Loopback is not a wall: every process on the
Mac can connect to it, including ones run by OTHER user accounts, and the
Origin check in server.py only stops web pages (a local program sends no
Origin, or any Origin it likes). Without a secret, anything on the machine
could open /ws or /pty and type into a session that may be running with
bypassPermissions.

So each `leel voice` makes a fresh random token, keeps it in memory, and hands
it out on exactly two paths:

  the window   its first URL carries `?t=<token>`; the server swaps that for
               an HttpOnly, SameSite=Strict cookie and sends the page on to a
               URL without it (server.py, Dashboard._local_auth).
  this Mac's   ~/.leel-voice/local-token, mode 0600, written at launch and
  own tools    removed at exit. The hands gate reads it and sends the token in
               the X-Leel-Token header.

Kept stdlib-only and import-light on purpose: the hands gate runs it inside a
Claude Code hook on every tool call.
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import tempfile
from pathlib import Path
from ..config import voice_home

COOKIE_PREFIX = "mem_local_"
HEADER = "X-Leel-Token"
LEGACY_HEADER = "X-Mem-Token"            # pre-rename name, still accepted
QUERY = "t"
FILE_NAME = "local-token"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _home() -> Path:
    # Resolved per call, not at import: tests (and release_check) point
    # LEEL_VOICE_HOME somewhere else after this module may already be loaded.
    return voice_home()


def token_path() -> Path:
    return _home() / FILE_NAME


def cookie_name(port: int | str | None) -> str:
    """One cookie per port. Browsers scope cookies by host, not port, so two
    windows on 127.0.0.1 would otherwise overwrite each other's cookie and the
    first one would lock itself out on its next reload."""
    return f"{COOKIE_PREFIX}{port or ''}"


def same(given: str | None, expected: str | None) -> bool:
    """Constant-time compare. Empty never matches."""
    if not given or not expected:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def write(port: int, token: str) -> Path:
    """Write {port, token} with mode 0600, atomically.

    mkstemp creates the file 0600 from the first byte, so there is no window
    where it exists with looser permissions; os.replace then swaps it in, so a
    reader never sees half a file. The chmod is belt and braces for odd umasks
    and filesystems.
    """
    home = _home()
    home.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".local-token.", dir=str(home))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump({"port": int(port), "token": token}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, token_path())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return token_path()


def read() -> dict:
    try:
        data = json.loads(token_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def token_for(port: int | str | None = None) -> str:
    """The token a local tool should send. "" when there is none.

    If a port is given and the file was written by a window on a different
    port, the file belongs to another window: returns "" and the caller is
    refused (fails closed) rather than sending a secret meant for elsewhere.
    """
    data = read()
    tok = str(data.get("token") or "")
    if port not in (None, "") and str(data.get("port")) != str(port).strip():
        return ""
    return tok


def remove(token: str) -> None:
    """Delete the file at exit, but only if it is still OURS. A second window
    started later has overwritten it with its own token, and the first one
    exiting must not take that away."""
    if same(str(read().get("token") or ""), token):
        try:
            token_path().unlink()
        except OSError:
            pass
