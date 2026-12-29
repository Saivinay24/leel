"""
projects — everywhere you have worked, and what you were doing there.

Claude Code keeps one directory per project under ~/.claude/projects, named by
replacing every "/" in the path with "-". That name is **lossy and cannot be
reversed**: `-Users-you-Desktop-my-project` is as consistent with
`.../my/project` as with `.../my-project`, and guessing wrong means opening a
terminal in a directory that does not exist. The real path is read from the
`cwd` field inside a transcript instead, which is present on every record.

Sized against a real machine rather than a hypothetical one. On the laptop this
was written on there were ~2,700 transcripts and ~96% of them belonged to a
single project. Reading every file to build a menu takes about three seconds,
which is not a menu; reading the most recent handful per project takes about
twenty milliseconds, and beyond that nobody is scrolling. So the project list
reads one file per directory, and session lists are capped and sorted by
modification time.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .paths import PROJECTS

RECENT_SESSIONS = 40          # per project, newest first
HEAD_LINES = 400              # enough to reach a title; a transcript can be huge


def _head(path: Path, limit: int = HEAD_LINES):
    """Yield parsed records from the start of a transcript, bounded."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i >= limit:
                    return
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


def _digest(path: Path) -> dict:
    """cwd, branch and a human label for one session, from its opening records."""
    cwd = branch = title = prompt = None
    for obj in _head(path):
        if cwd is None and obj.get("cwd"):
            cwd, branch = obj["cwd"], obj.get("gitBranch")
        if title is None and obj.get("type") in ("ai-title", "custom-title"):
            title = obj.get("aiTitle") or obj.get("customTitle")
        if prompt is None and obj.get("type") == "user":
            c = (obj.get("message") or {}).get("content")
            if isinstance(c, str) and c.strip() and not obj.get("isMeta"):
                prompt = " ".join(c.split())[:80]
        if cwd and title and prompt:
            break
    # Claude Code only names substantial sessions — about 3% of the whole
    # archive here, though most *recent* ones do have one. The first thing you
    # asked is a good label for the rest, and better than a UUID.
    return {"cwd": cwd, "branch": branch, "title": title or prompt or ""}


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else ""


def list_projects(live_cwds: set[str] | None = None) -> list[dict]:
    """Every project with at least one transcript, most recently used first."""
    live = live_cwds or set()
    out = []
    try:
        dirs = [d for d in PROJECTS.iterdir() if d.is_dir()]
    except OSError:
        return []

    for d in dirs:
        files = list(d.glob("*.jsonl"))
        if not files:
            continue                      # a directory with no history is not a project
        newest = max(files, key=_mtime)
        info = _digest(newest)
        cwd = info["cwd"]
        if not cwd:
            continue
        exists = Path(cwd).is_dir()
        out.append({
            "slug": d.name,
            "cwd": cwd,
            "name": Path(cwd).name or cwd,
            "parent": str(Path(cwd).parent),
            # Conversations, not files: in a repo with a capture hook the
            # `claude -p` runs outnumber them ten to one, and a count that
            # says 38 over a list that shows 1 reads as broken.
            "sessions": sum(1 for f in files if not _scripted(f)),
            "lastActive": _iso(_mtime(newest)),
            "lastActiveTs": _mtime(newest),
            "branch": info["branch"] or "",
            "live": cwd in live,
            # A project can outlive its directory — moved, renamed, deleted.
            # Listing it and letting you click it would open a terminal that
            # immediately fails, so say so instead.
            "missing": not exists,
        })
    out.sort(key=lambda p: p["lastActiveTs"], reverse=True)
    return out


def list_sessions(cwd: str, limit: int = RECENT_SESSIONS,
                  live_ids: set[str] | None = None) -> list[dict]:
    """Recent sessions for one project, newest first, ready to resume."""
    from .paths import project_slug
    live = live_ids or set()
    d = PROJECTS / project_slug(cwd)
    try:
        files = sorted(d.glob("*.jsonl"), key=_mtime, reverse=True)
    except OSError:                 # no Claude Code here: other agents still count
        files = []

    now = time.time()
    out = []
    titles = _app_titles()
    for f in files:
        if len(out) >= limit:
            break
        # A `claude -p` call is a program using the model, not a conversation
        # anyone would reopen. In a repo with a capture hook they outnumber
        # real sessions ten to one and pushed every one of them off the list.
        if _scripted(f):
            continue
        info = _digest(f)
        info["title"] = titles.get(f.stem) or info["title"]
        ts = _mtime(f)
        out.append({
            "id": f.stem,
            "title": info["title"] or "(no messages)",
            "branch": info["branch"] or "",
            "lastActive": _iso(ts),
            "ago": _ago(now - ts),
            "live": f.stem in live,
            "empty": not info["title"],
            "agent": "claude",
        })
    return _merge(out, _other_agents(cwd, live), limit)


_OTHER: dict = {}
_OTHER_TTL = 20.0


def _other_agents(cwd: str | None, live: set[str]) -> list[dict]:
    """Past sessions from every installed agent that is not Claude Code.

    Each adapter reads its own store (OpenCode's session list, Codex's
    rollouts, ...). Cached for a few seconds per folder: OpenCode answers
    through a subprocess, and the chooser and the rail both ask on open.
    """
    key = cwd or ""
    hit = _OTHER.get(key)
    now = time.time()
    if hit and now - hit[0] < _OTHER_TTL:
        rows = hit[1]
    else:
        from .. import adapters
        rows = []
        for a in adapters.installed():
            if a.name == "claude":
                continue
            try:
                for r in a.sessions(cwd, limit=RECENT_SESSIONS):
                    rows.append({**r, "agent": a.name, "agentLabel": a.label})
            except Exception:       # one broken CLI must not empty the list
                continue
        _OTHER[key] = (now, rows)
    out = []
    for r in rows:
        if not r.get("id"):
            continue
        ts = float(r.get("updated") or 0)
        c = r.get("cwd") or cwd or ""
        out.append({
            "id": r["id"],
            "title": r.get("title") or "(no title)",
            "cwd": c,
            "project": Path(c).name if c else "",
            "branch": "",
            "lastActive": _iso(ts),
            "ago": _ago(now - ts),
            "live": r["id"] in live,
            "empty": not r.get("title"),
            "agent": r["agent"],
            "agentLabel": r.get("agentLabel") or r["agent"],
            "_ts": ts,
        })
    return out


def _merge(claude_rows: list[dict], other: list[dict], limit: int) -> list[dict]:
    """Newest first across agents. lastActive is ISO UTC, so it sorts as text."""
    rows = claude_rows + other
    rows.sort(key=lambda r: r.get("lastActive") or "", reverse=True)
    for r in rows:
        r.pop("_ts", None)
    return rows[:limit]


def recent_sessions(limit: int = 14, live_ids: set[str] | None = None) -> list[dict]:
    """The last sessions you had ANYWHERE, newest first.

    The per-project list answers "what was I doing here"; this one answers
    "what was I doing", which is the question you ask when the thing you want
    to reopen is in a repo you have not thought about since Tuesday.

    Only the newest `limit` transcripts are opened. Listing every directory and
    stat-ing its files is a few hundred syscalls even on a large archive;
    reading them is seconds, and this runs behind a click.
    """
    live = live_ids or set()
    files: list[Path] = []
    try:
        for d in PROJECTS.iterdir():
            if d.is_dir():
                files.extend(d.glob("*.jsonl"))
    except OSError:
        files = []

    files.sort(key=_mtime, reverse=True)
    now = time.time()
    out = []
    titles = _app_titles()
    for f in files:
        if len(out) >= limit:
            break
        if _scripted(f):
            continue
        info = _digest(f)
        info["title"] = titles.get(f.stem) or info["title"]
        cwd = info["cwd"]
        if not cwd:
            continue
        ts = _mtime(f)
        out.append({
            "id": f.stem,
            "title": info["title"] or "(no messages)",
            "cwd": cwd,
            "project": Path(cwd).name or cwd,
            "branch": info["branch"] or "",
            "lastActive": _iso(ts),
            "ago": _ago(now - ts),
            "live": f.stem in live,
            "empty": not info["title"],
            "agent": "claude",
        })
    return _merge(out, _other_agents(None, live), limit)


_SCRIPTED: dict = {}


def _scripted(path: Path) -> bool:
    """One-prompt `claude -p` / Agent SDK runs: see leel.backfill._digest.

    Remembered per (file, size, mtime): reading every transcript costs over a
    second on a few hundred, and the project list asks on every open.
    """
    try:
        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime)
    except OSError:
        return False
    if key in _SCRIPTED:
        return _SCRIPTED[key]
    try:
        from leel.backfill import _digest as full
        val = bool(full(path)["scripted"])
    except Exception:                                   # noqa: BLE001
        val = False
    _SCRIPTED[key] = val
    return val


def _app_titles() -> dict:
    """The titles the Claude desktop app shows in its sidebar, by session id."""
    try:
        from leel.backfill import desktop_titles
        return desktop_titles()
    except Exception:                                   # noqa: BLE001
        return {}


def _ago(seconds: float) -> str:
    """Short relative time. Menus are scanned, not read."""
    s = int(max(0, seconds))
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h ago"
    if s < 86400 * 7:
        return f"{s // 86400}d ago"
    return f"{s // (86400 * 7)}w ago"
