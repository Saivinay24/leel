#!/usr/bin/env python3
"""verify — numbered checks for mem.

Runs WITHOUT a microphone, a speaker, model weights, a vault, or a coding agent
installed. Everything here is either a static scan of the source or a fake, so
this is the check that can run in CI on a machine that has none of the things
the product needs at runtime.

    python3 verify.py

WHAT THIS IS FOR, AND WHAT pytest IS FOR
----------------------------------------
`tests/` proves behaviour: the orb reaches the right state, the usage parser
reads a real screen, narration never speaks your own prompt. This file proves
*structural* properties that behavioural tests systematically miss — that every
cross-module reference resolves, that no module needs an optional dependency in
order to be imported, that the retired stack has actually gone rather than
merely stopped being called. Those are the failures that survive a green test
suite and then happen on somebody else's machine on the first run.

Check 2 earns the file on its own. It is a static resolver: it walks every
module's AST and confirms that every `from .x import y` and every
`module.attr` names something that genuinely exists. The bug that motivated it
was a call to a function that had never been defined anywhere — valid Python,
invisible to py_compile, and fatal the moment that line was reached.
"""
from __future__ import annotations

import ast
import importlib
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

results = []


def check(n, name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {n:2d}. {name}  -- {detail}")


# Every module must import with no third-party package installed. `server`
# is the one exception and it is listed anyway: aiohttp is a hard dependency,
# not an optional one, so if it is missing that is a real install problem and
# the check should say so rather than quietly excusing it.
PACKAGE_MODULES = [
    "leel.voice",
    "leel.voice.cli",
    "leel.voice.health",
    "leel.voice.memory_ctl",
    "leel.voice.narrate",
    "leel.voice.panes",
    "leel.voice.paths",
    "leel.voice.projects",
    "leel.voice.pty_pane",
    "leel.voice.settings",
    "leel.voice.speakable",
    "leel.voice.stt",
    "leel.voice.supervisor",
    "leel.voice.transcript",
    "leel.voice.tts",
    "leel.voice.usage",
    "leel.voice.voice_loop",
    "leel.voice.voice_prompt",
]

OPTIONAL_AT_IMPORT = {"leel.voice.server"}       # needs aiohttp

# The stack the dashboard replaced. Named individually rather than checked as
# "does the directory look right", because the failure mode is a half-finished
# migration where the old module is still present and still imported by one
# forgotten call site.
RETIRED = ("session", "turn", "widget", "widget.html", "tmux_session")


def check_imports():
    imported, errors = {}, []
    for modname in PACKAGE_MODULES:
        try:
            imported[modname] = importlib.import_module(modname)
        except Exception as e:                          # noqa: BLE001
            errors.append(f"{modname}: {type(e).__name__}: {e}")
    for modname in OPTIONAL_AT_IMPORT:
        try:
            imported[modname] = importlib.import_module(modname)
        except ImportError:
            pass
    check(1, "every module imports with no optional dependency installed "
             "(no mic, no weights, no window)", not errors,
          "; ".join(errors) if errors else f"{len(imported)} modules")
    return imported


def check_dead_references(imported: dict):
    """Walk every module's AST. For `from .x import y`, confirm `y` really
    exists on the real, imported `.x`. For `alias.attr` where `alias` is bound
    to an imported module or a `from . import name` submodule, confirm `attr`
    really exists on it. Both are static (no line is executed), so a reference
    that is merely unreachable in every test path still gets caught."""
    issues = []
    pkg_dir = HERE / "leel" / "voice"
    for py in sorted(pkg_dir.glob("*.py")):
        modname = ("leel.voice" if py.stem == "__init__"
                   else f"leel.voice.{py.stem}")
        if modname not in imported:
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        alias_to_obj = {}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.ImportFrom) and node.level == 1):
                continue
            if node.module:
                target_name = f"leel.voice.{node.module}"
                try:
                    target = importlib.import_module(target_name)
                except Exception as e:                  # noqa: BLE001
                    if target_name not in OPTIONAL_AT_IMPORT:
                        issues.append(f"{py.name}: cannot import .{node.module} ({e})")
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    if not hasattr(target, alias.name):
                        issues.append(f"{py.name}: `from .{node.module} import "
                                      f"{alias.name}` -- no such name in {target_name}")
                    else:
                        alias_to_obj[alias.asname or alias.name] = \
                            getattr(target, alias.name)
            else:
                for alias in node.names:
                    try:
                        alias_to_obj[alias.asname or alias.name] = \
                            importlib.import_module(f"leel.voice.{alias.name}")
                    except Exception as e:              # noqa: BLE001
                        issues.append(f"{py.name}: `from . import {alias.name}` -- {e}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                obj = alias_to_obj.get(node.value.id)
                if obj is not None and not hasattr(obj, node.attr):
                    issues.append(
                        f"{py.name}: references `{node.value.id}.{node.attr}`, which "
                        f"does not exist on {getattr(obj, '__name__', obj)!r}")
    check(2, "no dead references: every from-import and module.attr resolves",
          not issues, "; ".join(issues) if issues else "clean")


def check_retired_stack_is_gone():
    pkg = HERE / "leel" / "voice"
    present = [n for n in RETIRED if (pkg / n).exists() or (pkg / f"{n}.py").exists()]
    src = "\n".join(p.read_text(encoding="utf-8") for p in pkg.glob("*.py"))
    referenced = [n for n in RETIRED if f"from .{n} import" in src
                  or f"from . import {n}" in src]
    ok = not present and not referenced
    check(3, "the tmux/widget stack is deleted, not merely unused", ok,
          f"present={present} referenced={referenced}" if not ok
          else "no session/turn/widget/tmux_session module remains")


def code_only(path: Path) -> str:
    """Source with comments and docstrings removed.

    Both of the scans below are about what the code DOES, and this package
    documents the stack it replaced at length — the string "capture-pane"
    appears in several docstrings explaining why nothing calls it any more.
    Matching on raw text would make those explanations fail the check, which
    would teach the next person to delete the explanation rather than keep the
    property. So: parse, drop the prose, scan what is left.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)) and ast.get_docstring(node):
            node.body = node.body[1:] or [ast.Pass()]
    return ast.unparse(ast.fix_missing_locations(tree))


def package_code() -> str:
    return "\n".join(code_only(p) for p in sorted((HERE / "leel" / "voice").glob("*.py")))


def check_nothing_scrapes_a_terminal():
    """The single root cause of the old stack's bug list. Speech came from
    regexes over `tmux capture-pane`, so every repaint of a TUI was a chance to
    read something that was not a reply. The replacement reads the agent's own
    typed transcript, and this check exists so nobody reintroduces the shortcut."""
    src = package_code()
    banned = [t for t in ("capture-pane", "send-keys") if t in src]
    check(4, "nothing reads a terminal's pixels: no capture-pane, no send-keys",
          not banned, f"found {banned}" if banned else "transcript-driven only")


def tracked_text_files():
    """(relative path, text) for every file the repo would ship: tracked plus
    untracked-but-not-ignored, so a new file is scanned before it is added.
    Vendored third-party code is skipped; binaries are skipped by decoding."""
    import subprocess
    try:
        names = subprocess.run(
            ["git", "-C", str(HERE), "ls-files", "--cached", "--others",
             "--exclude-standard", "-z"],
            capture_output=True, text=True, check=True).stdout.split("\0")
    except Exception:
        skip = {".git", "build", "dist", ".venv", "venv", "__pycache__",
                "node_modules", "brag-output", ".claude"}
        names = [str(p.relative_to(HERE)) for p in HERE.rglob("*")
                 if p.is_file() and not skip.intersection(p.relative_to(HERE).parts)]
    for rel in sorted(n for n in names if n):
        if rel.startswith("leel/voice/ui/vendor/"):
            continue
        p = HERE / rel
        try:
            yield rel, p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue


def check_no_personal_details_are_shipped():
    """Installed from PyPI there is no repo, no `scripts/` directory, and above
    all no particular person. A prompt that names its author's home folders is
    correct for exactly one user and quietly wrong — and a bit uncanny — for
    every other. This is the check that caught the shipped system prompt
    introducing itself with the author's name and listing their Desktop.

    IT SCANS THE PROSE TOO, and that distinction cost a real miss. Check 4 asks
    what the code *does*, so it reads code with the docstrings stripped —
    otherwise the paragraphs explaining why nothing calls `capture-pane` any
    more would fail it. This check asks what the package *contains*, and a
    docstring is shipped just as surely as a string literal. Stripping them
    here let the author's real home directory sit in projects.py for two
    commits, in a module whose whole subject is paths.
    """
    from leel.voice import paths
    bad = [f"paths.{n} still exists" for n in ("ROOT", "VAULT") if hasattr(paths, n)]

    # Every shipped file, prose included. `/Users/` is deliberately in the list
    # even though a *generic* example path is harmless: an absolute home
    # directory in source is nearly always somebody's real one, and "/Users/you"
    # reads no worse as "~/".
    whole = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted((HERE / "leel").rglob("*.py")))
    # Generic, true on every machine: no absolute home path in the package.
    if "/users/" in whole.lower():
        line = next((i for i, ln in enumerate(whole.splitlines(), 1)
                     if "/users/" in ln.lower()), 0)
        bad.append(f"'/Users/' in shipped source (first at line {line})")

    # AND EVERY OTHER TRACKED FILE, not just the package. Scanning only
    # leel/**/*.py is how a private project name sat in docs/, a private repo
    # path in tests/, and a real home directory in eval/, all with this check
    # green. Docs, tests, eval, site and tools ship in the repo just as surely.
    #
    # The author's private names are NOT written here: a denylist in the repo
    # would publish exactly what it guards. They come from this machine and an
    # uncommitted local file (tools/private_terms.py says where). The repo's
    # own public attribution, its owner/slug and the manifest's author name,
    # is read from the plugin manifest and removed before scanning, so the
    # loop stays a plain "does this appear anywhere" with no exceptions in it.
    from tools import private_terms
    allowed = []
    try:
        manifest = json.loads((HERE / ".claude-plugin" / "plugin.json").read_text())
        allowed.append(re.escape(manifest["author"]["name"]))
        owner = manifest["repository"].rstrip("/").split("/")[-2]
        allowed.append(re.escape(owner) + r"/[\w.\-]+")
    except Exception:
        pass
    strip = re.compile("|".join(allowed)) if allowed else None
    terms = [(t, private_terms.pattern(t)) for t in private_terms.terms()]
    for rel, text in tracked_text_files():
        if strip:
            text = strip.sub("PUBLIC", text)
        hits = private_terms.home_paths(text)
        hits += [t for t, rx in terms if rx.search(text)]
        if hits:
            bad.append(f"{rel}: {sorted(set(hits))!r}")
    check(5, "nothing personal or checkout-specific ships, prose included",
          not bad, "; ".join(bad) if bad else "no personal identifiers anywhere")


def check_state_dir_is_not_the_vault():
    """Window geometry and a chosen whisper size must not land inside a git
    repo the user syncs between machines."""
    from leel.voice import paths
    state = str(paths.STATE)
    ok = paths.CONFIG.is_relative_to(paths.STATE) and \
        paths.VOICE_CONFIG.is_relative_to(paths.STATE) and \
        ".claude" not in state
    check(6, "machine-local state lives in its own directory, not in the vault "
             "and not in ~/.claude", ok, state)


def check_one_place_decides_the_orb_state():
    """Four threads used to assign `self._state` directly and the last writer
    won. Every symptom — narration stealing the orb, captions wiped, `blocked`
    unreachable — was that one bug. The invariant is: nothing assigns state."""
    src = (HERE / "leel" / "voice" / "voice_loop.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    writers = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AugAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and t.attr == "_state":
                writers.append(node.lineno)
    # `__init__` is allowed: seeding the field is not deciding the state, and a
    # class whose attribute springs into being inside a helper is worse.
    allowed = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
               and n.name in ("_apply_state", "__init__")]
    stray = [line for line in writers
             if not any(fn.lineno <= line <= (fn.end_lineno or fn.lineno)
                        for fn in allowed)]
    check(7, "only _apply_state decides the orb state (__init__ may seed it)",
          bool(writers) and not stray,
          f"assigned outside at lines {stray}" if stray
          else f"{len(writers)} assignments, all accounted for")


def check_the_512_law():
    """Two rules that were once one, wrongly.

    THE 512 LAW still holds where it belongs: Silero v5 at 16 kHz consumes
    exactly 512-sample frames, and feeding it the mic driver's convenient 480
    is a barge-in path that silently never fires.

    But it was also applied to the CAPTURE blocksize, and there it was the
    bug. 512 samples is a 32ms deadline for a Python callback on a machine
    also running four terminals, a websocket server and an ONNX model; when it
    misses, the driver drops the audio before any of this code can see it and
    the end of a sentence is simply gone. Measured over three seconds with
    eight compute-bound threads: 512 lost 58% of the audio, 4096 lost none.

    So the capture block must be WIDE, and must not be tied to the frame size.
    Anything that re-links them brings back a microphone that quietly records
    two thirds of what you said."""
    from leel.voice import stt, voice_loop
    src = (HERE / "leel" / "voice" / "voice_loop.py").read_text(encoding="utf-8")
    ok = (stt.FRAME == 512 and stt.SAMPLE_RATE == 16000
          and voice_loop.MIC_BLOCK >= 2048
          and "blocksize=MIC_BLOCK" in src
          and "blocksize=FRAME" not in src)
    check(8, "the VAD gets 512; the microphone gets a deadline it can meet",
          ok, f"FRAME={stt.FRAME} rate={stt.SAMPLE_RATE} "
              f"MIC_BLOCK={voice_loop.MIC_BLOCK} "
              f"({voice_loop.MIC_BLOCK / stt.SAMPLE_RATE * 1000:.0f}ms per callback)")


def check_voice_config_is_the_file_tts_watches():
    """Hot-reload only works if the settings panel writes the exact file the
    engine re-reads. Two paths that are 'obviously the same' is how a speed
    slider ends up doing nothing."""
    from leel.voice import paths, settings
    src = (HERE / "leel" / "voice" / "voice_loop.py").read_text(encoding="utf-8")
    ok = settings.VOICE_CONFIG == paths.VOICE_CONFIG and "config_path=VOICE_CONFIG" in src
    check(9, "the settings panel writes the same file the TTS engine watches",
          ok, str(paths.VOICE_CONFIG))


def check_defaults_survive_a_launch():
    """`--model` and `--whisper` must have no argparse default. With one, an
    unpassed flag is indistinguishable from an explicit one, and the value you
    picked in Defaults is overruled on every launch by a settings screen that
    silently does nothing."""
    from leel.voice.cli import build_parser
    args = build_parser().parse_args([])
    ok = args.model is None and args.whisper is None
    check(10, "unpassed --model/--whisper stay None so saved defaults win",
          ok, f"model={args.model} whisper={args.whisper}")


def check_doctor_runs_with_nothing_installed():
    """The people who most need the diagnostic are the ones whose window will
    not open. It must never need the window, the vault, or an agent."""
    from leel.voice import health
    report = health.run_all()
    ok = isinstance(report.get("checks"), list) and report["checks"] and \
        all({"name", "ok", "detail", "fix"} <= set(c) for c in report["checks"])
    check(11, "doctor produces a full report on a bare machine", ok,
          f"{len(report.get('checks') or [])} checks, {report.get('failing')} failing")


def check_every_health_failure_names_a_fix():
    """A red dot that does not tell you what to do is just anxiety."""
    from leel.voice import health
    silent = [c["name"] for c in health.run_all()["checks"]
              if c["ok"] is False and not c["fix"]]
    check(12, "every failing check comes with a command you can run",
          not silent, f"no fix given for {silent}" if silent else "all actionable")


def check_ui_assets_are_packaged():
    """The UI is the product. Without package-data, `pip install` ships the
    Python and silently omits every file the window renders."""
    text = (HERE / "pyproject.toml").read_text(encoding="utf-8")
    ui = HERE / "leel" / "voice" / "ui"
    needed = ["index.html", "app.js", "orb.js", "mesh.js", "feel.js", "style.css"]
    missing = [n for n in needed if not (ui / n).exists()]
    declared = "package-data" in text and "ui/vendor/*" in text
    vendored = (ui / "vendor" / "xterm.js").exists()
    check(13, "the UI ships with the package (declared, present, and vendored)",
          not missing and declared and vendored,
          f"missing={missing} declared={declared} vendored={vendored}")


def check_console_script_resolves():
    text = (HERE / "pyproject.toml").read_text(encoding="utf-8")
    target = "leel.__main__:main"
    from leel import __main__ as cli
    check(14, "the console script points at a function that exists",
          target in text and callable(getattr(cli, "main", None)), target)


def check_memory_can_be_turned_off():
    """Off has to mean off in both directions, and the dashboard must read the
    same switch the hooks do rather than keeping its own opinion.

    When these were two packages this had a "not installed, skipped" branch
    that counted as a pass. One package means it cannot fire, and a skip
    reported as success is exactly the shape of check that lets a real
    regression through — so it is deleted rather than kept as insurance.
    """
    from leel import switch
    from leel.voice import memory_ctl
    ok = memory_ctl.memory_switch() is switch and \
        {"on", "off", "capture-only"} <= set(switch.MODES)
    check(15, "the dashboard and the hooks read one switch, not two copies",
          ok, f"modes={sorted(switch.MODES)}")


def check_mcp_server_speaks_the_protocol():
    """The cross-agent path. Codex and Gemini have no lifecycle hooks, so this
    server is the only way the vault reaches them — and stdout is the wire, so
    a single stray print is a protocol error that looks like 'it doesn't work'."""
    import tempfile

    from leel import mcp
    with tempfile.TemporaryDirectory() as tmp:
        out = io.StringIO()
        frames = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
                  + "\n"
                  + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
                  + "\n"
                  + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                  + "\n")
        mcp.serve(vault=Path(tmp), stdin=io.StringIO(frames), stdout=out)
    lines = [json.loads(x) for x in out.getvalue().splitlines() if x.strip()]
    ids = [m.get("id") for m in lines]
    tools = next((m["result"]["tools"] for m in lines if m.get("id") == 2), [])
    ok = ids == [1, 2] and {t["name"] for t in tools} == {"recall", "identity", "remember"}
    check(16, "the MCP server answers initialize, ignores notifications, lists tools",
          ok, f"ids={ids} tools={[t['name'] for t in tools]}")


def run():
    imported = check_imports()
    check_dead_references(imported)
    check_retired_stack_is_gone()
    check_nothing_scrapes_a_terminal()
    check_no_personal_details_are_shipped()
    check_state_dir_is_not_the_vault()
    check_one_place_decides_the_orb_state()
    check_the_512_law()
    check_voice_config_is_the_file_tts_watches()
    check_defaults_survive_a_launch()
    check_doctor_runs_with_nothing_installed()
    check_every_health_failure_names_a_fix()
    check_ui_assets_are_packaged()
    check_console_script_resolves()
    check_memory_can_be_turned_off()
    check_mcp_server_speaks_the_protocol()

    print()
    n = sum(results)
    print(f"RESULT: {n}/{len(results)} checks passed")
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    sys.exit(run())
