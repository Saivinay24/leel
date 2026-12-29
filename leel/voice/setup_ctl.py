"""
setup_ctl — onboarding, inside the window.

A new user should never have to find a terminal to get started. The steps are
the same ones the CLI documents, run as subprocesses with their real output
streamed back, so this is a face over `leel` rather than a second
implementation that can drift from it.

THE ORDER IS THE ARGUMENT
-------------------------
1. check      is an extractor reachable at all? Everything downstream is a
              no-op without one, and finding that out after a ten-minute
              backfill is the worst possible moment.
2. backfill   seed from coding sessions you have already had. This is first
              among the writing steps because it asks nothing and produces a
              better vault than any interview: it is what you actually did,
              not what you say you do when someone asks.
3. consolidate distil those captures into facts that survive.
4. wire       put the vault on the live path for every agent you have.

Steps are separately runnable and separately reportable. A user who has
already wired their agents should be able to run a backfill without being
walked through the whole thing again, and a failure in step 2 must not present
itself as a failure of onboarding as a whole.

NOTHING HERE IS IRREVERSIBLE WITHOUT SAYING SO. `backfill` without `--apply`
writes nothing and is offered first; `wire` merges and backs up. The one step
that spends real money is `consolidate`, and it says so.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .paths import STATE, ensure_state, vault

STATE_FILE = STATE / "setup.json"
# The sessions the person ticked in the first-run picker. The backfill step
# imports exactly these; without a file it imports everything it finds.
SELECTION_FILE = STATE / "backfill-selection.json"

STEPS = [
    {
        "id": "check",
        "name": "Check the extractor",
        "blurb": "Consolidation shells out to a model to turn sessions into "
                 "facts. If that command is missing, everything after this "
                 "quietly writes nothing.",
        "args": ["check-extractor"],
        "writes": False,
    },
    {
        "id": "backfill",
        "name": "Learn from sessions you have already had",
        "blurb": "Reads the transcripts already on this machine. Asks you "
                 "nothing, and is a better source than any interview: it is "
                 "what you did, not what you say you do.",
        "args": ["backfill", "--apply"],
        "dry": ["backfill"],
        "writes": True,
    },
    {
        "id": "consolidate",
        "name": "Distil it into lasting facts",
        "blurb": "The sleep pass: extract, gate, write. This is the step that "
                 "costs model tokens.",
        "args": ["consolidate"],
        "writes": True,
        "costs": True,
    },
    {
        "id": "wire",
        "name": "Wire it into your agents",
        "blurb": "Claude Code gets hooks; Codex and Gemini get an MCP server "
                 "and a context file. Only the agents you actually have are "
                 "touched, and every write is backed up first.",
        "args": ["init"],
        "dry": ["init", "--dry-run"],
        "writes": True,
    },
]

STEP_IDS = [s["id"] for s in STEPS]
TIMEOUT = 1800          # a backfill over thousands of transcripts is not quick


def sessions() -> dict:
    """Every Claude Code session on this machine, for the first-run picker.

    Read in-process (it only reads), so the picker can open the moment the
    window does instead of waiting on a subprocess.
    """
    from leel import backfill
    inv = backfill.inventory(vault())
    inv["picked"] = sorted(load_selection() or [])
    return inv


def save_selection(ids: list[str]) -> int:
    ensure_state()
    clean = sorted({str(i).strip() for i in ids if str(i).strip()})
    SELECTION_FILE.write_text(json.dumps(clean))
    return len(clean)


def load_selection() -> set[str] | None:
    try:
        return set(json.loads(SELECTION_FILE.read_text()))
    except (OSError, ValueError, TypeError):
        return None


def step_args(step: dict, dry: bool = False) -> list[str] | None:
    """A step's command, with the picker's choice applied to the backfill.

    The preview gets the same selection as the real run. Without it, Preview
    after ticking one session answered "taking all 494 (1700.9 MB)": a dry run
    describing an import nobody asked for.
    """
    base = step.get("dry") if dry else step["args"]
    if base is None:
        return None
    args = list(base)
    if step["id"] == "backfill" and SELECTION_FILE.exists():
        args += ["--ids-file", str(SELECTION_FILE)]
    return args


def load() -> dict:
    from .settings import read_config
    data = read_config(STATE_FILE)
    if not isinstance(data.get("done"), list):
        data["done"] = []
    data["dismissed"] = data.get("dismissed") is True
    return data


def save(data: dict) -> None:
    ensure_state()
    STATE_FILE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def mark(step: str, ok: bool = True) -> dict:
    data = load()
    done = set(data["done"])
    done.add(step) if ok else done.discard(step)
    data["done"] = sorted(done, key=lambda s: STEP_IDS.index(s)
                          if s in STEP_IDS else 99)
    save(data)
    return data


def dismiss(value: bool = True) -> dict:
    data = load()
    data["dismissed"] = bool(value)
    save(data)
    return data


def status() -> dict:
    """What is done, what is left, and whether the vault has anything in it.

    `vaultNotes` is checked rather than trusted from the state file: somebody
    may have run the CLI directly, and onboarding that insists you have not
    started when the vault holds four hundred notes is worse than useless.
    """
    data = load()
    root = vault()
    notes = 0
    try:
        notes = sum(1 for _ in root.rglob("*.md"))
    except OSError:
        pass
    return {
        "steps": [{k: v for k, v in s.items() if k != "args" and k != "dry"}
                  for s in STEPS],
        "done": data["done"],
        "dismissed": data["dismissed"],
        "vault": str(root),
        "vaultNotes": notes,
        # The prompt to onboard disappears once there is a vault OR the user
        # has said no. Nagging somebody who is already set up is the fastest
        # way to make an onboarding flow something people learn to close.
        "needed": notes < 5 and not data["dismissed"],
        "picked": len(load_selection() or ()),
    }


def _availability(name: str) -> str:
    """Use the CLI's own local status. Never expose account details to the UI."""
    exe = shutil.which(name)
    if not exe:
        return "missing"
    if name == "opencode":
        return "ready"
    args = ["auth", "status", "--json"] if name == "claude" else ["login", "status"]
    try:
        p = subprocess.run([exe, *args], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=3)
        if name == "claude":
            signed = json.loads(p.stdout).get("loggedIn")
            if signed is False:
                return "signed out"
            if signed is True and p.returncode == 0:
                return "ready"
        else:
            message = (p.stdout + p.stderr).strip().lower()
            if "not logged in" in message:
                return "signed out"
            if "logged in" in message and p.returncode == 0:
                return "ready"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return "unknown"


def provider_command(name: str, action: str) -> str:
    """Only these commands may open in a visible local setup terminal."""
    from . import agents_ui, hands
    if action == "login":
        return {"claude": "claude auth login", "codex": "codex login"}.get(name, "")
    if action != "install":
        return ""
    if name == "driver":
        # Match install.sh without restarting Leel or touching unrelated settings.
        return ('(f=$(mktemp -t leel-cua.XXXXXX) && '
                'curl -fsSL https://cua.ai/driver/install.sh -o "$f" && '
                f'CUA_DRIVER_RS_VERSION={hands.PINNED} CUA_DRIVER_RS_TELEMETRY_ENABLED=0 '
                'CUA_TELEMETRY_ENABLED=0 CUA_DRIVER_NO_CONNECT=1 CUA_DRIVER_NO_TEST=1 '
                '/bin/bash "$f" --no-connect --no-test --no-modify-path)')
    if name == "claude":
        return "npm i -g @anthropic-ai/claude-code"
    if name in ("opencode", "codex"):
        return agents_ui.AGENTS[name]["installCmd"]
    return ""


def drive_access(open_panel: str = "") -> dict:
    """Probe without prompting. Only an explicit click opens System Settings."""
    from . import hands
    if not hands.driver():
        return {"driver": False}
    current = hands.permissions()
    panels = {"accessibility": "Privacy_Accessibility", "screen": "Privacy_ScreenCapture"}
    if open_panel in panels and not current.get(open_panel):
        url = "x-apple.systempreferences:com.apple.preference.security?" + panels[open_panel]
        subprocess.Popen(["/usr/bin/open", url])
    return dict(current, driver=True)


def web_sites() -> list[dict]:
    """The chat sites the web route knows, for the setup screen."""
    from ..relay.chrome import SITES
    return [{"key": s.key, "name": s.name, "maker": s.maker, "home": s.home,
             "tested": bool(s.tested)} for s in SITES.values()]


def web_accounts() -> dict:
    """Which of them Chrome is signed in to. Opens and closes each page."""
    from ..relay import chrome
    found = chrome.accounts(lambda _: None)
    return found or {key: "not connected" for key in chrome.SITES}


def web_connect() -> str:
    """Get Chrome ready for the person's three clicks. Returns the folder to pick."""
    import subprocess
    import sys
    from ..relay import chrome
    folder = str(chrome.install())
    if sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=folder, text=True)
        subprocess.run(["open", "-a", "Google Chrome", "chrome://extensions"],
                       capture_output=True)
    return folder


def web_open(key: str) -> bool:
    """Show a site in the person's Chrome, for them to sign in."""
    import subprocess
    from ..relay.chrome import SITES
    if key not in SITES:
        return False
    return subprocess.run(["open", "-a", "Google Chrome", SITES[key].home],
                          capture_output=True).returncode == 0


def window_status() -> dict:
    from . import hands, settings
    data = status()
    defaults = settings.load_defaults()
    # Side by side: each CLI may take seconds to answer, and the person is
    # looking at "Checking" the whole time.
    names = ("claude", "codex", "opencode")
    with ThreadPoolExecutor(len(names)) as pool:
        agents = dict(zip(names, pool.map(_availability, names)))
    current = defaults["voiceAgent"]
    suggested = next((key for key in agents if agents[key] == "ready"), "opencode")
    data["power"] = {
        "agents": agents,
        "current": current,
        "selected": current if current in agents else suggested,
        "web": current == "opencode" and defaults["driveWeb"] is True,
        "webSites": defaults["webSites"],
        "sites": web_sites(),
        "first": current == "auto" and data["needed"],
        "driver": bool(hands.driver()),
        "npm": bool(shutil.which("npm")),
    }
    return data


class Runner:
    """Runs one onboarding step and streams its real output to the UI.

    One at a time. Two of these write the same vault, and a backfill racing a
    consolidation is a merge conflict inside somebody's memory.
    """

    def __init__(self, dash):
        self.dash = dash
        self.running = ""
        self._lock = threading.Lock()

    def start_all(self, ids: list[str] | None = None) -> dict:
        """Every step, in order, stopping at the first failure.

        THE FOUR STEPS ARE NOT FOUR DECISIONS. They are one decision -- set
        this up -- with an order that matters (an unreachable extractor makes
        everything after it write nothing) and no branch a person is in a
        position to take. Presenting them as four numbered choices with six
        buttons asked the user to understand the pipeline before using it,
        which is exactly the confusion this replaces. Each step is still
        individually runnable underneath, for when something failed and you
        want to retry just that one.
        """
        with self._lock:
            if self.running:
                return {"ok": False, "error": f"{self.running} is still running"}
            self.running = "all"
        if ids is not None:
            save_selection(ids)
        threading.Thread(target=self._run_all, daemon=True).start()
        return {"ok": True, "error": ""}

    def _run_all(self) -> None:
        try:
            for step in STEPS:
                args = step_args(step)
                self._emit(step="all", line=f"$ leel {' '.join(args)}",
                           start=(step is STEPS[0]))
                code = self._exec(step, args)
                if code != 0:
                    self._emit(step="all", done=True, ok=False,
                               line=f"stopped at \"{step['name']}\" (exit {code}). "
                                    f"Nothing after this ran.")
                    return
                mark(step["id"], True)
            self._emit(step="all", done=True, ok=True,
                       line="done: your vault is wired in.")
        finally:
            self.running = ""
            self.dash.emit_raw({"t": "setup", "v": status()})

    def start(self, step_id: str, dry: bool = False, ids: list[str] | None = None) -> dict:
        step = next((s for s in STEPS if s["id"] == step_id), None)
        if step is None:
            return {"ok": False, "error": f"unknown step {step_id!r}"}
        if ids is not None and step_id == "backfill" and not self.running:
            save_selection(ids)
        args = step_args(step, dry)
        if args is None:
            return {"ok": False, "error": "this step has no dry run"}
        return self.start_args(step_id, args, dry=dry)

    def start_args(self, step_id: str, args: list[str], note: str = "",
                   dry: bool = False) -> dict:
        """Run an arbitrary `leel` command through the same one-at-a-time gate.

        The interview's final step is `leel onboard <file> --apply`, which is
        not one of the four fixed STEPS but writes the same vault — so it has
        to queue behind them rather than beside them. Two of these running at
        once is a merge conflict inside somebody's memory.
        """
        with self._lock:
            if self.running:
                return {"ok": False, "error": f"{self.running} is still running"}
            self.running = step_id
        step = next((s for s in STEPS if s["id"] == step_id),
                    {"id": step_id, "name": step_id})
        # `dry` has to reach _run: passed as False, a Preview of "Wire it into
        # your agents" ticked the step as done with nothing wired.
        threading.Thread(target=self._run, args=(step, list(args), dry, note),
                         daemon=True).start()
        return {"ok": True, "error": ""}

    def _emit(self, **fields) -> None:
        self.dash.emit_raw({"t": "setup.log", **fields})

    def _exec(self, step: dict, args: list[str], sid: str = "") -> int:
        """Run one `leel` command, streaming its output. Returns the exit code."""
        sid = sid or step["id"]
        code = 1
        proc = None
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "leel", *args],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1)
            for line in proc.stdout:                    # type: ignore[union-attr]
                line = line.rstrip()
                if line:
                    self._emit(step=sid, line=line[:400])
            proc.wait(timeout=TIMEOUT)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            if proc:
                proc.kill()
            self._emit(step=sid, line=f"! timed out after {TIMEOUT // 60} minutes")
        except Exception as e:                          # noqa: BLE001
            self._emit(step=sid, line=f"! could not run it: {e}")
        return code

    def _run(self, step: dict, args: list[str], dry: bool, note: str = "") -> None:
        sid = step["id"]
        self._emit(step=sid, line=note or f"$ leel {' '.join(args)}", start=True)
        code = 1
        try:
            code = self._exec(step, args)
        finally:
            self.running = ""
            ok = code == 0
            # A dry run proves nothing about the real one, so it never marks
            # the step complete — it only tells you what would happen.
            if ok and not dry:
                mark(sid, True)
            self._emit(step=sid, done=True, ok=ok, dry=dry,
                       line="done." if ok else f"exited with code {code}")
            self.dash.emit_raw({"t": "setup", "v": status()})
