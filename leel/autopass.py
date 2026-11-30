"""The sleep pass, run by nobody: consolidation without the window or a cron job.

Capture already happens on its own (the Stop hook). What used to need a person
was the second half: something had to run ``leel consolidate`` and ``leel index``
on a schedule, and the only schedulers were the window (while it is open) and a
hand-written cron line. A plugin user who never opens the window had captures
piling up forever, with nothing on screen to say so.

So the SessionStart hook doubles as the scheduler. On every session start it
asks one cheap question, "is a pass due?", and when the answer is yes it starts
a fully detached background process and returns. The hook does not wait for
the pass, does not share a pipe with it, and does not get slower:

    due?   pending captures exist, nothing is running, and either the interval
           (default 2h) has passed since the last pass started, or enough
           captures piled up (default 10) and the last one was a while ago
    spawn  new session + process group, stdin from /dev/null, stdout and
           stderr to a log in the machine-local state dir, LEEL_SKIP_HOOKS=1
    run    under a lockfile (stale-lock recovery by pid): consolidate, then
           maintain --apply, then index, the same steps the window runs

Every consolidation of a vault, whoever started it (this, the window, a cron
line, a person typing ``leel consolidate``), takes the same lock and writes the
same status file. That is what lets ``leel status`` and ``leel doctor`` answer
"when did this vault last learn anything, and did it work" from one place, and
what stops two passes from writing the vault at the same time.

State lives in ``~/.leel/passes/<vault>/`` (``LEEL_STATE_DIR`` overrides
``~/.leel``), never in the vault: whether this laptop ran a pass at 3pm is not a
fact about your memory.

Nothing on the hook path may raise. ``maybe_spawn`` swallows everything; the
worst it can do is not start a pass, which ``leel doctor`` will then report.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import zlib
from pathlib import Path

# subprocess, hashlib and datetime are imported where they are used: this
# module is imported by every SessionStart hook, and those three alone were
# 2ms of the hook's ~20ms, paid even when no pass is due.

from .config import STATE_HOME, set_env
from .config import env as config_env

# Bare names: read as LEEL_<name>, falling back to the pre-rename MEM_<name>.
INTERVAL_ENV = "CONSOLIDATE_EVERY"
PENDING_ENV = "CONSOLIDATE_PENDING"
STATE_ENV = "STATE_DIR"

DEFAULT_INTERVAL = 2 * 3600          # same default cadence as the window
DEFAULT_PENDING_BURST = 10           # this many waiting captures is due early...
BURST_MIN_GAP = 15 * 60              # ...but never more often than this
SPAWN_COOLDOWN = 60                  # two sessions opened together spawn once
LOCK_MAX_AGE = 6 * 3600              # a lock older than this is stale whatever its pid says
LOG_TRIM_BYTES = 1_000_000
LOG_KEEP_BYTES = 200_000

START_MARKER = "--- consolidate start ---"   # the window's log vocabulary, kept
DONE_MARKER = "--- done ---"

HEAD_BYTES = 600
_PENDING = re.compile(r"^consolidated:\s*false\s*$", re.M | re.I)


# ------------------------------------------------------------------- location

def state_root() -> Path:
    chosen = config_env(STATE_ENV)
    return Path(chosen).expanduser() if chosen else STATE_HOME


def state_dir(vault: Path) -> Path:
    """One directory per vault, so two vaults on one machine never share a lock."""
    resolved = str(Path(vault).expanduser().resolve())
    digest = f"{zlib.crc32(resolved.encode('utf-8', 'replace')):08x}"
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(resolved).name)[:24] or "vault"
    return state_root() / "passes" / f"{name}-{digest}"


def lock_path(vault: Path) -> Path:
    return state_dir(vault) / "lock"


def status_path(vault: Path) -> Path:
    return state_dir(vault) / "status.json"


def log_path(vault: Path) -> Path:
    return state_dir(vault) / "pass.log"


# ---------------------------------------------------------------------- config

def parse_interval(value) -> int | None:
    """``"2h"``, ``"30m"``, ``"90s"``, ``"1d"``, ``"7200"`` or ``"off"`` -> seconds.

    ``0``/``off``/``never`` mean "never run on my own". None for garbage, so the
    caller falls back to the default instead of to "never".
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("off", "never", "no", "false", "0", ""):
        return 0
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([smhd]?)", text)
    if not match:
        return None
    unit = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[match.group(2)]
    return int(float(match.group(1)) * unit)


def _settings() -> dict:
    try:
        data = json.loads((state_root() / "settings.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def interval_seconds() -> int:
    """Environment, then ``~/.leel/settings.json`` ``consolidateEvery``, then 2h."""
    for raw in (config_env(INTERVAL_ENV), _settings().get("consolidateEvery")):
        parsed = parse_interval(raw)
        if parsed is not None:
            return parsed
    return DEFAULT_INTERVAL


def pending_burst() -> int:
    for raw in (config_env(PENDING_ENV), _settings().get("consolidatePending")):
        try:
            if raw is not None and int(raw) > 0:
                return int(raw)
        except (TypeError, ValueError):
            continue
    return DEFAULT_PENDING_BURST


def set_interval(value: str) -> int:
    """Persist ``consolidateEvery`` next to the memory switch. Raises ValueError."""
    seconds = parse_interval(value)
    if seconds is None:
        raise ValueError(f"not an interval: {value!r} (try 30m, 2h, 1d or off)")
    path = state_root() / "settings.json"
    data = _settings()
    data["consolidateEvery"] = str(value).strip().lower()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return seconds


def human(seconds: float) -> str:
    seconds = int(seconds)
    if seconds <= 0:
        return "off"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size and seconds % size == 0:
            return f"{seconds // size}{unit}"
    if seconds >= 3600:
        return f"{seconds / 3600:.1f}h"
    if seconds >= 60:
        return f"{seconds // 60}m"
    return f"{seconds}s"


# ---------------------------------------------------------------------- vault

def pending_captures(vault: Path) -> list[Path]:
    """Captures still marked ``consolidated: false``. Reads a few hundred bytes
    of each, so it is cheap enough for the SessionStart hook."""
    out = []
    for folder in ("inbox", "sessions"):
        try:
            paths = sorted((Path(vault) / "episodic" / folder).glob("*.md"))
        except OSError:
            continue
        for path in paths:
            try:
                with path.open("r", encoding="utf-8", errors="replace") as f:
                    head = f.read(HEAD_BYTES)
            except OSError:
                continue
            if _PENDING.search(head):
                out.append(path)
    return out


# ---------------------------------------------------------------------- status

def now() -> float:
    return time.time()


def iso(ts: float | None) -> str:
    import datetime
    if not ts:
        return "never"
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def load_status(vault: Path) -> dict:
    try:
        data = json.loads(status_path(vault).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_status(vault: Path, data: dict) -> None:
    path = status_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def update_status(vault: Path, **fields) -> dict:
    data = load_status(vault)
    data.update(fields)
    data["vault"] = str(Path(vault).expanduser().resolve())
    _write_status(vault, data)
    return data


# ------------------------------------------------------------------------ lock

def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(pid, 0) TERMINATES the process on Windows. Age decides there.
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def read_lock(vault: Path) -> dict | None:
    try:
        data = json.loads(lock_path(vault).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"pid": 0, "started": 0}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        # Half-written by a process that died mid-write: treat as stale.
        return {"pid": 0, "started": 0}


def lock_is_stale(info: dict) -> bool:
    started = float(info.get("started") or 0)
    if now() - started > LOCK_MAX_AGE:
        return True
    return not _pid_alive(int(info.get("pid") or 0))


def running(vault: Path) -> dict | None:
    """The live lock holder, or None. A stale lock reads as nothing running."""
    info = read_lock(vault)
    if info is None or lock_is_stale(info):
        return None
    return info


def acquire(vault: Path, trigger: str = "") -> bool:
    """Take the vault's pass lock. False when a live pass already holds it.

    O_CREAT|O_EXCL makes the take atomic. A lock whose pid is gone (the pass
    was killed, the laptop slept through a reboot) is removed and retaken once;
    the dead pass is recorded so ``leel doctor`` can say it died.
    """
    path = lock_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"pid": os.getpid(), "started": now(), "trigger": trigger})
    for _ in range(2):
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            info = read_lock(vault)
            if info is not None and not lock_is_stale(info):
                return False
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            if info and info.get("pid"):
                update_status(vault, died={"pid": info.get("pid"),
                                           "started": info.get("started"),
                                           "noticed": now()})
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
        return True
    return False


def release(vault: Path) -> None:
    info = read_lock(vault)
    if info is not None and int(info.get("pid") or 0) == os.getpid():
        try:
            lock_path(vault).unlink()
        except FileNotFoundError:
            pass


# ----------------------------------------------------------------- consolidate

def summarize_report(report: dict) -> dict:
    return {
        "kept": len(report.get("kept") or []),
        "rejected": len(report.get("rejected") or []),
        "ungrounded": len(report.get("ungrounded") or []),
        "failed_sources": list(report.get("failed_sources") or [])[:50],
        "extractor_failed": bool(report.get("extractor_failed")),
        "extractor_message": str(report.get("extractor_message") or "")[:2000],
    }


def record_consolidation(vault: Path, trigger: str, started: float,
                         report: dict | None, error: str | None) -> dict:
    """Write the outcome of one consolidation where status/doctor read it.

    A pass is *successful* when it ran to the end and the extractor produced
    something usable. A pass with some failed sources is still successful (the
    others were learned, the failures are retried), and is reported as such.
    """
    last = {"trigger": trigger, "started": started, "finished": now(),
            "error": error}
    if report is not None:
        last.update(summarize_report(report))
    ok = error is None and report is not None and not last.get("extractor_failed")
    last["ok"] = ok
    fields = {"last": last}
    if ok:
        fields["last_success"] = last["finished"]
    return update_status(vault, **fields)


def consolidate_locked(vault: Path, trigger: str, commit: bool = False, after=None):
    """``consolidate.run`` under the vault lock, with the outcome recorded.

    ``after(report)``, when given, runs while the lock is still held, so the
    follow-up steps that also write the vault (maintain, index) are covered by
    the same lock as consolidation and no second pass can start between them.

    Returns ``(report, None)``, or ``(None, holder)`` when another pass holds
    the lock. An exception is recorded and re-raised.
    """
    from . import consolidate
    if not acquire(vault, trigger):
        return None, read_lock(vault)
    started = now()
    try:
        update_status(vault, current={"trigger": trigger, "started": started,
                                      "pid": os.getpid()})
        try:
            report = consolidate.run(vault, commit=commit)
        except Exception as exc:
            record_consolidation(vault, trigger, started, None,
                                 f"{type(exc).__name__}: {exc}")
            raise
        record_consolidation(vault, trigger, started, report, None)
        if after is not None:
            after(report)
        return report, None
    finally:
        try:
            update_status(vault, current=None)
        except OSError:
            pass
        release(vault)


# ------------------------------------------------------------------- due/spawn

def due(vault: Path, pending: int | None = None, status: dict | None = None,
        at: float | None = None) -> tuple[bool, str]:
    """Is a background pass due? Returns ``(due, reason)``. Never raises."""
    at = now() if at is None else at
    every = interval_seconds()
    if every <= 0:
        return False, "auto consolidation is off (consolidateEvery=off)"
    if pending is None:
        pending = len(pending_captures(vault))
    if pending <= 0:
        return False, "nothing pending"
    status = load_status(vault) if status is None else status
    spawned = float(status.get("last_spawn") or 0)
    if at - spawned < SPAWN_COOLDOWN:
        return False, "a pass was started under a minute ago"
    if running(vault):
        return False, "a pass is running"
    last = status.get("last") or {}
    last_start = max(float(last.get("started") or 0), spawned)
    if not last_start:
        return True, f"{pending} pending, no pass has run yet"
    elapsed = at - last_start
    if elapsed >= every:
        return True, f"{pending} pending, last pass {human(elapsed)} ago (interval {human(every)})"
    # Early pass on a pile-up, unless the extractor is known broken: retrying a
    # broken extractor every 15 minutes only burns time and fills the log.
    if (pending >= pending_burst() and elapsed >= BURST_MIN_GAP
            and not last.get("extractor_failed")):
        return True, f"{pending} pending (>= {pending_burst()}), last pass {human(elapsed)} ago"
    return False, f"next pass in {human(every - elapsed)}"


def _child_env(vault: Path) -> dict:
    from .hooks import mark_skip_hooks
    env = dict(os.environ)
    mark_skip_hooks(env)              # anything this pass runs is Leel talking to itself
    set_env(env, "DIR", str(vault))
    # The package that is running now is the one the child must import: the
    # plugin cache has nothing pip-installed, only this directory on sys.path.
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    env["PYTHONPATH"] = pkg_parent + (os.pathsep + env["PYTHONPATH"]
                                      if env.get("PYTHONPATH") else "")
    return env


def _trim_log(path: Path) -> None:
    try:
        if path.stat().st_size <= LOG_TRIM_BYTES:
            return
        with path.open("rb") as f:
            f.seek(-LOG_KEEP_BYTES, 2)
            keep = f.read()
        path.write_bytes(keep)
    except OSError:
        pass


def spawn(vault: Path, trigger: str = "session-start") -> int:
    """Start ``leel autopass run`` fully detached. Returns the child's pid.

    New session and process group (so a harness that kills the hook's group on
    timeout cannot take the pass with it), stdin from /dev/null, stdout and
    stderr to the log file (so the harness, which reads the hook's stdout until
    EOF, is never left waiting on a pipe the child inherited).
    """
    import subprocess
    log = log_path(vault)
    log.parent.mkdir(parents=True, exist_ok=True)
    _trim_log(log)
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x8)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200))
    else:
        kwargs["start_new_session"] = True
    with log.open("ab") as out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "leel", "autopass", "run", "--trigger", trigger],
            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
            close_fds=True, env=_child_env(vault), cwd=str(state_dir(vault)),
            **kwargs)
    update_status(vault, last_spawn=now(), last_spawn_pid=proc.pid)
    return proc.pid


def maybe_spawn(vault: Path, pending: int | None = None) -> str:
    """The SessionStart hook's whole involvement. Returns what it decided.

    Respects the memory switch (off: nothing at all; on and capture-only:
    consolidation is learning, which capture-only exists to keep doing) and
    LEEL_SKIP_HOOKS. Never raises.
    """
    try:
        from . import switch
        from .hooks import hooks_skipped
        if hooks_skipped():
            return "skip: LEEL_SKIP_HOOKS"
        if not switch.captures():
            return "skip: memory is off"
        is_due, reason = due(vault, pending)
        if not is_due:
            return f"not due: {reason}"
        pid = spawn(vault)
        return f"spawned pid {pid}: {reason}"
    except Exception as exc:                            # noqa: BLE001
        return f"error: {type(exc).__name__}: {exc}"


# ------------------------------------------------------------------ the child

def run_pass(vault: Path, trigger: str = "manual") -> int:
    """consolidate -> maintain --apply -> index, under the lock. The child body.

    In-process rather than three subprocesses, so the consolidation report
    (failed sources, extractor verdict) is recorded as data, not scraped from
    a log. ``verify`` is left to the window and to people: it checks the
    library, not the vault's last pass.
    """
    import datetime
    from . import indexer, maintain
    vault = Path(vault).expanduser().resolve()
    set_env(os.environ, "DIR", str(vault))
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{stamp}] {START_MARKER} vault={vault} trigger={trigger} pid={os.getpid()}",
          flush=True)
    outcome = {}

    def follow_up(report):
        # Runs inside the lock: maintain and index write the vault too.
        s = summarize_report(report)
        outcome["summary"] = s
        print(f"consolidate: kept {s['kept']}, rejected {s['rejected']}, "
              f"ungrounded {s['ungrounded']}, failed sources {len(s['failed_sources'])}",
              flush=True)
        for item in s["failed_sources"]:
            print(f"  FAILED: {item.get('source')}: {item.get('reason')}", flush=True)
        for line in report.get("log") or []:
            print(f"  wrote: {line}", flush=True)
        if s["extractor_failed"]:
            print(f"FAIL: {s['extractor_message']}", flush=True)
        steps_ok = True
        for label, step in (("maintain", lambda: maintain.main(["--apply"])),
                            ("index", lambda: indexer.main([]))):
            print(f"{label}...", flush=True)
            try:
                step()
            except Exception as exc:                    # noqa: BLE001
                steps_ok = False
                print(f"! {label} failed: {type(exc).__name__}: {exc}", flush=True)
                update_status(vault, step_error=f"{label}: {type(exc).__name__}: {exc}")
        if steps_ok:
            update_status(vault, step_error=None)
        outcome["steps_ok"] = steps_ok
        print(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {DONE_MARKER}", flush=True)

    try:
        report, holder = consolidate_locked(vault, trigger, after=follow_up)
    except Exception as exc:                            # noqa: BLE001
        print(f"! consolidate crashed: {type(exc).__name__}: {exc}", flush=True)
        return 1
    if report is None:
        print(f"another pass is running (pid {(holder or {}).get('pid')}); not starting a second",
              flush=True)
        return 0
    s = outcome["summary"]
    steps_ok = outcome["steps_ok"]
    return 0 if steps_ok and not s["extractor_failed"] else 1


# ------------------------------------------------------------------ reporting

def problems(vault: Path, at: float | None = None) -> list[dict]:
    """What is wrong with this vault's consolidation loop, each with its fix.

    Shared by ``leel status``, ``leel doctor`` and the window's Health panel, so
    the three can never tell different stories. Each item: name, detail, fix,
    level ('bad' red, 'warn' amber).
    """
    at = now() if at is None else at
    out = []
    status = load_status(vault)
    last = status.get("last") or {}
    pending = pending_captures(vault)
    every = interval_seconds()
    log = log_path(vault)

    if last.get("extractor_failed") or (last.get("error") and not last.get("ok")):
        what = (last.get("extractor_message") or last.get("error") or "").strip()
        first = what.splitlines()[0] if what else "no detail recorded"
        out.append({"name": "extractor broken" if last.get("extractor_failed") else "pass crashed",
                    "detail": f"last pass ({iso(last.get('finished'))}) learned nothing: {first[:160]}",
                    "fix": "leel check-extractor   (then: leel autopass run)", "level": "bad"})
    elif last.get("failed_sources"):
        failed = last["failed_sources"]
        names = ", ".join(str(f.get("source")) for f in failed[:3])
        reasons = "; ".join(sorted({str(f.get("reason"))[:80] for f in failed}))[:200]
        out.append({"name": "failed sources",
                    "detail": f"last pass ({iso(last.get('finished'))}): {len(failed)} source(s) "
                              f"failed ({names}{'...' if len(failed) > 3 else ''}): {reasons}",
                    "fix": f"retried automatically next pass; details in {log}. "
                           "Force a retry now: leel autopass run", "level": "warn"})

    if pending and every > 0:
        last_ok = float(status.get("last_success") or 0)
        oldest = min((_mtime(p, at) for p in pending), default=at)
        # The clock starts at whichever is later: the last pass that worked, or
        # the moment the oldest waiting capture was written. A week-old success
        # followed by a capture made a minute ago is not a stall.
        since = max(last_ok, oldest)
        if at - since > 2 * every:
            when = iso(last_ok) if last_ok else "never"
            out.append({"name": "consolidation stalled",
                        "detail": f"{len(pending)} capture(s) pending and no successful pass in "
                                  f"{human(at - since)} (interval {human(every)}; last success {when})",
                        "fix": "leel autopass run   (runs it now, in the foreground; "
                               f"see {log})", "level": "bad"})
    elif pending and every <= 0 and len(pending) > DEFAULT_PENDING_BURST:
        out.append({"name": "auto consolidation off",
                    "detail": f"{len(pending)} captures pending and nothing will run on its own",
                    "fix": "leel autopass every 2h   (or run it by hand: leel consolidate)",
                    "level": "warn"})

    if status.get("step_error"):
        out.append({"name": "index/maintain failed", "detail": str(status["step_error"])[:200],
                    "fix": "leel index && leel maintain --apply", "level": "warn"})
    died = status.get("died") or {}
    if died and float(died.get("noticed") or 0) > float(last.get("finished") or 0):
        out.append({"name": "pass died", "detail": f"pass pid {died.get('pid')} started "
                                                    f"{iso(died.get('started'))} never finished",
                    "fix": f"see {log}; it reruns on the next session start", "level": "warn"})
    return out


def _mtime(path: Path, default: float) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return default


def snapshot(vault: Path) -> dict:
    """Everything ``leel status`` prints, as data (also used by tests)."""
    from . import switch
    status = load_status(vault)
    pending = pending_captures(vault)
    holder = running(vault)
    is_due, reason = due(vault, len(pending), status)
    return {
        "vault": str(vault),
        "switch": switch.mode(),
        "interval": interval_seconds(),
        "pending": len(pending),
        "provisional": _count_provisional(vault),
        "running": holder,
        "last": status.get("last") or {},
        "last_success": status.get("last_success"),
        "due": is_due,
        "due_reason": reason,
        "log": str(log_path(vault)),
        "problems": problems(vault),
    }


def _count_provisional(vault: Path) -> int:
    try:
        from .recall import provisional_nodes
        return len(provisional_nodes(vault))
    except Exception:                                   # noqa: BLE001
        return 0


# ------------------------------------------------------------------------ cli

USAGE = """usage: leel autopass [status|run|every <interval>|due]

  status            (default) last pass, pending captures, problems
  run               run the pass now in the foreground: consolidate,
                    maintain --apply, index (same lock as the background one)
  every <interval>  how often a session start may start a background pass:
                    30m, 2h (default), 1d, or off
  due               say whether a session start would start a pass right now

The SessionStart hook starts a pass on its own when one is due; nobody has to
run this. LEEL_CONSOLIDATE_EVERY overrides the interval for one shell.
"""


def main(argv=None) -> int:
    from .config import vault_path
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    cmd = args[0] if args else "status"
    vault = vault_path()
    if cmd == "run":
        trigger = "manual"
        if "--trigger" in args[1:]:
            i = args.index("--trigger")
            trigger = args[i + 1] if i + 1 < len(args) else trigger
        return run_pass(vault, trigger)
    if cmd == "every":
        if len(args) < 2:
            print(f"auto consolidation every {human(interval_seconds())}")
            return 0
        try:
            seconds = set_interval(args[1])
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
        print(f"auto consolidation every {human(seconds)} (saved to "
              f"{state_root() / 'settings.json'})")
        return 0
    if cmd == "due":
        is_due, reason = due(vault)
        print(("due: " if is_due else "not due: ") + reason)
        return 0
    if cmd == "status":
        from .status import main as status_main
        return status_main([])
    print(USAGE, file=sys.stderr)
    return 2
