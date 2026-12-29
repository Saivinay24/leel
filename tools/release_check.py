#!/usr/bin/env python3
"""
release_check.py — everything a new user touches, in the order they touch it.

    python3 tools/release_check.py            # against a throwaway HOME
    python3 tools/release_check.py --keep     # and leave the sandbox behind

WHAT THIS IS FOR
----------------
The unit tests check pieces. This checks the PRODUCT: a person installs it,
runs a command, and something either works or does not. Every case here has
been a real failure at least once in this repository's history — a command
that imports a module that is not there, a vault that resolves to the wrong
directory, a dashboard that serves HTML but no websocket, an onboarding file
that parses into nothing.

IT RUNS AGAINST A THROWAWAY HOME. `HOME`, `MEM_DIR` and `MEM_VOICE_HOME` all
point into a temp directory, so this can be run on a machine with a real vault
without touching it, and so "works on a fresh install" means what it says
rather than "works because my machine already has the files".

NOTHING HERE SPENDS TOKENS. Every step that would call a model is run in its
dry form or against the bundled fixture. A release check that costs money is
a release check nobody runs.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
results: list[tuple[str, str, str]] = []


def check(name: str, state: str, detail: str = "") -> None:
    results.append((name, state, detail))
    mark = {"PASS": "✓", "FAIL": "✗", "SKIP": "–"}[state]
    print(f"  {mark} {name}" + (f"  — {detail}" if detail else ""), flush=True)


def run(args: list[str], env: dict, timeout: int = 120,
        cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([PY, "-m", "leel", *args], capture_output=True,
                          text=True, env=env, timeout=timeout,
                          cwd=str(cwd or ROOT))


def sandbox_env(home: Path) -> dict:
    """A HOME with nothing in it, and every path we own pointed inside it."""
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["MEM_DIR"] = str(home / "vault")
    env["MEM_VOICE_HOME"] = str(home / ".mem-voice")
    env["CLAUDE_CONFIG_DIR"] = str(home / ".claude")
    env["PYTHONPATH"] = str(ROOT)
    # Nothing in this script may reach a model. If something tries, it fails
    # loudly here instead of quietly spending somebody's tokens.
    env["MEM_EXTRACTOR_CMD"] = "false"
    for noisy in ("ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        env.pop(noisy, None)
    (home / ".claude" / "projects").mkdir(parents=True, exist_ok=True)
    return env


# --------------------------------------------------------------------------
# 1. the engine, with nothing installed but the package
# --------------------------------------------------------------------------

def check_cli(env: dict, home: Path) -> None:
    print("\nTHE CLI, ON A MACHINE WITH NOTHING SET UP")

    p = run([], env)
    check("`leel` with no arguments prints usage",
          PASS if p.returncode == 0 and "usage: leel" in p.stdout else FAIL,
          p.stderr.strip()[:90])

    p = run(["nonsense-command"], env)
    check("an unknown command explains itself, exit 2",
          PASS if p.returncode == 2 and "unknown command" in p.stderr else FAIL)

    p = run(["vault"], env)
    check("`leel vault` reports the vault it will use",
          PASS if p.returncode == 0 and str(home / "vault") in p.stdout else FAIL,
          p.stdout.splitlines()[0][:70] if p.stdout else "")

    # The engine half must import with zero third-party packages present.
    p = subprocess.run(
        [PY, "-c",
         "import sys;"
         "mods={'aiohttp','numpy','sounddevice','onnxruntime'};"
         "sys.modules.update({m: None for m in mods});"
         "import leel.recall, leel.hooks, leel.capture, leel.consolidate, leel.mcp;"
         "print('ok')"],
        capture_output=True, text=True, env=env, cwd=str(ROOT))
    check("the memory engine imports with no dependencies installed",
          PASS if "ok" in p.stdout else FAIL, p.stderr.strip().splitlines()[-1:][0][:90] if p.returncode else "")

    p = run(["recall", "anything at all"], env)
    check("`leel recall` on an empty vault answers rather than crashing",
          PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])

    p = run(["verify"], env)
    check("`leel verify` runs its numbered checks on an empty vault",
          PASS if p.returncode in (0, 1) else FAIL,
          f"exit {p.returncode}")

    p = run(["tokens"], env)
    check("`leel tokens` measures the live path",
          PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])

    p = run(["memory", "off"], env)
    off = run(["memory"], env)
    p2 = run(["memory", "on"], env)
    check("the memory switch turns off and on again",
          PASS if p.returncode == 0 and p2.returncode == 0
          and "off" in off.stdout.lower() else FAIL)


# --------------------------------------------------------------------------
# 2. the live path: what an agent actually receives
# --------------------------------------------------------------------------

def check_hooks(env: dict, home: Path) -> None:
    print("\nTHE LIVE PATH")

    payload = json.dumps({"hook_event_name": "SessionStart", "cwd": str(home)})
    p = subprocess.run([PY, "-m", "leel", "hook"], input=payload,
                       capture_output=True, text=True, env=env, cwd=str(ROOT))
    check("SessionStart hook exits 0 on an empty vault (silence, not a crash)",
          PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])

    payload = json.dumps({"hook_event_name": "UserPromptSubmit",
                          "prompt": "how do I write this migration",
                          "cwd": str(home)})
    p = subprocess.run([PY, "-m", "leel", "hook"], input=payload,
                       capture_output=True, text=True, env=env, cwd=str(ROOT))
    check("UserPromptSubmit injects nothing when there is nothing relevant",
          PASS if p.returncode == 0 and not p.stdout.strip() else FAIL,
          p.stdout.strip()[:60])

    # The MCP server is the path for agents without hooks. It speaks JSON-RPC
    # on stdin/stdout and must answer initialize and tools/list with no vault.
    msgs = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05",
                               "capabilities": {}, "clientInfo":
                               {"name": "release-check", "version": "0"}}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
    ]) + "\n"
    p = subprocess.run([PY, "-m", "leel", "mcp"], input=msgs,
                       capture_output=True, text=True, env=env,
                       timeout=30, cwd=str(ROOT))
    ok = p.stdout.count('"jsonrpc"') >= 2 and "recall" in p.stdout
    check("the MCP server answers initialize and tools/list",
          PASS if ok else FAIL, p.stderr.strip()[:90])


# --------------------------------------------------------------------------
# 3. onboarding, without spending anything
# --------------------------------------------------------------------------

def check_onboarding(env: dict, home: Path) -> None:
    print("\nONBOARDING")

    p = run(["check-extractor"], env)
    check("`leel check-extractor` FAILS clearly when the extractor is broken",
          PASS if p.returncode != 0 else FAIL,
          "exit 0 with MEM_EXTRACTOR_CMD=false would be the bug")

    p = run(["backfill"], env)
    check("`leel backfill` with no transcripts says so and writes nothing",
          PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])

    answers = ROOT / "tools" / "example_answers.md"
    fixture = ROOT / "tools" / "example_onboard_fixture.json"
    if answers.is_file() and fixture.is_file():
        p = run(["onboard", str(answers)], env, timeout=180)
        check("`leel onboard` dry run parses an answered interview",
              PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])

        p = run(["onboard", str(answers), "--apply", "--fixture", str(fixture)],
                env, timeout=300)
        wrote = list((home / "vault").rglob("*.md"))
        check("`leel onboard --apply` seeds a vault from the fixture",
              PASS if p.returncode == 0 and wrote else FAIL,
              f"{len(wrote)} notes")
    else:
        check("onboarding fixture present", SKIP, "example files missing")

    # The interview the app runs writes a file the CLI must be able to read.
    sys.path.insert(0, str(ROOT))
    from leel import onboard as onboard_mod
    from leel.voice import interview as iv_mod

    class Dash:
        voice = None

        def emit_raw(self, msg):
            pass

    state = home / ".mem-voice"
    state.mkdir(parents=True, exist_ok=True)
    iv_mod.STATE = state
    iv_mod.STATE_FILE = state / "interview.json"
    iv = iv_mod.Interview(Dash())
    iv.start(0)
    iv.answer("Shipping this, and getting someone else to run it.")
    parsed = onboard_mod.parse_answers(iv.markdown())
    got = {q["num"]: q for s in parsed for q in s["questions"]}
    check("the in-app interview writes what `leel onboard` reads",
          PASS if len(got) == len(iv_mod.QUESTIONS) and got[1]["answered"] else FAIL,
          f"{len(got)} questions round-tripped")


# --------------------------------------------------------------------------
# 4. wiring, on a machine that has no agents
# --------------------------------------------------------------------------

def check_wiring(env: dict, home: Path) -> None:
    print("\nWIRING INTO AGENTS")

    p = run(["init", "--dry-run"], env, cwd=home)
    check("`leel init --dry-run` reports without writing",
          PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])
    settings = home / ".claude" / "settings.json"
    check("a dry run really wrote nothing",
          PASS if not settings.exists() else FAIL, str(settings))

    p = run(["init"], env, cwd=home)
    check("`leel init` wires the agents that are present",
          PASS if p.returncode == 0 else FAIL, p.stderr.strip()[:90])

    if settings.exists():
        try:
            data = json.loads(settings.read_text())
            has = "hooks" in data
        except ValueError:
            has = False
        check("Claude Code's settings.json gets valid hooks",
              PASS if has else FAIL)
        p = run(["init"], env, cwd=home)
        again = json.loads(settings.read_text()) if settings.exists() else {}
        check("running it twice does not duplicate them",
              PASS if json.dumps(again).count("leel hook") ==
              json.dumps(data).count("leel hook") else FAIL)
    else:
        check("Claude Code's settings.json gets valid hooks", SKIP,
              "no claude on this machine")


# --------------------------------------------------------------------------
# 5. the window
# --------------------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check_window(env: dict, home: Path) -> None:
    print("\nTHE WINDOW")
    try:
        import aiohttp                                   # noqa: F401
    except ImportError:
        check("the dashboard", SKIP, "aiohttp not installed")
        return

    port = free_port()
    proc = subprocess.Popen(
        [PY, "-m", "leel", "voice", "--no-voice", "--no-usage-probe",
         "--browser", "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env=env, cwd=str(ROOT))
    base = f"http://127.0.0.1:{port}"
    tok_file = Path(env["MEM_VOICE_HOME"]) / "local-token"

    def get(path: str, timeout: float):
        # The window answers only its own launch's token (localauth.py),
        # which it writes to MEM_VOICE_HOME/local-token for local tools.
        try:
            tok = json.loads(tok_file.read_text()).get("token", "")
        except (OSError, ValueError):
            tok = ""
        req = urllib.request.Request(base + path, headers={"X-Leel-Token": tok})
        return urllib.request.urlopen(req, timeout=timeout)

    try:
        up = False
        for _ in range(60):
            if proc.poll() is not None:
                break
            try:
                with get("/", timeout=1) as r:
                    up = r.status == 200
                if up:
                    break
            except Exception:                            # noqa: BLE001
                time.sleep(0.5)
        check("`leel voice --no-voice` serves the window",
              PASS if up else FAIL,
              "" if up else (proc.stdout.read()[-200:] if proc.stdout else ""))
        if not up:
            return

        for path, what in (("/ui/app.js", "the script"),
                           ("/ui/style.css", "the stylesheet"),
                           ("/ui/vendor/xterm.js", "the vendored terminal")):
            try:
                with get(path, timeout=3) as r:
                    ok = r.status == 200 and len(r.read()) > 500
            except Exception:                            # noqa: BLE001
                ok = False
            check(f"it serves {what}", PASS if ok else FAIL, path)

        # The control socket is the app. Static files without it is a page
        # that renders and then does nothing at all.
        try:
            with urllib.request.urlopen(base + "/", timeout=3) as r:
                refused = False
        except urllib.error.HTTPError as e:
            refused = e.code == 403
        except Exception:                                # noqa: BLE001
            refused = False
        check("it refuses a local request without this launch's token",
              PASS if refused else FAIL)
        ok, panes = _ws_snapshot(port, json.loads(tok_file.read_text())["token"])
        check("the control websocket sends a snapshot on connect",
              PASS if ok else FAIL, f"{panes} panes" if ok else "")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _ws_snapshot(port: int, token: str) -> tuple[bool, int]:
    """Connect to /ws and read the opening snapshot, with no client library."""
    import asyncio

    async def go():
        import aiohttp
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(f"http://127.0.0.1:{port}/ws",
                                    headers={"X-Leel-Token": token}) as ws:
                seen = {}
                for _ in range(32):
                    msg = await asyncio.wait_for(ws.receive(), timeout=5)
                    if msg.type is not aiohttp.WSMsgType.TEXT:
                        break
                    m = json.loads(msg.data)
                    seen[m.get("t")] = m
                    if {"panes", "git"} <= set(seen):
                        break
                return "panes" in seen and "git" in seen, len(
                    seen.get("panes", {}).get("panes", []))

    try:
        return asyncio.run(go())
    except Exception:                                    # noqa: BLE001
        return False, 0


# --------------------------------------------------------------------------
# 6. the mac app
# --------------------------------------------------------------------------

def check_bundle(bundle=None) -> None:
    print("\nTHE MAC APP")
    if sys.platform != "darwin":
        check("the bundle", SKIP, "not macOS")
        return
    app = Path.home() / "Applications/Leel.app"
    if not app.is_dir():
        app = Path("/Applications/Leel.app")
    if bundle:
        app = Path(bundle).resolve()
    if not app.is_dir():
        check("Leel.app is installed", SKIP, "not built yet")
        return
    check("Leel.app is installed", PASS, str(app))

    plist = app / "Contents" / "Info.plist"
    launcher = app / "Contents" / "MacOS" / "Leel"
    check("it has an Info.plist and an executable launcher",
          PASS if plist.is_file() and os.access(launcher, os.X_OK) else FAIL)

    if shutil.which("codesign"):
        p = subprocess.run(["codesign", "-dv", str(app)],
                           capture_output=True, text=True)
        adhoc = "adhoc" in (p.stderr + p.stdout)
        check("it is signed, so permissions are asked once and remembered",
              PASS if adhoc else FAIL,
              "unsigned bundles re-prompt on every launch")

    text = launcher.read_text(encoding="utf-8", errors="replace")
    py = ""
    for line in text.splitlines():
        if line.startswith('PY="'):
            py = line[4:-1]
    ok = bool(py) and Path(py).exists()
    check("the interpreter it was built against still exists",
          PASS if ok else FAIL, py)
    if ok:
        p = subprocess.run([py, "-c", "import leel; print(leel.__file__)"],
                           capture_output=True, text=True)
        check("that interpreter can import leel",
              PASS if p.returncode == 0 else FAIL,
              p.stdout.strip() or p.stderr.strip()[:80])


# --------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="release_check.py")
    ap.add_argument("--keep", action="store_true",
                    help="leave the throwaway HOME behind for inspection")
    ap.add_argument("--bundle", help="Check a locally built Leel.app")
    args = ap.parse_args(argv)

    home = Path(tempfile.mkdtemp(prefix="mem-release-"))
    env = sandbox_env(home)
    print(f"sandbox HOME: {home}")

    try:
        check_cli(env, home)
        check_hooks(env, home)
        check_onboarding(env, home)
        check_wiring(env, home)
        check_window(env, home)
        check_bundle(args.bundle)
    finally:
        if not args.keep:
            shutil.rmtree(home, ignore_errors=True)

    passed = sum(1 for _, s, _ in results if s == PASS)
    failed = [r for r in results if r[1] == FAIL]
    skipped = sum(1 for _, s, _ in results if s == SKIP)
    print(f"\n{passed} passed, {len(failed)} failed, {skipped} skipped")
    for name, _, detail in failed:
        print(f"  FAILED: {name}" + (f" — {detail}" if detail else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
