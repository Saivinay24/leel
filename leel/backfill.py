"""Learn from the conversations you have already had.

The best onboarding question is the one you don't have to ask. Anyone who has
used Claude Code has a folder of transcripts — months of real decisions, real
preferences, real corrections, in their own words. That is a better source than
an interview, because it is what someone actually did rather than what they
say they do when asked.

    python3 -m leel backfill                 # what's there, writes nothing
    python3 -m leel backfill --apply         # capture all of it
    python3 -m leel backfill --list          # every session, as JSON (the picker reads this)
    python3 -m leel backfill --apply --ids-file picked.txt   # only the ones you chose
    python3 -m leel backfill --apply --days 90 --max 200     # or narrow it yourself

This only CAPTURES. Captures are inert markdown in `episodic/`; nothing enters
the vault as a fact until consolidation runs them through the same REJECT gate
as everything else, quote-grounded against the source. Backfilling a thousand
sessions cannot flood the vault with junk, because the gate is the same gate.

Deliberately not automatic. Reading your own history is a decision you should
make on purpose, and `--apply` is where you make it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .config import vault_path

# Claude Code's transcript layout: one directory per project cwd, one JSONL per
# session. Overridable the same way the CLI overrides it.
CLAUDE_HOME = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
PROJECTS = CLAUDE_HOME / "projects"

# Below this a transcript is a false start — one prompt, a typo, an accidental
# launch. There is nothing in it to learn and it costs a consolidation slot.
MIN_BYTES = 4_000
# No window and no cap by default. A first run that silently took the 150
# newest of 486 sessions, from one project, was not "your history": it was a
# recency sample nobody asked for. Everything is listed; the person picks.
# `--days` / `--max` still narrow it for whoever wants that. 0 means no limit.
DEFAULT_DAYS = 0
DEFAULT_MAX = 0

# Sessions that are almost never somebody's real work: agent scratchpads,
# temp dirs, Leel's own passes. Listed (nothing is hidden) but unticked.
NOISE_MARKERS = ("/private/tmp/", "/private/var/folders/", "/tmp/", "/scratchpad",
                 "/.claude/spares/", "/.mem/passes/")


def discover(days: int = DEFAULT_DAYS, min_bytes: int = MIN_BYTES,
             projects: Path | None = None) -> list[dict]:
    """Every transcript worth reading, newest first. `days` <= 0 means all."""
    root = projects or PROJECTS
    cutoff = time.time() - days * 86400 if days and days > 0 else 0.0
    found = []
    mine = 0
    try:
        candidates = list(root.glob("*/*.jsonl"))
    except OSError:
        return []
    titles = desktop_titles()
    for path in candidates:
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime < cutoff or stat.st_size < min_bytes:
            continue
        if is_mem_own(path):
            mine += 1
            continue
        info = _digest(path)
        cwd = info["cwd"]
        found.append({"path": path, "id": path.stem, "short": path.stem[:8],
                      "agent": "claude", "mtime": stat.st_mtime,
                      "bytes": stat.st_size, "cwd": cwd,
                      "project": Path(cwd).name if cwd else _unmangle(path.parent.name),
                      "title": titles.get(path.stem) or info["title"],
                      "scripted": info["scripted"],
                      "noise": info["scripted"] or is_noise(cwd or path.parent.name)})
    if projects is None:
        found += _other_agents(cutoff)
    found.sort(key=lambda f: -f["mtime"])
    discover.skipped_own = mine
    return found


def _other_agents(cutoff: float) -> list[dict]:
    """Past sessions from OpenCode, Codex and the rest, as import items.

    Each agent keeps its own store in its own format; its adapter lists and
    reads it. The short id is the END of the agent's id: OpenCode ids share a
    time-ordered prefix ("ses_d865..."), so the first 8 characters collide.
    """
    from . import adapters
    out = []
    for a in adapters.installed():
        if a.name == "claude":
            continue
        try:
            rows = a.sessions(None, limit=500)
        except Exception:                           # noqa: BLE001
            continue
        for r in rows:
            sid, ts = r.get("id") or "", float(r.get("updated") or 0)
            if not sid or ts < cutoff:
                continue
            cwd = r.get("cwd") or ""
            out.append({"path": None, "id": sid, "short": sid[-8:], "agent": a.name,
                        "mtime": ts, "bytes": 0, "cwd": cwd,
                        "project": Path(cwd).name if cwd else a.label,
                        "title": r.get("title") or "", "scripted": False,
                        "noise": is_noise(cwd) if cwd else False})
    return out


def is_noise(cwd: str) -> bool:
    c = (cwd or "").replace("\\", "/") + "/"
    return any(m in c for m in NOISE_MARKERS) or c.startswith("-private-")


def _unmangle(name: str) -> str:
    """Best label for a folder whose transcripts carry no cwd. Not a real
    path (the mangling is lossy), just the last segment, readable."""
    return name.strip("-").rsplit("-", 1)[-1] or name


def desktop_titles() -> dict[str, str]:
    """Titles the Claude desktop app gave its Code sessions, by CLI session id.

    The app keeps one small JSON per session (title, cliSessionId) beside the
    transcripts it shares with the CLI. Those titles are what the person saw
    in the sidebar, so they are the best label there is. Absent off macOS or
    without the app, which is fine: the transcript's own title is the fallback.
    """
    root = Path.home() / "Library" / "Application Support" / "Claude" / "claude-code-sessions"
    out: dict[str, str] = {}
    try:
        files = list(root.glob("*/*/*.json"))
    except OSError:
        return out
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue                    # the app keeps other JSON there too
        sid, title = d.get("cliSessionId"), d.get("title")
        if sid and title:
            out[sid] = str(title)[:120]
    return out


def _digest(path: Path, limit: int = 400) -> dict:
    """True cwd, a human label, and whether a person was ever in the session.

    `scripted`: Claude Code stamps every record with how it was started.
    `sdk-cli` is `claude -p` or the Agent SDK, and a session started that way
    with at most one prompt is a program calling the model (a summarizer, an
    extractor, a phone reply), not somebody working. On a real machine those
    were 503 of 580 transcripts. They are listed, never hidden, but they are
    not anybody's history and are not ticked.
    """
    cwd = title = prompt = entry = None
    prompts = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i >= limit or prompts > 1 and cwd and title:
                    break
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(obj, dict):
                    continue
                entry = entry or obj.get("entrypoint")
                if cwd is None and obj.get("cwd"):
                    cwd = obj["cwd"]
                if title is None and obj.get("type") in ("ai-title", "custom-title", "summary"):
                    title = obj.get("customTitle") or obj.get("aiTitle") or obj.get("summary")
                if obj.get("type") == "user" and not obj.get("isMeta"):
                    c = (obj.get("message") or {}).get("content")
                    if isinstance(c, list):
                        c = " ".join(b.get("text", "") for b in c
                                     if isinstance(b, dict) and b.get("type") == "text")
                    c = " ".join(str(c or "").split())
                    if c and not c.startswith("<"):
                        prompts += 1
                        prompt = prompt or c[:100]
    except OSError:
        pass
    return {"cwd": cwd or "", "title": (title or prompt or "")[:120],
            "scripted": entry == "sdk-cli" and prompts <= 1}


def inventory(vault: Path, days: int = DEFAULT_DAYS) -> dict:
    """Everything on this machine, grouped by project, JSON-safe.

    What the first-run picker shows. Nothing is dropped: sessions already in
    the vault are listed (and marked), noise is listed (and unticked).
    """
    have = captured_ids(vault)
    groups: dict[str, dict] = {}
    for item in discover(days):
        # Scripted calls get their own group beside the project they ran in,
        # so a project's real sessions are not buried under 346 summarizer runs.
        key = (item["cwd"] or item["project"], item["scripted"])
        label = item["project"] + (" · scripted calls" if item["scripted"] else "")
        g = groups.setdefault(key, {"project": label, "cwd": item["cwd"],
                                    "noise": item["noise"], "scripted": item["scripted"],
                                    "sessions": []})
        g["sessions"].append({
            "id": item["id"], "title": item["title"] or "(untitled)",
            "mtime": int(item["mtime"]), "bytes": item["bytes"],
            "already": item["short"] in have, "noise": item["noise"],
            "agent": item.get("agent", "claude"),
            "scripted": item["scripted"]})
    out = sorted(groups.values(), key=lambda g: (g["noise"], -max(s["mtime"] for s in g["sessions"])))
    total = sum(len(g["sessions"]) for g in out)
    return {"root": str(PROJECTS), "groups": out, "total": total,
            "people": sum(1 for g in out for s_ in g["sessions"] if not s_["scripted"]),
            "already": sum(s["already"] for g in out for s in g["sessions"]),
            "skippedOwn": getattr(discover, "skipped_own", 0)}


def is_mem_own(path: Path) -> bool:
    """Is this transcript one of Leel's own model calls?

    Consolidation and `check-extractor` run `claude -p`, and the CLI writes
    each of those sessions to ~/.claude/projects like any other. The hooks
    already ignore them (LEEL_SKIP_HOOKS), but backfill reads the folder
    directly, so a backfill run after any consolidation captured the
    extractor's own prompt (which embeds a whole earlier session) as a new
    "session" for the next pass to extract again: the self-feeding loop,
    through the side door. Recognised by the first user message, which is
    one of our two fixed prompts, never anything a person typed.
    """
    from .consolidate import EXTRACT_PROMPT, PROBE_PROMPT
    head = EXTRACT_PROMPT.split("\n", 1)[0]
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(40), f):
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if obj.get("type") != "user":
                    continue
                content = (obj.get("message") or {}).get("content")
                if isinstance(content, list):
                    content = "".join(b.get("text", "") for b in content
                                      if isinstance(b, dict))
                text = str(content or "").lstrip()
                return text.startswith(head) or text.startswith(PROBE_PROMPT)
    except OSError:
        return False
    return False


def _cwd_of(path: Path) -> str:
    """The real working directory, read from inside the transcript.

    The directory name is NOT reversible: Claude Code builds it by replacing
    every "/" with "-", so `-Users-me-my-project` is as consistent with
    `my/project` as with `my-project`. Every record carries the true `cwd`, so
    read it instead of trying to undo the mangling.
    """
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for _ in range(20):
                line = f.readline()
                if not line:
                    break
                try:
                    cwd = json.loads(line).get("cwd")
                except ValueError:
                    continue
                if cwd:
                    return Path(cwd).name
    except OSError:
        pass
    return ""


def run(vault: Path, days: int = DEFAULT_DAYS, limit: int = DEFAULT_MAX,
        apply: bool = False, ids: set[str] | None = None) -> dict:
    from . import capture

    found = discover(days)
    on_machine = len(found)
    if ids is not None:
        # The picker's choice is the whole selection: no window, no cap.
        found = [i for i in found if i["id"] in ids]
    # Sessions already in the vault are not backfilled again. Re-capturing
    # one rewrote its file with `consolidated: false`, so running
    # `backfill --apply` a second time (an ordinary thing to do after reading
    # the README twice) silently queued every already-distilled session for
    # another model call. The Stop hook keeps live sessions current; backfill
    # is only for history the vault has never seen.
    have = captured_ids(vault)
    already = [i for i in found if i["short"] in have]
    found = [i for i in found if i["short"] not in have]
    selected = found[:limit] if limit and limit > 0 else found
    written: list[Path] = []
    if apply:
        for item in selected:
            try:
                if item["path"] is None:
                    path = _write_other(vault, item)
                else:
                    path = capture.write_session(
                        vault, str(item["path"]), project=item["project"],
                        session_id=item["path"].stem)
            except Exception:                       # noqa: BLE001
                continue                            # one bad transcript is not fatal
            if path:
                written.append(path)

    projects: dict[str, int] = {}
    for item in selected:
        projects[item["project"]] = projects.get(item["project"], 0) + 1
    return {"found": len(found), "selected": len(selected), "written": written,
            "projects": projects, "bytes": sum(i["bytes"] for i in selected),
            "on_machine": on_machine,
            "already": len(already)}


def _write_other(vault: Path, item: dict):
    import datetime
    from . import adapters, capture
    a = adapters.get(item["agent"])
    turns = [(role, adapters.strip_preamble(t) if role == "user" else t)
             for role, t in (a.read(item["id"]) if a else [])]
    date = datetime.date.fromtimestamp(item["mtime"]).isoformat() if item["mtime"] \
        else datetime.date.today().isoformat()
    return capture.write_turns(vault, turns, item["short"], date, item["project"],
                               f"{item['agent']}:{item['id']}")


def captured_ids(vault: Path) -> set[str]:
    """Short session ids that already have a capture, from any day."""
    try:
        names = [p.stem for p in (Path(vault) / "episodic" / "sessions").glob("*.md")]
    except OSError:
        return set()
    # Captures are named <YYYY-MM-DD>-<first 8 chars of the session id>.md
    return {n[11:] for n in names if len(n) > 11}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="leel backfill",
        description="seed the vault from your existing Claude Code transcripts")
    parser.add_argument("--apply", action="store_true", help="write the captures")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS,
                        help="how far back to look in days (default: all)")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX, dest="limit",
                        help="most recent N transcripts (default: no cap)")
    parser.add_argument("--list", action="store_true",
                        help="print every session as JSON (what the picker shows), write nothing")
    parser.add_argument("--ids-file",
                        help="only these sessions: a file of session ids, one per line or a JSON list")
    parser.add_argument("--vault")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    vault = vault_path(args.vault)
    cli = cli_name()
    if not PROJECTS.is_dir():
        print(f"No transcripts at {PROJECTS}.\n"
              "Nothing to backfill. Answer the ten questions instead "
              f"(`{cli} voice`, then Setup), or just start working and let the "
              "Stop hook capture as you go.")
        return 0

    if args.list:
        print(json.dumps(inventory(vault, days=args.days)))
        return 0

    ids = None
    if args.ids_file:
        ids = read_ids(Path(args.ids_file))
        if not ids:
            print(f"No session ids in {args.ids_file}. Nothing selected, nothing written.")
            return 0

    result = run(vault, days=args.days, limit=args.limit, apply=args.apply, ids=ids)
    print(f"vault: {vault}")
    if getattr(discover, "skipped_own", 0):
        print(f"skipping {discover.skipped_own} of Leel's own extractor calls")
    if result["already"]:
        print(f"skipping {result['already']} sessions already in the vault")
    if not result["selected"]:
        if result["already"]:
            print("Nothing new to backfill. New sessions are captured by the "
                  "Stop hook as you work.")
        else:
            span = f"in the last {args.days} days" if args.days > 0 else "on this machine"
            print(f"Found no transcripts over {MIN_BYTES:,} bytes {span}.\n"
                  "Just start working: the Stop hook captures as you go.")
        return 0

    top = sorted(result["projects"].items(), key=lambda kv: -kv[1])[:8]
    span = f"in the last {args.days} days" if args.days > 0 else "on this machine"
    if ids is not None:
        print(f"{result['on_machine']} sessions on this machine; importing the "
              f"{result['selected']} you picked ({result['bytes'] / 1e6:.1f} MB) "
              f"across {_n_projects(result['projects'])}:\n")
    picked = ("you picked " if ids is not None else
              "taking all " if result["selected"] == result["found"] else
              f"taking the {result['selected']} most recent of ")
    if ids is None:
        print(f"{result['found']} new transcripts {span}; {picked}{result['selected']} "
              f"({result['bytes'] / 1e6:.1f} MB) across {_n_projects(result['projects'])}:\n")
    for name, count in top:
        print(f"  {count:>4}  {name}")
    if len(result["projects"]) > len(top):
        print(f"  {'…':>4}  and {len(result['projects']) - len(top)} more")

    if not args.apply:
        print("\nDry run, nothing written. Re-run with --apply to capture these.")
        print("Captures are inert: consolidation still gates every candidate "
              "against your own words before anything enters the vault.")
        return 0

    print(f"\ncaptured {len(result['written'])} sessions into episodic/")
    print("\nNext:")
    print(f"  {cli} check-extractor   # confirm extraction can run")
    print(f"  {cli} consolidate       # distil them into facts (one model call per session)")
    print(f"  {cli} recall \"what am I working on\"   # see what it learned")
    print("\nTranscripts teach it your projects and decisions, not who you are: "
          "your name, your people and your hard lines come from the ten "
          f"questions (`{cli} voice`, then Setup, or `{cli} onboard`).")
    return 0


def _n_projects(projects: dict) -> str:
    return f"{len(projects)} project{'' if len(projects) == 1 else 's'}"


def read_ids(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return set()
    if text.startswith("["):
        try:
            return {str(x).strip() for x in json.loads(text) if str(x).strip()}
        except ValueError:
            return set()
    return {ln.strip() for ln in text.splitlines() if ln.strip()}


def cli_name() -> str:
    """How to spell the command for whoever is reading this output.

    `python3 -m leel` is right from a clone and wrong from a pip install into a
    virtualenv, where `python3` may be another interpreter entirely; the
    console script is what that user actually typed.
    """
    from .config import IS_SOURCE_CHECKOUT
    return "python3 -m leel" if IS_SOURCE_CHECKOUT else "leel"
