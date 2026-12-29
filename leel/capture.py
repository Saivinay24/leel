"""Session capture: the only thing that runs on the live path.

This is a stop-hook for an agent harness. It reads the harness's JSON on stdin,
pulls the conversation transcript, strips tool noise, and writes a cleaned
markdown record into ``episodic/sessions/``. No model call, no extraction, no
judgement, so it costs the user nothing in latency and cannot fail in a way that
loses the conversation.

Everything expensive happens later, off the live path, in ``consolidate``.

Contract, in order of preference:
  1. stdin JSON with ``transcript_path`` (and optionally ``cwd``, ``session_id``)
  2. stdin JSON with ``summary``
  3. plain text on stdin or argv, stored as a manual inbox note

See ``docs/HOOKS.md`` for wiring instructions.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

from .config import vault_path

MAX_TURN_CHARS = 4000


def extract_turns(transcript_path: str) -> list[tuple[str, str]]:
    """Read a JSONL transcript into ``(role, text)`` pairs, tool calls dropped.

    Malformed lines are skipped rather than fatal. A capture hook that crashes on
    one bad line loses the entire session, which is the worst possible trade.
    """
    turns: list[tuple[str, str]] = []
    try:
        lines = Path(transcript_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return turns

    for line in lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("type") not in ("user", "assistant"):
            continue
        content = obj.get("message", {}).get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = "\n".join(
                block.get("text", "") for block in content
                if isinstance(block, dict) and block.get("type") == "text"
            )
        else:
            text = ""
        text = text.strip()
        if not text or text.startswith("<"):
            continue      # system reminders and meta blocks are not conversation
        turns.append((obj["type"], text[:MAX_TURN_CHARS]))
    return turns


def session_date(transcript_path: str) -> str:
    """The local date the session STARTED, read from the transcript itself.

    Not today's date. `leel backfill` captures months of history in one go, and
    stamping every one of those sessions with the day of the backfill made
    them all look simultaneous: the filename (which is also the source id the
    extractor sees and dates facts from) said today, and the only ordering
    left between "launch is March 14" and the later "launch moved to April 2"
    was the alphabetical order of two random session ids. Reading the first
    record's timestamp keeps history in the order it happened, and keeps a
    session that runs past midnight in one file instead of two.

    Falls back to the file's mtime, then today, so a transcript without
    timestamps is still captured.
    """
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(50), f):
                try:
                    stamp = json.loads(line).get("timestamp")
                except (ValueError, AttributeError):
                    continue
                if isinstance(stamp, str) and len(stamp) >= 10:
                    try:
                        moment = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    if moment.tzinfo is not None:
                        moment = moment.astimezone()       # the user's own calendar day
                    return moment.date().isoformat()
    except OSError:
        return datetime.date.today().isoformat()
    try:
        return datetime.date.fromtimestamp(Path(transcript_path).stat().st_mtime).isoformat()
    except OSError:
        return datetime.date.today().isoformat()


def write_session(vault: Path, transcript_path: str, project: str = "", session_id: str = "") -> Path | None:
    turns = extract_turns(transcript_path)
    if not turns:
        return None
    sid = (session_id or Path(transcript_path).stem)[:8]
    date = session_date(transcript_path)
    return write_turns(vault, turns, sid, date, project, transcript_path)


def write_turns(vault: Path, turns: list[tuple[str, str]], sid: str, date: str,
                project: str = "", source: str = "") -> Path | None:
    """One session as a capture, whatever agent it came from.

    Claude Code sessions arrive through write_session (its JSONL); OpenCode,
    Codex and the rest through their adapter's read(), already as turns.
    """
    if not turns:
        return None
    transcript_path = source
    out = Path(vault) / "episodic" / "sessions" / f"{date}-{sid}.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    frontmatter = [
        "---",
        "type: session",
        f"date: {date}",
        f"session_id: {sid}",
        f"source: {transcript_path}",
        f"project: {project or 'unknown'}",
        f"turns: {len(turns)}",
        "consolidated: false",
        "---",
        "",
    ]
    body = [f"\n### {role}\n\n{text}" for role, text in turns]
    out.write_text("\n".join(frontmatter) + "\n".join(body) + "\n", encoding="utf-8")
    return out


def _open_inbox_file(vault: Path, date: str) -> Path:
    """Today's inbox file that is still open for appending.

    Once a pass has consolidated ``<date>.md`` it is closed: anything appended
    to it afterwards would sit under ``consolidated: true`` and never be read
    by consolidation again (nor shown as provisional), so a second remember on
    the same day used to vanish. Later notes go to ``<date>-2.md``, ``-3``...
    """
    folder = Path(vault) / "episodic" / "inbox"
    for n in range(1, 1000):
        path = folder / (f"{date}.md" if n == 1 else f"{date}-{n}.md")
        if not path.exists():
            return path
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:600]
        except OSError:
            continue
        if not re.search(r"^consolidated:\s*true\s*$", head, re.M | re.I):
            return path
    return folder / f"{date}-{datetime.datetime.now():%H%M%S}.md"


def write_manual_summary(vault: Path, summary: str) -> Path:
    """Append a free-text note to today's open inbox file, creating it if needed."""
    date = datetime.date.today().isoformat()
    inbox = _open_inbox_file(vault, date)
    inbox.parent.mkdir(parents=True, exist_ok=True)
    if not inbox.exists():
        inbox.write_text(
            f"---\ntype: session\ndate: {date}\nconsolidated: false\n---\n\n", encoding="utf-8"
        )
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with inbox.open("a", encoding="utf-8") as f:
        f.write(f"\n## capture {stamp}\n- summary:: {summary}\n")
    return inbox


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    raw = ""
    if not sys.stdin.isatty():
        raw = sys.stdin.read()
    if argv:
        raw = " ".join(argv)

    transcript = summary = None
    project = session_id = ""
    try:
        data = json.loads(raw)
        transcript = data.get("transcript_path")
        summary = data.get("summary")
        session_id = str(data.get("session_id") or "")
        cwd = data.get("cwd") or ""
        if cwd:
            project = Path(cwd).name
    except (json.JSONDecodeError, TypeError):
        summary = raw.strip() or None

    vault = vault_path()
    if transcript and Path(transcript).exists():
        write_session(vault, transcript, project, session_id)
    elif summary:
        write_manual_summary(vault, summary)
    return 0
