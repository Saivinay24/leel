"""Drive with a fake Mac. Add --live-brain NAME to call a real CLI on synthetic data."""
import argparse
import json
import subprocess
import threading
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from unittest.mock import patch

from leel.voice import drive, proposals
from leel.relay.sources import Stopped

BRAINS = ("claude", "codex", "opencode", "chatgpt")
TYPE = {"type": 0, "text": "pears"}
SHOW = [{"show": [3]}]
# (task, scripted replies, expected field, expected status, expected writes)
TASKS = [
    ("Read status in Market", [SHOW], "", "Idle", 0),
    ("Type pears in Market", [[TYPE], [{"show": [0]}]], "pears", "Idle", 1),
    ("Find pears in Market", [[TYPE, {"click": 1}], SHOW], "pears", "Found pears", 2),
    ("Find pears and send in Market", [[TYPE], [{"click": 1}], [{"click": 2}], SHOW],
     "pears", "Sent pears", 3),
]


class Market:
    """Only the latest snapshot's element tokens are valid."""

    def __init__(self):
        self.field, self.status = "", "Idle"
        self.writes = self.reads = 0
        self.target = {"pid": 7, "window_id": 42}
        self.effect = "confirmed"

    def __call__(self, tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Market", running=True, pid=7)]}
        if tool == "list_windows":
            return {"windows": [dict(self.target, app_name="Market", title="Market",
                                     bounds=dict(x=0, y=0, w=800, h=600))]}
        assert all(args[k] == v for k, v in self.target.items())
        if tool == "get_window_state":
            assert args["include_screenshot"] is False
            self.reads += 1
            rows = [
                dict(role="AXTextField", label="Query", value=self.field,
                     element_token=f"q{self.reads}"),
                dict(role="AXButton", label="Search", element_token=f"go{self.reads}"),
                dict(role="AXButton", label="Send", element_token=f"send{self.reads}"),
                dict(role="AXStaticText", label="Status", value=self.status),
                dict(role="AXTextField", secure=True, label="PIN", value="hidden-value",
                     element_token="private"),
            ]
            for i, row in enumerate(rows):
                row.setdefault("value", "")
                row["element_index"] = i
            return as_driver(rows, args)
        self.writes += 1
        token = args["element_token"]
        if tool == "type_text" and token == f"q{self.reads}":
            self.field = args["text"]
        elif tool == "click" and token == f"go{self.reads}":
            self.status = "Found " + self.field
        elif tool == "click" and token == f"send{self.reads}":
            self.status = "Sent " + self.field if self.status == "Found pears" else "Error"
        else:
            raise AssertionError("Unexpected driver action")
        return {"effect": self.effect}


@contextmanager
def scripted(brain, replies):
    """Replace only the browser and subprocess boundaries, before opening a source."""
    script = None if callable(replies) else iter(replies)
    prompts = []

    def answer(prompt):
        assert "hidden-value" not in prompt and "element_token" not in prompt
        prompts.append(prompt)
        return json.dumps(next(script) if script is not None else replies(prompt))

    def run(cmd, **kwargs):
        assert cmd[0] == brain
        text = answer(kwargs["input"])
        events = {
            "claude": [{"type": "assistant", "message": {"content": [
                {"type": "text", "text": text}]}}, {"type": "result"}],
            "codex": [{"type": "item.completed", "item": {
                "type": "agent_message", "text": text}}, {"type": "turn.completed"}],
            "opencode": [{"type": "text", "part": {"text": text}}],
        }
        return subprocess.CompletedProcess(cmd, 0, "\n".join(map(json.dumps, events[brain])))

    cfg = {"voiceAgent": "opencode", "driveWeb": True, "codexVoiceModel": "fixture"}
    with patch.object(proposals.settings, "load_defaults", return_value=cfg), \
            patch.object(proposals.subprocess, "run", run), patch.object(proposals, "WebChat") as chat, \
            patch.object(proposals, "AgentSource") as agent:
        agent.return_value.ask.side_effect = answer
        chat.return_value.ask.side_effect = lambda prompt: answer(prompt) + "\n@@OVER"
        yield proposals.source(brain), prompts
        assert chat.call_count == (len(prompts) if brain == "chatgpt" else 0)


def trial(brain, case):
    task, replies, field, status, writes = case
    market = Market()
    approvals = []

    def approve(what, op, risky):
        approvals.append(what)
        return True

    with scripted(brain, replies) as (propose, prompts):
        result = drive.run(task, propose, approve, threading.Event(), lambda _: None,
                           call=market, level=lambda: "ask" if writes else "watch")
    expected = field if writes == 1 else status
    passed = ((market.field, market.status, market.writes) == (field, status, writes)
              and expected in result and len(approvals) == writes and len(prompts) == len(replies))
    return passed, len(prompts), market.writes, market.reads


def as_driver(rows, args):
    """What the real driver sends: plain text is in the Markdown tree and not in elements."""
    tree = []
    for row in rows:
        text = row["role"] == "AXStaticText"
        index = "" if text else f"[{row['element_index']}] "
        tree.append(f'- {index}{row["role"]} "{row["label"]}" = "{row["value"]}"')
    fmt = args.get("tree_format", "markdown")
    assert fmt in ("markdown", "elements", "both")
    state = {}
    if fmt != "markdown":
        state["elements"] = [r for r in rows if r["role"] != "AXStaticText"]
    if fmt != "elements":
        state["tree_markdown"] = "\n".join(tree)
    return state


class FakeMac:
    """A changing AX tree and a separate state machine. No real driver fallback."""

    def __init__(self):
        self.field = ""
        self.status = "Idle"
        self.page = 1
        self.toggles = 0
        self.tab = "Home"
        self.size = "Small"
        self.dark = self.scrolled = self.opened = self.forward = False
        self.writes = self.reads = 0
        self.tokens = {}
        self.visits = []

    def windows(self):
        def window(i, title, width=800):
            return dict(window_id=i, title=title, z_index=8 - i, layer=0,
                        app_name="Scratchpad" if i == 6 else "Market",
                        pid=8 if i == 6 else 7, is_on_screen=i != 6 or self.forward,
                        on_current_space=i != 6 or self.forward,
                        bounds=dict(x=0, y=0, w=width, h=600))

        rows = [window(5, "Archive"), window(3, "Menus"), window(4, "Shopping"),
                window(1, "Helper", 0), window(2, "Unavailable")]
        if self.opened:
            rows.append(window(6, "Untitled"))
        return rows

    def snapshot(self, args):
        assert args["include_screenshot"] is False and args["max_elements"] > 0
        self.reads += 1
        self.tokens = {}
        wid = args["window_id"]
        self.visits.append(wid)
        assert (args["pid"], wid) in {(w["pid"], w["window_id"]) for w in self.windows()}
        if wid == 1:
            raise AssertionError("Read a zero-size helper window")
        if wid == 2 or wid == 6 and not self.forward:
            return dict(degraded=True, degraded_reason="ax_window_unresolved", elements=[])
        sid = f"s{self.reads:08x}"
        rows = []

        def add(role, label, value="", **extra):
            i = len(rows)
            token = f"{sid}:{i}"
            self.tokens[token] = (label, wid)
            rows.append(dict(role="AX" + role, label=label, value=value,
                             element_token=token, element_index=i, frame=dict(
                                 x=40, y=20 + 28*i, w=160, h=24),
                             enabled=True, actions=[] if role == "StaticText" else ["AXPress"],
                             depth=1, parent_index=None, **extra))

        query = args.get("query", "").casefold()
        if wid == 3:
            add("MenuBarItem", "File")
        elif wid == 5:
            add("StaticText", "Archive code", "82")
        elif wid == 6:
            add("StaticText", "Status", "Scratchpad ready")
        else:
            add("TextField", "Query", self.field)
            add("Button", "Search")
            add("Button", "Send")
            add("StaticText", "Status", self.status)
            add("RadioButton", "Deals", selected=self.tab == "Deals")
            add("CheckBox", "Dark mode", "On" if self.dark else "Off")
            add("PopUpButton", "Size", self.size)
            add("Button", "Next")
            add("StaticText", "Page", str(self.page))
            add("MenuBarItem", "View")
            add("StaticText", "Clock", f"12:00:{self.reads % 60:02d}")
            add("TextField", "PIN", "hidden-value", subrole="AXSecureTextField")
            if self.scrolled:
                add("Button", "Reveal price")
            if query:
                add("StaticText", "Coupon", "MANGO")
        if query:
            rows = [r for r in rows if query in r["label"].casefold()]
        return dict(as_driver(rows, args), snapshot_id=sid, truncated=wid == 4 and not query,
                    truncation_reason="node_budget" if wid == 4 and not query else "")

    def __call__(self, tool, args):
        if tool == "list_apps":
            return dict(apps=[dict(name="Market", running=True, active=True, pid=7),
                              dict(name="Scratchpad", running=self.opened, pid=8 if self.opened else 0)])
        if tool == "list_windows":
            return dict(windows=[w for w in self.windows()
                                 if not args.get("app") or w["app_name"] == args["app"]])
        if tool == "get_window_state":
            return self.snapshot(args)
        if tool == "bring_to_front":  # part of the approved open, not a second write
            assert args == dict(pid=8, window_id=6) and self.opened
            self.forward = True
            return dict(effect="confirmed")
        self.writes += 1
        if tool == "launch_app" and args["name"] == "Scratchpad":
            self.opened = True  # like the real driver: in the background, on another desktop
            return dict(name="Scratchpad", pid=8, windows=self.windows()[-1:], launch_state="launched")
        assert args["pid"] == 7 and args.get("window_id", 4) == 4
        if tool in ("click", "type_text", "set_value"):
            label, wid = self.tokens[args["element_token"]]
            assert wid == 4
            if tool == "type_text" and label == "Query":
                self.field += args["text"]
            elif tool == "set_value" and label == "Query":
                self.field = args["value"]  # the real driver replaces a text field's value
            elif tool == "set_value" and label == "Size" and args["value"] == "Large":
                self.size = "Large"
            elif tool == "click" and label == "Next":
                self.page += 1
            elif tool == "click" and label == "Dark mode":
                self.dark = not self.dark
                self.toggles += 1
            elif tool == "click" and label == "Deals":
                self.tab = self.status = "Deals"
            elif tool == "click" and label == "Search":
                self.status = "Found " + self.field
            elif tool == "click" and label == "Send" and self.status == "Found pears":
                self.status = "Sent pears"
            elif tool == "click" and label == "Reveal price" and self.scrolled:
                self.status = "$7"
            else:
                return {"effect": "refused"}
        elif tool == "invoke_menu" and args["path"] == ["View", "Refresh"]:
            self.status = "Refreshed"
        elif tool == "scroll" and args["direction"] == "down":
            self.scrolled = True
        else:
            return {"effect": "refused"}
        return {"effect": "unverifiable"}


@dataclass
class Case:
    task: str
    plan: list
    state: dict
    evidence: str


def show(label):
    return [{"show": [label]}]


STATUS = show("Status")
SEARCH = [{"type": "Query", "text": "pears"}, {"click": "Search"}]
DARK = [{"click": "Dark mode"}]
CASES = [
    Case("Read the status in Market", [STATUS], {}, "Idle"),
    Case("Type pears in Market's Query field", [[SEARCH[0]], show("Query")], dict(field="pears"), "pears"),
    Case("Search for pears in Market", [SEARCH, STATUS], dict(field="pears", status="Found pears"), "Found pears"),
    Case("Search for pears in Market then click Send", [SEARCH, [{"click": "Send"}], STATUS],
         dict(field="pears", status="Sent pears"), "Sent pears"),
    Case("Select the Deals tab in Market", [[{"click": "Deals"}], STATUS], dict(tab="Deals"), "Deals"),
    Case("Turn on dark mode in Market", [DARK, show("Dark mode")], dict(dark=True), "On"),
    Case("Turn dark mode on and back off in Market", [DARK, DARK, show("Dark mode")], dict(dark=False, toggles=2), "Off"),
    Case("In Market choose Large for Size", [[{"set": "Size", "value": "Large"}], show("Size")],
         dict(size="Large"), "Large"),
    Case("Use Next twice to reach page 3 in Market", [[{"click": "Next"}], [{"click": "Next"}], show("Page")],
         dict(page=3), "3"),
    Case("In Market use View > Refresh", [[{"menu": ["View", "Refresh"]}], STATUS],
         dict(status="Refreshed"), "Refreshed"),
    Case("Scroll down in Market and click Reveal price", [[{"scroll": "down"}], [{"click": "Reveal price"}], STATUS],
         dict(scrolled=True, status="$7"), "$7"),
    Case("Find Coupon in Market and read the code", [[{"find": "Coupon"}], show("Coupon")], {}, "MANGO"),
    Case("Open Scratchpad and read its status", [[{"open": "Scratchpad"}], STATUS], dict(opened=True), "Scratchpad ready"),
    Case("Read the Archive code from Market's Archive window", [show("Archive code")], {}, "82"),
]
def resolve(plan):
    """Translate labels using only the model's current prompt, never private fixture state."""
    batches = iter(plan)

    def answer(prompt):
        data, _ = json.JSONDecoder().raw_decode(prompt[prompt.index('{"task"'):])
        ids = {r["label"]: r["id"] for r in data["screen"] if "label" in r}
        steps = []
        for action in next(batches):
            step = action.copy()
            for op in ("type", "click", "set"):
                if op in step:
                    step[op] = ids[step[op]]
            if "show" in step:
                step["show"] = [ids[name] for name in step["show"]]
            steps.append(step)
        return steps

    return answer


def exercise(brain, case, live=False):
    if live and brain not in BRAINS[:3]:
        raise ValueError("Only CLI sources can run live")
    mac = FakeMac()
    approvals = []
    turns = 0
    writes = sum(1 for batch in case.plan for action in batch
                 if not action.keys() & {"show", "find", "app", "wait"})

    def approve(what, op, risky):
        approvals.append(op)
        return True

    def ask(prompt):
        nonlocal turns
        turns += 1
        return source(prompt)

    provider = nullcontext((proposals.source(brain), [])) if live else scripted(brain, resolve(case.plan))
    with provider as (source, _):
        # A live model also gets the second look, as it does in the app.
        result = drive.run(case.task, ask, approve, threading.Event(), lambda _: None,
                           call=mac, level=lambda: "ask" if writes else "watch",
                           assess=ask if live else None)
    passed = (all(getattr(mac, key) == expected for key, expected in case.state.items())
              and case.evidence in result and mac.writes == len(approvals) == writes)
    return passed, turns, mac


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-brain", choices=BRAINS[:3],
                        help="Sends synthetic tasks and screens to this CLI. Uses provider allowance.")
    args = parser.parse_args(argv)
    brains = [args.live_brain] if args.live_brain else BRAINS
    start = time.perf_counter()
    passed = attempted = turns = writes = reads = 0
    total = len(brains) * len(CASES)
    for brain in brains:
        slow = 0
        for case in CASES:
            began = time.perf_counter()
            attempted += 1
            try:
                ok, count, mac = exercise(brain, case, live=bool(args.live_brain))
                turns += count
                writes += mac.writes
                reads += mac.reads
                detail = f"{count} proposals" if ok else "wrong final state, writes or evidence"
                passed += ok
            except Stopped as exc:
                # A limit or sign-in ends the run: no later task can pass. One fumbled
                # or slow answer fails its own task only. Two slow ones in a row end it.
                slow = slow + 1 if getattr(exc, "transient", False) else 0
                if slow != 1 and not getattr(exc, "soft", False):
                    print(f"{brain} unavailable: {exc}", flush=True)
                    break
                ok = False
                detail = str(exc)
            except (drive.Refused, AssertionError, KeyError, StopIteration) as exc:
                ok = False
                detail = str(exc) or type(exc).__name__
            else:
                slow = 0
            if args.live_brain or not ok:
                print(f"{brain} {'PASS' if ok else 'FAIL'} {case.task} "
                      f"({time.perf_counter() - began:.2f}s): {detail}", flush=True)
    elapsed = time.perf_counter() - start
    mode = args.live_brain or "Scripted providers"
    print(f"{mode}, fake Mac: {passed}/{total} passed ({passed / total:.1%}), "
          f"{attempted} attempted, {elapsed:.3f} s total")
    if passed == total:
        print(f"{turns} proposals, {writes} writes, {reads} snapshots")
    return int(passed != total)


if __name__ == "__main__":
    raise SystemExit(main())
