"""Explicit 'Mac, …' requests, bound to one application chosen on the Mac.

The model may translate a phrase. It never gets a window dump or picks the
application. Every translated command passes through the same narrow grammar.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time

from . import hands
from .control_map import READ, ControlMap, DRIVER, rows as window_rows
from .settings import load_defaults

PREFIX = re.compile(r"^mac(?:,|:|\s)\s*(.+)$", re.I)
LOCK = threading.Lock()
REQUEST = threading.Lock()
SHORTCUTS = {"open the find bar": ["cmd", "f"], "find": ["cmd", "f"],
             "zoom in": ["cmd", "="], "zoom out": ["cmd", "-"],
             "next tab": ["ctrl", "tab"], "previous tab": ["ctrl", "shift", "tab"]}
HELP = ("Try “Mac, scroll down”, “Mac, click Search”, “Mac, type Jev into the Search field”, "
        "or “Mac, plan” followed by a request for Codex or OpenCode.")
INSTRUCTIONS = """Translate the user's text into ONE command. Do not use tools.
Reply only with one of: scroll up, scroll down, open the find bar, next tab,
previous tab, zoom in, zoom out, click NAME, type TEXT into the NAME field,
type TEXT into the NAME field then click BUTTON. Use only names and text the
user gave. If unsure output unsupported. Request: """


class Refused(Exception):
    pass


def parse(text):
    text = text.strip().rstrip(".?!").strip()
    low = text.casefold()
    if low in SHORTCUTS:
        return [("hotkey", "", {"keys": SHORTCUTS[low]})]
    if low in ("scroll down", "scroll up"):
        return [("scroll", "", {"direction": low.split()[1]})]
    if low in ("show grid", "map controls", "show controls"):
        return [("grid", "", {})]
    if low in ("list controls", "what can i click"):
        return [("list", "", {})]
    read = re.fullmatch(r"(?:read (?:the )?(.{1,64}?)|what does (?:the )?(.{1,64}?) say)", low)
    if read:
        return [("read", (read[1] or read[2]).removesuffix(" label"), {})]
    search = re.fullmatch(r"search for (.{1,120})", text, re.I)
    if search and search[1].isprintable():
        return [("type_text", "Search", {"text": search[1]}), ("click", "Search", {})]
    m = re.fullmatch(r"(?:click|press) (?:the )?(.{1,72}?)(?: button)?", text, re.I)
    if m:
        return [("click", m[1], {})]
    m = re.fullmatch(r'type (.{1,120}?) into (?:the )?(.{1,72}?) field'
                     r'(?:,? then (?:press|click) (?:the )?(.{1,72}?)(?: button)?)?', text, re.I)
    if m:
        value = m[1].strip('"')
        if not value or not value.isprintable():
            return []
        steps = [("type_text", m[2], {"text": value})]
        if m[3]:
            steps.append(("click", m[3], {}))
        return steps
    return []


def translate(text, cfg):
    """Isolated translation turn. No Leel session, vault, or desktop context."""
    from ..adapters import Turn, get
    name = cfg["voiceAgent"]
    if name not in ("codex", "opencode"):
        raise Refused("Choose Codex or OpenCode explicitly in Defaults for Mac plan.")
    agent = get(name)
    model = cfg.get(name + "VoiceModel", "")
    env = os.environ.copy()
    if name == "codex":
        cmd = ["codex", "exec", "--ignore-user-config", "--ephemeral", "--sandbox",
               "read-only", "--json", "--skip-git-repo-check"]
        if model:
            cmd += ["-m", model]
    else:
        cmd = ["opencode", "run", "--pure", "--format", "json", "-m", model or agent.FREE_MODEL]
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"permission": {"*": "deny"}})
    with tempfile.TemporaryDirectory() as cwd:
        p = subprocess.run(cmd + ["--", INSTRUCTIONS + text], cwd=cwd, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=40)
    st = Turn()
    parts = []
    for line in p.stdout.splitlines():
        for event in agent.parse(line, st):
            if event["kind"] == "tool":
                raise Refused("The translator requested a tool. No desktop action taken.")
            if event["kind"] == "assistant":
                parts.append(event["text"])
    if st.error or p.returncode or len(parts) != 1:
        raise Refused("No usable translation. Check your model and CLI login.")
    return parts[0].strip()


def sized(w):
    bounds = w.get("bounds") or {}
    return (w.get("layer", 0) == 0
            and bounds.get("width", bounds.get("w", 1)) > 0
            and bounds.get("height", bounds.get("h", 1)) > 0)


def usable(w):
    return (sized(w) and w.get("is_on_screen") is not False
            and w.get("on_current_space") is not False)


def candidates(app, windows, title="", strict=True):
    """Front first. Strict callers act without reading, so they need one clear window.
    Others also get windows on another desktop, last, and try each in turn."""
    seen, rows = set(), []
    for w in windows:
        key = (w.get("pid"), w.get("window_id"))
        if (sized(w) and (strict and usable(w) or not strict and key not in seen)
                and (w.get("app_name") or "").casefold() == app.casefold()
                and (not title or title.casefold() == (w.get("title") or "").casefold())):
            seen.add(key)
            rows.append(w)
    rows.sort(key=lambda w: (usable(w), w.get("z_index") if isinstance(w.get("z_index"), int) else -1),
              reverse=True)
    if strict and len(rows) > 1 and (title or rows[0].get("z_index") == rows[1].get("z_index")):
        raise Refused(f"Several {app} windows match. Bring one forward or name its exact title.")
    return rows


def window(app, call):
    rows = candidates(app, call("list_windows", {"app": app}).get("windows", []))
    if not rows:
        raise Refused(f"Bring {app} into view on this desktop and try again.")
    return {k: rows[0][k] for k in ("pid", "window_id")}


def observe(target, call):
    state = call("get_window_state", dict(target, **READ))
    if state.get("degraded") or not state.get("elements"):
        raise Refused("No reliable accessibility view. Bring that window into view and try again.")
    return window_rows(state)


def resolve(rows, op, name):
    token = ControlMap(rows).token(op, name)
    if not token:
        raise Refused(f"I couldn't identify a unique {name} control. Try Mac, show grid.")
    return token


# Precompute only non-actionable descriptions while speech is being decoded.
# No cached element token is ever used as authority to execute.
_preview = None


def _expire_preview(stamp):
    global _preview
    with LOCK:
        if _preview and _preview[2] == stamp:
            _preview = None


def warm():
    def prepare():
        global _preview
        if REQUEST.locked() or not LOCK.acquire(False):
            return
        try:
            app = load_defaults().get("macTarget", "").strip()
            if app and hands.level() in ("ask", "watch", "free"):
                target = window(app, DRIVER)
                controls = ControlMap(observe(target, DRIVER))
                _preview = (app, target, time.monotonic(), controls.describe(), controls.describe(True))
                timer = threading.Timer(1.8, _expire_preview, (_preview[2],))
                timer.daemon = True
                timer.start()
        except Exception:
            _preview = None
        finally:
            LOCK.release()

    threading.Thread(target=prepare, daemon=True).start()


def execute(text, cfg, call, level, ask, stopped):
    app = cfg.get("macTarget", "").strip()
    if not app:
        raise Refused("Set Mac app in Defaults to the exact name of one open app.")
    if level() not in ("watch", "ask", "free"):
        raise Refused("Hands is off. Select Watch or Ask on your Mac.")
    planned = text.casefold().startswith("plan ")
    if planned:
        if level() == "watch":
            raise Refused("Look only reads controls. Choose Ask first to plan actions.")
        text = translate(text[5:], cfg)
    steps = parse(text)
    if not steps:
        raise Refused(HELP)
    target = window(app, call)
    completed = []
    for op, name, payload in steps:
        if stopped.is_set():
            raise Refused("Stopped before the next action.")
        if op in ("grid", "list", "read"):
            if level() == "off":
                raise Refused("Hands is off.")
            global _preview
            cached, _preview = _preview, None
            if (op != "read" and cached and call is DRIVER and cached[:2] == (app, target)
                    and time.monotonic() - cached[2] < 1.8):
                return cached[4 if op == "grid" else 3]
            rows = observe(target, call)
            if op != "read":
                return ControlMap(rows).describe(op == "grid")
            result = [e.get("value") or e.get("label") for e in rows
                      if e.get("role") == "AXStaticText" and
                      name in str(e.get("identifier") or e.get("id") or e.get("label")).casefold()]
            return str(result[0])[:300] if len(result) == 1 and result[0] else f"No unique {name} label found."
        if level() not in ("ask", "free"):
            raise Refused("Hands is in view-only mode.")
        _preview = None
        desc = {"click": f'click “{name}”', "type_text": f'insert “{payload.get("text")}” in “{name}”',
                "hotkey": "press " + "+".join(payload.get("keys", [])),
                "scroll": "scroll " + payload.get("direction", "")}[op]
        # An arbitrary label can conceal a consequential action. Confirm every
        # click, text insertion or model plan, even during temporary trust.
        strict = planned or bool(name)
        if strict or level() == "ask":
            ok, reason = ask(f"{desc} in {app}", op, strict)
            if not ok:
                raise Refused(reason or "Declined.")
        if stopped.is_set() or level() not in ("ask", "free") or window(app, call) != target:
            raise Refused("Stopped. The window or permissions changed.")
        args = dict(target, **payload)
        if name:
            rows = observe(target, call)
            args["element_token"] = resolve(rows, op, name)
            if op == "click":
                args["post_action_wait"] = "none"  # use a fresh AX read instead
        if stopped.is_set() or level() not in ("ask", "free"):
            raise Refused("Action cancelled.")
        result = call(op, args)
        if not result or result.get("error") or result.get("ok") is False or result.get("effect") == "refused":
            raise Refused("Driver refused the action. Check the window before retrying.")
        if result.get("effect") != "confirmed":
            if op == "click" and not stopped.is_set() and level() != "off":
                # Never repeat an ambiguous click. A changed control list is
                # evidence of a UI update, not proof of the user's intended result.
                def controls(elements):
                    return {(e["role"], e["label"]) for e in elements if e.get("label")
                            and e.get("role") in ("AXButton", "AXLink", "AXStaticText")}
                try:
                    added = controls(observe(target, call)) - controls(rows)
                except (Refused, RuntimeError, OSError, subprocess.TimeoutExpired):
                    added = set()
                if added:
                    noun = "item" if len(added) == 1 else "items"
                    return f"Sent {desc} to {app}. {len(added)} new {noun} appeared."
            return f"Sent {desc} to {app}. I could not confirm the result. No further actions sent."
        completed.append(desc)
    return f"Sent to {app}: " + ", then ".join(completed) + "."


def start(text, deliver, cancel):
    match = PREFIX.fullmatch(text.strip())
    if not match:
        return False
    # Do not claim ordinary questions about a Mac when the feature is disabled.
    if not load_defaults().get("macTarget") and not text.lower().startswith(("mac,", "mac:")):
        return False
    if match[1].casefold().rstrip(".!") in ("stop", "cancel"):
        cancel.set()
        deliver("Stopping before the next action.")
        return True
    if not REQUEST.acquire(False):
        deliver("A Mac request is waiting. Answer it or say Mac, stop.")
        return True
    cancel.clear()

    def run():
        try:
            cfg = load_defaults()

            def level():
                if load_defaults().get("macTarget") != cfg.get("macTarget"):
                    return "off"
                return hands.level()

            with LOCK:
                result = execute(match[1], cfg, DRIVER, level, hands._ask_mem, cancel)
        except Refused as exc:
            result = str(exc)
        except subprocess.TimeoutExpired:
            result = "Request timed out. Check model usage limits or try a direct Mac command."
        except Exception:
            result = "Mac action interrupted. Check the window and Cua Driver before retrying."
        finally:
            REQUEST.release()
        deliver(result)
    threading.Thread(target=run, daemon=True).start()
    return True
