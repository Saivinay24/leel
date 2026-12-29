"""One local accessibility snapshot. Cells qualify names, never click pixels."""
from __future__ import annotations

import atexit
import json
import queue
import re
import subprocess
import threading
import time
import unicodedata

from . import hands


class Driver:
    """A serial MCP connection to Cua. Never replay a dispatched action."""
    def __init__(self):
        self.lock = threading.RLock()
        self.proc = None
        self.seq = 0
        self.timer = None

    def close(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            proc, self.proc = self.proc, None
            if proc is not None:
                try:
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
                try:
                    proc.wait(0.4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

    def _idle(self, seq):
        with self.lock:
            if seq == self.seq:
                self.close()

    def _rpc(self, method, params, notify=False):
        self.seq += 1
        req = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            req["id"] = self.seq
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        end = time.monotonic() + 10
        while not notify:
            line = self.inbox.get(timeout=max(0, end - time.monotonic()))
            if not line:
                raise RuntimeError("Driver closed")
            obj = json.loads(line)
            if obj.get("id") == self.seq:
                if "error" in obj:
                    raise RuntimeError("Driver request failed")
                return obj["result"]

    @staticmethod
    def _pump(stream, inbox):
        with stream:
            for line in stream:
                inbox.put(line)
        inbox.put(None)

    def _connect(self):
        self.inbox = queue.Queue()
        self.proc = subprocess.Popen([hands.driver(), "mcp"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", errors="replace")
        threading.Thread(target=self._pump, args=(self.proc.stdout, self.inbox), daemon=True).start()
        self._rpc("initialize", dict(protocolVersion="2025-03-26", capabilities={},
                                     clientInfo=dict(name="leel", version="1")))
        self._rpc("notifications/initialized", {}, True)

    def __call__(self, op, args):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self.close()
                try:
                    self._connect()
                except Exception:
                    self.close()
                    # The command has not yet been sent.
                    return hands.call(op, args)
            try:
                reply = self._rpc("tools/call", dict(name=op, arguments=args))
                data = reply.get("structuredContent")
                # A refusal says nothing was sent and often how to get it through.
                # That is an answer to act on, not a broken driver.
                if reply.get("isError") and not (isinstance(data, dict) and data.get("effect") == "refused"):
                    raise RuntimeError("Driver rejected action")
                if not isinstance(data, dict):
                    raise RuntimeError("Missing driver result")
            except Exception:
                self.close()
                raise
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(45, self._idle, (self.seq,))
            self.timer.daemon = True
            self.timer.start()
            return data


DRIVER = Driver()
atexit.register(DRIVER.close)

ROLES = {"AXRadioButton": "click", "AXCheckBox": "click", "AXPopUpButton": "click",
         "AXMenuBarItem": "click", "AXMenuItem": "click", "AXMenuButton": "click",
         "AXTab": "click", "AXDisclosureTriangle": "click", "AXComboBox": "click",
         "AXButton": "click", "AXLink": "click", "AXTextField": "type_text",
         "AXSearchField": "type_text", "AXTextArea": "type_text"}


READ = dict(include_screenshot=False, tree_format="both", max_elements=600, timeout_ms=4000)
LINE = re.compile(r"(?m)^(?=[ \t]*- (?:\[\d+\] )?AX\w)")
INDEXED = re.compile(r"([ \t]*)- \[(\d+)\] AX")
TEXT = re.compile(r'([ \t]*)- AXStaticText(?: "(.*?)")?(?: = "(.*)")?(?: \((.*?)\))?(?: \[.*\])?\s*\Z', re.S)


def plain(text):
    """Visible characters on one line. Apps wrap numbers in invisible direction marks."""
    text = "".join(c for c in text or "" if unicodedata.category(c) != "Cf")
    return " ".join(text.split())


def rows(state):
    """The rows of one window read, in window order, with its plain text.

    The driver lists only what can be acted on in `elements`. A result, a label or a
    message is plain text and exists only in its Markdown tree. Such a row is added
    here without a token, so it can be read and never be acted on."""
    elements = state.get("elements") or []
    tree = state.get("tree_markdown")
    if not isinstance(tree, str) or any(e.get("role") == "AXStaticText" for e in elements):
        return elements
    waiting = {e["element_index"]: e for e in elements if "element_index" in e}
    result, above = [], []
    for part in LINE.split(tree):
        known, text = INDEXED.match(part), TEXT.match(part)
        if not known and not text:
            continue
        indent = len((known or text)[1])
        while above and above[-1][0] >= indent:
            above.pop()
        if known:
            index = int(known[2])
            above.append((indent, index))
            if index in waiting:
                result.append(waiting.pop(index))
            continue
        row = dict(role="AXStaticText", label=plain(text[2] or text[4]), value=plain(text[3]))
        if above:
            row["parent_index"] = above[-1][1]
        if row["label"] or row["value"]:
            result.append(row)
    kept = {id(e) for e in result}
    return result + [e for e in elements if id(e) not in kept]


def cell(frame, bounds):
    try:
        x = (frame["x"] + frame["w"] / 2 - bounds["x"]) / bounds["w"]
        y = (frame["y"] + frame["h"] / 2 - bounds["y"]) / bounds["h"]
        if 0 <= x < 1 and 0 <= y < 1:
            return "ABC"[int(x * 3)] + str(1 + int(y * 3))
    except (TypeError, KeyError, ArithmeticError):
        pass
    return ""


class ControlMap:
    def __init__(self, rows):
        bounds = [e.get("frame") for e in rows if e.get("role") == "AXWindow"]
        self.index = {}
        self.items = []
        for e in rows:
            op = ROLES.get(e.get("role"))
            if (not op or not e.get("enabled", True) or e.get("hidden")
                    or hands.secure_field(e)):
                continue
            names = [v.strip() for v in (e.get("placeholder"), e.get("label"))
                     if isinstance(v, str) and v.strip()]
            if not names:
                continue
            pos = cell(e.get("frame"), bounds[0]) if len(bounds) == 1 else ""
            self.items.append((names[0], op, pos))
            for name in set(n.casefold() for n in names):
                for key in {pos, ""}:
                    self.index.setdefault((op, name, key), []).append(e.get("element_token"))

    def token(self, op, name):
        parts = re.fullmatch(r"(.+?) at ([a-c])\s*([123])", name, re.I)
        pos = ""
        if parts:
            name, pos = parts[1], parts[2].upper() + parts[3]
        candidates = self.index.get((op, name.casefold(), pos), [])
        return candidates[0] if len(candidates) == 1 else None

    def describe(self, grid=False):
        if grid:
            items = [f"{pos or '–'} {op.split('_')[0]} {name}" for name, op, pos in self.items]
        else:
            items = [name for name, _, _ in self.items]
        return ", ".join(items[:20]) or "No named controls found."
