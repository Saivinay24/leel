"""
health — the things that fail quietly.

This section exists because of what building the dashboard turned up. On this
machine, all at once and with no visible symptom: the memory consolidation job
was not loaded in launchd, its headless token had expired so every extraction
returned nothing, and an MCP server was sitting unauthenticated. The vault
looked healthy. Nothing was wrong on screen. It simply had not learned anything
in six days.

That is the failure mode this project already takes seriously elsewhere —
`verify_memory.py` exists so the graph cannot be quietly unsound, and the
consolidation reject gate exists so junk cannot quietly get in. This is the same
idea pointed at the machine around it.

Every check returns a fix you can actually run, because a red dot that does not
tell you what to do is just anxiety.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time

from .paths import CLAUDE_HOME, CONSOLIDATE_LOG, vault

TIMEOUT = 6


def _sh(args: list[str], timeout: int = TIMEOUT) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def _check(name: str, ok: bool | None, detail: str, fix: str = "",
           level: str = "warn", optional: bool = False) -> dict:
    """level: 'warn' is amber and 'bad' is red; ok=None means "couldn't tell".
    optional: not set up, which is a choice and not a fault."""
    return {"name": name, "ok": ok, "detail": detail, "fix": fix, "level": level,
            "optional": optional}


def _other_agent() -> bool:
    return any(shutil.which(b) for b in ("opencode", "codex", "gemini", "cursor-agent"))


def check_claude() -> dict:
    if not shutil.which("claude"):
        if _other_agent():
            return _check("Claude Code", None, "not installed. Leel can use your other agent",
                          "Only if you want Claude: install it, or add it to PATH.", optional=True)
        return _check("Claude Code", False, "not on PATH",
                      "Install it, or add it to PATH.", "bad")
    code, out = _sh(["claude", "--version"])
    ver = out.strip().split()[0] if out.strip() else "?"
    return _check("Claude Code", code == 0, ver or "unknown")


def check_mem() -> dict:
    """The library this whole dashboard is a face for. Its absence is the one
    failure that makes every check below meaningless, so it is checked first
    and says plainly how to fix itself."""
    try:
        import leel                                 # noqa: F401
    except ImportError:
        return _check("Leel", False, "not installed",
                      "pip install leel", "bad")
    return _check("Leel", True, f"vault at {vault()}")


def check_scheduler() -> dict:
    """Whether anything is going to fold sessions into memory on its own.

    There is no launchd plist any more — the dashboard runs the pass itself
    while it is open (see memory_ctl). So the honest question is not "is a job
    installed" but "is the interval set to something other than never".
    """
    from leel import autopass
    from .memory_ctl import cadence_seconds, load_config
    cfg = load_config()
    window = bool(cfg.get("autoConsolidate")) and cadence_seconds() > 0
    background = autopass.interval_seconds() > 0
    if not window and not background:
        return _check("Memory schedule", False, "nothing scheduled",
                      "leel autopass every 2h   (or pick an interval in Memory)")
    bits = []
    if background:
        bits.append(f"every {autopass.human(autopass.interval_seconds())} from session start")
    if window:
        bits.append(f"every {cfg.get('cadence')} while this window is open")
    return _check("Memory schedule", True, "; ".join(bits))


def _pass_problem(*names: str) -> dict | None:
    """The first matching problem from the shared consolidation status
    (leel.autopass.problems), the same list `leel status` prints."""
    from leel import autopass
    for p in autopass.problems(vault()):
        if p["name"] in names:
            return p
    return None


def check_pass_loop() -> dict:
    """Is anything actually folding captures in? Reads the status every
    consolidation writes (background pass, window, cron, by hand), so a plugin
    user who never opens the window is covered too."""
    from leel import autopass
    p = _pass_problem("consolidation stalled", "auto consolidation off", "pass died",
                      "index/maintain failed")
    if p:
        return _check("Consolidation", False, p["detail"], p["fix"], p["level"])
    st = autopass.load_status(vault())
    last = st.get("last_success")
    every = autopass.human(autopass.interval_seconds())
    if last:
        return _check("Consolidation", True,
                      f"last good pass {autopass.iso(last)}; auto every {every}")
    return _check("Consolidation", True, f"no pass yet; auto every {every} "
                                         "from the next session start")


def check_pass_failures() -> dict:
    p = _pass_problem("failed sources")
    if p:
        return _check("Last pass", False, p["detail"], p["fix"], p["level"])
    return _check("Last pass", True, "no failed sources")


def check_extractor() -> dict:
    """Consolidation shells out to a model to extract candidate facts. When
    that call fails, mem logs 'extractor returned no JSON' — which reads
    like a parsing bug and is actually auth. Distinguishing the two is the
    whole reason this check exists.

    The cheap version is used deliberately: reading the last pass out of the
    log costs nothing, where actually invoking the extractor costs a model
    call every time somebody opens the Health tab.
    """
    # The recorded outcome of the last pass comes first: every consolidation
    # writes it, including the background one the window never sees.
    p = _pass_problem("extractor broken", "pass crashed")
    if p:
        return _check("Extractor", False, p["detail"], p["fix"], "bad")
    from leel import autopass
    last = autopass.load_status(vault()).get("last") or {}
    if last:
        return _check("Extractor", True,
                      f"last pass: {last.get('kept', 0)} facts kept, "
                      f"{len(last.get('failed_sources') or [])} failed sources")
    try:
        with CONSOLIDATE_LOG.open("rb") as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - 60_000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return _check("Extractor", None, "no pass has run yet",
                      "leel check-extractor")
    from .memory_ctl import START_MARKER
    start = tail.rfind(START_MARKER)
    block = tail[start:] if start >= 0 else tail
    failed = block.count("! extractor")
    wrote = block.count("wrote:")
    if failed and not wrote:
        return _check("Extractor", False,
                      f"last pass: {failed} failures, 0 facts written",
                      "Nothing could be distilled. Diagnose it with "
                      "`leel check-extractor`.", "bad")
    if failed:
        return _check("Extractor", True,
                      f"last pass: {wrote} facts written, {failed} failures")
    return _check("Extractor", True, f"last pass: {wrote} facts written")


def check_vault() -> dict:
    idx = vault() / "index.json"
    try:
        data = json.loads(idx.read_text())
    except (OSError, ValueError):
        if not idx.exists():
            # A new install has no notes to index yet. That is not a fault.
            return _check("Memory graph", True, "no notes yet; it builds as you use Leel")
        return _check("Memory graph", None, "index.json not readable",
                      "leel index")
    dangling = len(data.get("dangling") or [])
    nodes = len(data.get("nodes") or [])
    edges = len(data.get("edges") or [])
    if dangling:
        return _check("Memory graph", False,
                      f"{dangling} broken links across {nodes} notes",
                      "leel maintain --apply", "bad")
    return _check("Memory graph", True, f"{nodes} nodes, {edges} links, sound")


def check_backlog() -> dict:
    """Captured but not distilled. A little is normal; a lot means the pass has
    stopped running and the clone is not learning."""
    from .memory_ctl import vault_stats
    pending = vault_stats()["pending"]
    if pending > 50:
        return _check("Memory backlog", False,
                      f"{pending} sessions captured but never distilled",
                      "Clear the schedule and extractor checks above, then "
                      "press Consolidate now.")
    if pending:
        return _check("Memory backlog", True, f"{pending} waiting for the next pass")
    return _check("Memory backlog", True, "nothing waiting")


def check_mcp() -> dict:
    cache = CLAUDE_HOME / "mcp-needs-auth-cache.json"
    try:
        data = json.loads(cache.read_text())
    except (OSError, ValueError):
        return _check("MCP servers", True, "none needing attention")
    names = list(data) if isinstance(data, dict) else list(data or [])
    if names:
        return _check("MCP servers", False,
                      f"{len(names)} need authentication: {', '.join(map(str, names[:3]))}",
                      "Run /mcp inside any session to authenticate.")
    return _check("MCP servers", True, "all authenticated")


def check_daemon() -> dict:
    code, out = _sh(["claude", "daemon", "status"])
    if code != 0:
        return _check("Session daemon", None, "not running",
                      "Starts on its own with the first background session.")
    first = next((l for l in out.splitlines() if l.strip()), "running")
    return _check("Session daemon", True, first.strip()[:70])


VOICE_EXTRA_FIX = 'pip install "leel[voice]" for push-to-talk; typing works without it.'


def voice_extra_installed() -> bool:
    """Is the `voice` extra here at all? Found, not imported: importing
    onnxruntime costs a second and doctor should stay instant."""
    import importlib.util
    return all(importlib.util.find_spec(m) is not None
               for m in ("sounddevice", "onnxruntime"))


def check_mic() -> dict:
    """Whether an input device exists at all. macOS only reveals a permission
    problem as a stream of silence, which the voice loop reports separately."""
    if not voice_extra_installed():
        # `leel[window]` is a supported install, not a broken one. It used to
        # print "unavailable (ModuleNotFoundError)", which names a Python
        # exception instead of the choice the person made at install time.
        return _check("Microphone", None, "voice extra not installed", VOICE_EXTRA_FIX)
    try:
        import sounddevice as sd
        ins = [d for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]
        if not ins:
            return _check("Microphone", False, "no input device",
                          "Connect a microphone.", "bad")
        default = sd.query_devices(kind="input")
        return _check("Microphone", True, str(default.get("name", "default"))[:50])
    except Exception as e:                              # noqa: BLE001
        return _check("Microphone", None, f"unavailable ({type(e).__name__})")


def check_voice_models() -> dict:
    """Whether the speech weights are actually on this machine.

    This is the check whose absence made a broken install look like a working
    one. Without these files the microphone is live, the orb is drawn, and
    nothing happens when you hold the space bar -- because the failure is a
    file that is not there, raised inside the first utterance, where nobody
    sees it. Saying so in the Health tab, by name, with a button, is the
    difference between "the voice is broken" and "it needs 325 MB".
    """
    from . import models
    st = models.status()
    if st["ready"]:
        return _check("Speech models", True, "all four present")
    gone = [i["name"] for i in st["items"] if not i["present"]]
    mb = st["missingBytes"] / 1e6
    if not voice_extra_installed():
        # Without the voice extra the weights cannot be used even if they
        # were downloaded, so a red "4 missing" on a `leel[window]` install was
        # a failure with no working fix: the advice was to download files the
        # install cannot run. Informational instead, pointing at the extra.
        return _check("Speech models", None,
                      f"not needed until the voice extra is installed ({mb:.0f} MB then)",
                      VOICE_EXTRA_FIX)
    return _check("Speech models", False,
                  f"{len(gone)} missing ({mb:.0f} MB): " + ", ".join(gone),
                  "To talk to Leel: leel models --fetch (or Setup > Get the speech models in the window). "
                  "Typing works without them.", "bad", optional=True)


def check_window() -> dict:
    """Whether a desktop window can actually be opened.

    pywebview is the `gui` extra, not the `voice` one, and installing only
    `voice` yields an app that starts, serves its UI, and shows nothing --
    because the fallback prints a URL, and in a Dock launch that goes to a log.
    The failure is invisible from the outside and looks exactly like a crash,
    so it gets a name here.
    """
    try:
        import webview                                  # noqa: F401
    except ImportError:
        return _check("Desktop window", False, "pywebview is not installed",
                      'pip install "leel[gui]". Until then it opens in your '
                      "browser instead.", "warn")
    return _check("Desktop window", True, "pywebview")


def _mem_hooks_in(path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    from leel.hooks import is_our_hook
    for matchers in ((data.get("hooks") or {}) if isinstance(data, dict) else {}).values():
        for m in matchers if isinstance(matchers, list) else []:
            for h in (m.get("hooks") or []) if isinstance(m, dict) else []:
                if isinstance(h, dict) and is_our_hook(h.get("command")):
                    return True
    return False


def _plugin_enabled() -> str:
    """The enabled plugin id that carries Leel (e.g. `leel@leel`), or ''."""
    try:
        data = json.loads((CLAUDE_HOME / "settings.json").read_text(encoding="utf-8"))
        enabled = data.get("enabledPlugins") or {}
    except (OSError, ValueError, AttributeError):
        return ""
    try:
        installed = json.loads((CLAUDE_HOME / "plugins" / "installed_plugins.json")
                               .read_text(encoding="utf-8")).get("plugins") or {}
    except (OSError, ValueError, AttributeError):
        installed = {}
    for pid, on in enabled.items():
        if on is True and pid.split("@")[0] in ("leel", "mem") and (not installed or pid in installed):
            return pid
    return ""


def check_wiring(project=None) -> dict:
    """Is memory actually wired into Claude Code, and only once?

    The question a new user most needs answered, and the one doctor did not
    ask: every other row could be green while no hook ever ran, because
    neither the plugin nor `leel init` had been done. Reads the plugin's
    enabled flag and the user and project settings files; runs nothing.
    """
    from pathlib import Path
    here = Path(project or Path.cwd()).resolve()
    plugin = _plugin_enabled()
    files = [CLAUDE_HOME / "settings.json", here / ".claude" / "settings.json",
             here / ".claude" / "settings.local.json"]
    seen, hooked = set(), []
    for f in files:
        key = f.resolve() if f.exists() else f
        if key in seen:
            continue
        seen.add(key)
        if _mem_hooks_in(f):
            hooked.append(f)
    if plugin and hooked:
        return _check("Claude memory", False,
                      f"wired twice: plugin {plugin} and hooks in {hooked[0]}",
                      f"Every event runs twice. Remove the `leel hook` (or older `mem hook`) entries from "
                      f"{hooked[0]}, or `claude plugin disable {plugin}`.")
    if plugin:
        return _check("Claude memory", True, f"plugin {plugin}, every project")
    if hooked:
        where = "every project" if hooked[0] == CLAUDE_HOME / "settings.json" else "this project only"
        return _check("Claude memory", True, f"hooks in {hooked[0]} ({where})")
    if not shutil.which("claude") and _other_agent():
        return _check("Claude memory", None, "only used with Claude Code", optional=True)
    return _check("Claude memory", False,
                  "not wired here: no plugin, no hooks in this project",
                  "Every project: `claude plugin install leel@leel` after adding its "
                  "marketplace (README, Install as a Claude Code plugin). "
                  "One project: `leel init` inside it.",
                  "bad")


CHECKS = (check_mem, check_claude, check_wiring, check_daemon, check_scheduler,
          check_pass_loop, check_pass_failures,
          check_extractor, check_vault, check_backlog, check_mcp, check_mic,
          check_voice_models, check_window)  # check_hands is appended below it


def check_hands() -> dict:
    """Can the clone actually drive apps? (`leel do`, see act.py.)

    Without Automation permission every "open Spotify, play something" becomes
    a -1743 that the clone has to explain mid-conversation. Better to see it
    here first. Only System Events is probed: probing Music would itself pop
    the permission prompt, which a health check must never do by surprise.
    """
    if sys.platform != "darwin":
        return _check("App control", None, "macOS only")
    # Probing System Events IS the thing that pops "Leel wants to control
    # System Events" the first time, and this runs in the background a few
    # seconds after launch. So it only probes once the person has turned
    # hands on; before that, macOS asks at the moment they first ask Leel to
    # open or play something, which is the one moment the question makes sense.
    from . import hands
    if not hands.enabled():
        return _check("App control", None,
                      "macOS asks the first time you ask Leel to open or play something")
    from .act import osa
    ok, out = osa('tell application "System Events" to get name of first process',
                  "System Events")
    if ok:
        return _check("App control", True, "Automation allowed")
    return _check("App control", False, out,
                  "System Settings > Privacy & Security > Automation: allow Leel "
                  "(or your terminal) to control System Events.")


def check_cursor() -> dict:
    """The clone's own cursor (Cua Driver, see hands.py): installed, and its
    two switches on. Asks Cua Driver itself, never prompts."""
    if sys.platform != "darwin":
        return _check("Cursor", None, "macOS only")
    from . import hands
    if not hands.enabled():
        # Off is a choice, not a fault: no red row nagging for permissions
        # the person has not asked to give.
        return _check("Cursor", True, "hands off · turn on with `leel hands ask` or the switch")
    st = hands.status()
    if not st["installed"]:
        from .appbundle import HANDS_INSTALL_HINT
        return _check("Cursor", False, "Cua Driver is not installed",
                      f"Re-run the installer: {HANDS_INSTALL_HINT}")
    off = [n for n, k in (("Accessibility", "accessibility"),
                          ("Screen Recording", "screen")) if not st.get(k)]
    if off:
        return _check("Cursor", False, f"{' and '.join(off)} off for Cua Driver",
                      "Run `leel hands grant` once: two switches, kept for good.")
    v = st["version"]
    note = "" if v == hands.PINNED else f" (tested with {hands.PINNED})"
    return _check("Cursor", True, f"Cua Driver {v}{note} · hands on {st['level']}")


def check_phone() -> dict:
    """Phone access, said plainly: off unless someone turned it on. Reads
    phone.json only (no Keychain call), so it never prompts."""
    from . import phone
    cfg = phone.load()
    if not cfg.get("enabled"):
        return _check("Phone", True, "off · in the window: menu > Phone > Show the phone code")
    n = len(cfg.get("allowed") or [])
    bot = f"@{cfg['bot']}" if cfg.get("bot") else "no bot"
    return _check("Phone", True, f"on · {bot} · {n} paired · `leel phone off` to block")


CHECKS = CHECKS + (check_hands, check_cursor, check_phone)


def run_all() -> dict:
    """Every check. Slow ones shell out, so this is called on demand, not on a
    timer — the menu asks for it when you open Health."""
    started = time.time()
    results = []
    for fn in CHECKS:
        try:
            results.append(fn())
        except Exception as e:                          # noqa: BLE001
            results.append(_check(fn.__name__, None, f"check failed: {e}"))
    bad = [r for r in results if r["ok"] is False]
    return {
        "checks": results,
        "failing": len(bad),
        "worst": "bad" if any(r["level"] == "bad" for r in bad)
                 else ("warn" if bad else "ok"),
        "tookMs": int((time.time() - started) * 1000),
    }
