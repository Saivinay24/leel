"""Exercise the public entry points with no CLI, browser or desktop."""
import io
import json
import threading
from queue import Queue
from unittest.mock import Mock

import pytest

from eval.drive_bench import BRAINS, Market, scripted
from leel.voice import drive, hands


@pytest.mark.parametrize("raw", [
    '[{"click":1,"click":2}]', '[{"click":false}]', '[{"click":-1}]',
    '[{"type":0,"text":"hi\\n"}]', '[{"click":1,"allow":true}]',
    '[{"show":[0]},{"click":1}]', '[{"click":1},{"set_level":"free"}]',
    '[{"show":[]}]', '[{"show":[2]}]', '[]', 'null', 'x' * 5000,
])
def test_strict(raw):
    with pytest.raises(drive.Refused):
        drive.parse(raw, 2)


@pytest.mark.parametrize("brain", BRAINS)
def test_cli(monkeypatch, capsys, brain):
    real = drive.run
    market = Market()
    monkeypatch.setattr(drive, "run", lambda *args, **kw: real(*args, call=market, level=lambda: "watch", **kw))
    with scripted(brain, [[{"show": [3]}]]):
        assert drive.main(["--brain", brain, "Read Market status"]) == 0
    assert "Visible in Market: Status, Idle" in capsys.readouterr().out


@pytest.mark.parametrize("brain", BRAINS)
def test_steer_during_proposal(monkeypatch, brain):
    session = drive.Session(Mock())
    waiting, release = threading.Event(), threading.Event()
    old, new = Queue(), Queue()
    market = Market()

    def execute(task, approve, stopped, report):
        first = "instead" not in task
        with scripted(brain, [[{"click": 2}] if first else [{"show": [3]}]]) as (source, prompts):
            def propose(prompt):
                raw = source(prompt)
                if first:
                    waiting.set()
                    release.wait(5)
                return raw

            try:
                return True, drive.run(task, propose, approve, stopped, report,
                                       call=market, level=lambda: "ask")
            except drive.Refused as exc:
                return False, str(exc)

    monkeypatch.setattr(drive, "execute", execute)
    assert not session.submit("ordinary chat", old.put)
    assert session.submit("Drive, click Send in Market", old.put)
    assert waiting.wait(3)
    try:
        assert session.submit("read status instead", new.put)
        assert "Idle" in new.get(timeout=3)
    finally:
        release.set()
    assert "interrupted" in old.get(timeout=3)
    assert market.writes == 0 and not session.state["active"]
    assert "Idle" in session.state["step"]


@pytest.mark.parametrize("flag", [{"isSecure": True}, {"subrole": "AXSecureTextField"},
                                  {"placeholder": "Password"}, {"protected": True}])
def test_secure(flag):
    field = dict(role="AXTextField", value="secret", label="Input", **flag)
    view, _ = drive.compact([field, dict(role="AXButton", label="Clear", secure=False)])
    assert "secret" not in str(view)
    assert hands.decide("type_text", field, "free")[0] == "deny"


def test_malformed_native_gate(capsys):
    hands.gate(io.StringIO("{"))
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_change_before_end():
    market = Market()

    def propose(prompt):
        market.status = "New"
        return '[{"show":[3]}]'

    with pytest.raises(drive.Refused, match="changed"):
        drive.run("Read Market", propose, Mock(), threading.Event(), Mock(),
                  call=market, level=lambda: "watch")


def test_native_batch_secure_rejected():
    args = {"steps": [{"type_text": {"subrole": "AXSecureTextField", "text": "abc"}}]}
    assert hands.decide("run_steps", args, "free")[0] == "deny"


def test_dashboard_stop_with_approval_pending(monkeypatch):
    import asyncio
    from leel.voice.hands_broker import Broker

    async def check():
        dash = Mock(call=None, voice=None)
        dash.hub.loop = asyncio.get_running_loop()
        dash.hands = Broker(dash)
        session = drive.Session(dash)
        finished = threading.Event()
        decisions = []

        def execute(task, approve, stopped, report):
            decisions.append(approve("click Send", "click", True))
            return False, "Stopped"

        monkeypatch.setattr(drive, "execute", execute)
        session.submit("Drive: Send in Market", lambda _: finished.set())
        for _ in range(100):
            if dash.hands.pending:
                break
            await asyncio.sleep(.01)
        assert dash.hands.pending
        session.submit("stop", Mock())
        assert not session.state["active"]
        for _ in range(100):
            if finished.is_set() and not dash.hands.pending:
                break
            await asyncio.sleep(.01)
        assert not dash.hands.pending and decisions == [False]

    asyncio.run(check())


def desk(windows, states):
    """A driver with real-shaped window rows. states: window_id -> reply, or an exception."""
    reads = []

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": []}
        if tool == "list_windows":
            return {"windows": [w for w in windows if args.get("app", "") in w["app_name"]]}
        assert tool == "get_window_state"
        reads.append(args["window_id"])
        reply = states[args["window_id"]]
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    call.reads = reads
    return call


def win(i, app="Notes", z=1, on=True, space=True, size=600, title="Doc"):
    return dict(window_id=i, pid=10, app_name=app, title=title, z_index=z, layer=0,
                is_on_screen=on, on_current_space=space, bounds=dict(x=0, y=0, width=size, height=size))


def tree(*labels, **extra):
    return dict(elements=[dict(role="AXButton", label=label, element_token=f"t{i}", element_index=i,
                               enabled=True) for i, label in enumerate(labels)], **extra)


EMPTY = dict(degraded=True, degraded_reason="ax_window_unresolved", elements=[])


def test_window_skips_helpers_and_driver_errors_per_candidate():
    from leel.voice.drive_view import Window
    windows = [win(1, z=9, size=0), win(2, z=8), win(3, z=7), win(4, z=6), win(5, z=5)]
    call = desk(windows, {2: EMPTY, 3: RuntimeError("Driver rejected action"), 4: tree("Save"),
                          5: tree("Never read")})
    window = Window(call, "notes", windows)  # the name as a person types it
    assert window.app == "Notes" and window.target == dict(pid=10, window_id=4)
    assert call.reads == [2, 3, 4]
    window.read()
    assert window.token(window.view[0]) == "t0"


def test_window_on_another_desktop_is_used_when_it_can_be_read():
    from leel.voice.drive_view import Window
    windows = [win(1, z=1, on=False, space=None), win(2, z=5, on=False, space=False)]
    call = desk(windows, {2: EMPTY, 1: tree("Zoom", truncated=True, truncation_reason="node_budget")})
    window = Window(call, "Notes", windows)
    assert window.target["window_id"] == 1 and window.partial


def test_visible_window_wins_over_a_readable_hidden_one():
    from leel.voice.drive_view import Window
    windows = [win(1, z=9, on=False, space=False), win(2, z=1)]
    call = desk(windows, {1: tree("Hidden"), 2: tree("Front")})
    assert Window(call, "Notes", windows).target["window_id"] == 2 and call.reads == [2]


def test_equal_z_order_is_not_a_refusal():
    from leel.voice.drive_view import Window
    windows = [win(1, z=3), win(2, z=3)]
    assert Window(desk(windows, {1: tree("A"), 2: tree("B")}), "Notes", windows).target["window_id"] == 1


def test_degraded_read_with_elements_is_partial_not_refused():
    from leel.voice.drive_view import Window
    windows = [win(1)]
    window = Window(desk(windows, {1: tree("Save", degraded=True, degraded_reason="slow_app")}), "Notes", windows)
    assert window.partial and len(window.view) == 1


@pytest.mark.parametrize("windows,states,reason", [
    ([win(1, size=0)], {}, "no window open"),
    ([], {}, "no window open"),
    ([win(1, on=False, space=False)], {1: EMPTY}, "another desktop"),
    ([win(1, on=False, space=None)], {1: EMPTY}, "minimised or hidden"),
    ([win(1)], {1: EMPTY}, "Accessibility"),
    ([win(1)], {1: tree()}, "Only menus or a canvas"),
])
def test_each_refusal_names_its_cause(windows, states, reason):
    from leel.voice.drive_view import Window
    with pytest.raises(drive.Refused, match=reason) as err:
        Window(desk(windows, states), "Notes", windows)
    assert "Notes" in str(err.value)


def test_menu_only_window_and_wrong_title_say_so():
    from leel.voice.drive_view import Window
    windows = [win(1)]
    menus = dict(elements=[dict(role="AXMenuBarItem", label="File", element_token="m", enabled=True)])
    with pytest.raises(drive.Refused, match="Only menus"):
        Window(desk(windows, {1: menus}), "Notes", windows)
    with pytest.raises(drive.Refused, match="title"):
        Window(desk(windows, {1: tree("Save")}), "Notes", windows, title="Other")


def test_pin_keeps_actions_in_the_one_window(monkeypatch):
    from leel.voice import drive_view
    monkeypatch.setattr(drive_view.time, "sleep", lambda _: None)
    windows = [win(1, app="Notes"), win(2, app="Notes Helper")]
    call = desk(windows, {1: [tree("Save"), EMPTY, tree("Save")], 2: tree("Other")})
    window = drive_view.Window(call, "Notes", windows)
    window.read()  # one empty read is retried, since reading is safe to repeat
    assert window.token(window.view[0]) == "t0" and window.target["window_id"] == 1
    windows[0]["is_on_screen"] = False  # moved off this desktop: still the same window
    window.read()
    windows[0]["pid"] = 11  # the id now belongs to another process
    with pytest.raises(drive.Refused, match="closed or moved"):
        window.read()
    windows[0]["pid"] = 10
    del windows[0]
    with pytest.raises(drive.Refused, match="closed or moved"):
        window.token(window.view[0]) and window.read()


def test_large_window_shows_controls_first_and_ids_stay_true():
    from leel.voice.drive_view import compact, screen
    rows = [dict(role="AXStaticText", label=f"line {i}", value=f"line {i}") for i in range(300)]
    rows += [dict(role="AXButton", label="Buy", element_token="b", enabled=True)]
    view, _ = compact(rows)
    shown = screen(view)
    assert len(shown) == 160 and shown[-1] == dict(id=300, role="Button", label="Buy", action="click")
    assert "value" not in shown[0] and "selected" not in shown[0]
    assert drive.parse('[{"click":300}]', {r["id"] for r in shown})
    with pytest.raises(drive.Refused):
        drive.parse('[{"click":200}]', {r["id"] for r in shown})


@pytest.mark.parametrize("raw", [
    '```json\n[{"click":1}]\n```', 'Here is the next step:\n[{"click":1}]', '{"click":1}',
    ' [{"click":1}] Done.',
])
def test_wrapped_answers_are_read_but_not_loosened(raw):
    assert drive.parse(raw, 2) == [{"click": 1}]


def hidden_app():
    windows = [win(1, on=False, space=False)]
    launched = []

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=True)]}
        if tool == "list_windows":
            return {"windows": windows}
        if tool == "launch_app":
            launched.append(args)
            windows[0].update(is_on_screen=True, on_current_space=True)
            return {"launch_state": "activated"}
        assert tool == "get_window_state"
        return tree("Save") if windows[0]["is_on_screen"] else EMPTY

    return call, launched


def test_hidden_app_is_named_plainly_on_watch_and_opened_with_approval_on_ask():
    call, launched = hidden_app()
    with pytest.raises(drive.Refused, match="Notes is on another desktop"):
        drive.run("Read Notes", Mock(), Mock(), threading.Event(), Mock(), call=call, level=lambda: "watch")
    prompts = []
    replies = iter(['[{"open":"Notes"}]', '[{"show":[0]}]'])

    def propose(prompt):
        prompts.append(prompt)
        return next(replies)

    approve = Mock(return_value=True)
    result = drive.run("Read Notes", propose, approve, threading.Event(), Mock(), call=call, level=lambda: "ask")
    assert "another desktop" in prompts[0] and '{\\"open\\":\\"Notes\\"}' in prompts[0]
    assert "Save" in result and len(launched) == 1 and approve.call_count == 1


def test_hidden_app_is_never_opened_without_the_approval():
    call, launched = hidden_app()
    with pytest.raises(drive.Refused, match="Declined"):
        drive.run("Read Notes", lambda _: '[{"open":"Notes"}]', Mock(return_value=False), threading.Event(),
                  Mock(), call=call, level=lambda: "ask")
    assert not launched
    with pytest.raises(drive.Refused):
        drive.run("Read Notes", lambda _: '[{"show":[0]}]', Mock(), threading.Event(), Mock(),
                  call=call, level=lambda: "ask")


def opening(late=0, front=False, blank=False):
    """A Mac that opens Notes the way the real driver does: in the background."""
    windows, calls = [], []
    state = dict(reads=0, front=False)

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=False, launch_path="/Applications/Notes.app")]}
        if tool == "list_windows":
            return {"windows": windows}
        if tool == "get_window_state":
            state["reads"] += 1
            ready = state["reads"] > late and (state["front"] or not front)
            return tree("Save") if ready else EMPTY
        calls.append((tool, args))
        if tool == "bring_to_front":
            state["front"] = True
            return {"effect": "confirmed"}
        if not blank:
            windows.append(win(1, on=not front, space=not front))
        return {"pid": 10}

    call.windows = windows
    return call, calls


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(drive.subprocess, "run", Mock(side_effect=AssertionError("touched the Mac")))
    monkeypatch.setattr(threading.Event, "wait", lambda self, timeout=None: self.is_set())


def open_notes(call, replies, approve=None, level=lambda: "ask", prompts=None):
    replies = iter(replies)

    def propose(prompt):
        if prompts is not None:
            prompts.append(prompt)
        return next(replies)

    return drive.run("Do it", propose, approve or Mock(return_value=True), threading.Event(), Mock(),
                     call=call, level=level)


OPEN, SHOW = '[{"open":"Notes"}]', '[{"show":[0]}]'


def test_slow_window_is_waited_for_and_the_app_stays_behind(quick):
    call, calls = opening(late=4)
    assert "Save" in open_notes(call, [OPEN, SHOW])
    assert [c[0] for c in calls] == ["launch_app"]


def test_window_on_another_desktop_is_brought_forward_after_the_approval(quick):
    call, calls = opening(front=True)
    approve = Mock(return_value=True)
    assert "Save" in open_notes(call, [OPEN, SHOW], approve)
    assert calls[1] == ("bring_to_front", dict(pid=10, window_id=1)) and approve.call_count == 1


def test_app_without_a_window_is_reopened_the_way_the_dock_does(quick, monkeypatch):
    call, calls = opening(blank=True)
    ran = Mock(side_effect=lambda *a, **k: call.windows.append(win(1)))
    monkeypatch.setattr(drive.subprocess, "run", ran)
    approve = Mock(return_value=True)
    assert "Save" in open_notes(call, [OPEN, SHOW], approve)
    assert ran.call_args.args == (["/usr/bin/open", "-a", "/Applications/Notes.app"],)
    assert ran.call_count == approve.call_count == 1 and [c[0] for c in calls] == ["launch_app"]


def test_app_that_never_shows_a_window_says_so(quick, monkeypatch):
    monkeypatch.setattr(drive.subprocess, "run", Mock())
    call, _ = opening(blank=True)
    with pytest.raises(drive.Refused, match="Notes has no window open"):
        open_notes(call, [OPEN])


@pytest.mark.parametrize("path", [None, "", "Notes", "-n", "/bin/sh", "https://example.org/x.app"])
def test_reopen_takes_only_an_app_path(quick, path):
    drive.reopen(path)


def test_a_dialog_that_closes_on_its_own_click_leads_to_the_next_window(quick):
    windows, clicks = [win(1)], []

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=True)]}
        if tool == "list_windows":
            return {"windows": list(windows)}
        if tool == "get_window_state":
            return tree("New Document") if args["window_id"] == 1 else tree("Body")
        clicks.append((tool, args["window_id"]))
        windows[:] = [win(2)]
        return {"effect": "unverifiable"}

    prompts, replies = [], iter(['[{"click":0},{"click":0}]', SHOW])

    def propose(prompt):
        prompts.append(prompt)
        return next(replies)

    result = drive.run("New document in Notes", propose, Mock(return_value=True), threading.Event(), Mock(),
                       call=call, level=lambda: "ask")
    assert "Body" in result and "that window closed" in prompts[1]
    assert clicks == [("click", 1)]  # the rest of the batch never lands in the new window


def test_nothing_is_brought_forward_once_the_level_drops_to_watch(quick):
    call, calls = opening(front=True)
    level = lambda: "watch" if calls else "ask"
    with pytest.raises(drive.Refused, match="changed"):
        open_notes(call, [OPEN], level=level)
    assert [c[0] for c in calls] == ["launch_app"]


def real_calculator(**extra):
    """The shape of a real read of Calculator by the pinned driver."""
    def row(i, role, label, parent=None):
        return dict(element_index=i, element_token=f"s:{i}", role=role, label=label, enabled=True,
                    parent_index=parent, frame=dict(x=i * 10, y=0, w=9, h=9))
    return dict(elements=[row(0, "AXWindow", "Calculator"), row(1, "AXButton", "Delete", 0),
                          row(2, "AXButton", "7", 0), row(3, "AXSecureTextField", "Code", 0)],
                tree_markdown=('- [0] AXWindow "Calculator" [id=main actions=[raise]]\n'
                               '    - AXStaticText = "\u200e12\u200e×\u200e7"\n'
                               '    - AXStaticText "Result" = "\u200e84"\n'
                               '    - [1] AXButton (Delete) [id=Delete actions=[press]]\n'
                               '    - AXStaticText = "two\nlines with \\"quotes\\""\n'
                               '    - [2] AXButton (7) [actions=[press]]\n'
                               '    - [3] AXSecureTextField "Code"\n'
                               '        - AXStaticText = "1234"\n'
                               '    - AXButton (Hidden from use)\n'), **extra)


def test_plain_text_of_a_real_window_is_read_in_order_and_never_actionable():
    from leel.voice.control_map import rows
    from leel.voice.drive_view import Window
    windows = [win(1, app="Calculator")]
    window = Window(desk(windows, {1: real_calculator()}), "Calculator", windows)
    shown = [(r["role"], r["label"], r.get("value")) for r in drive.screen(window.view)]
    assert shown == [("Window", "Calculator", None), ("StaticText", "", "12×7"), ("StaticText", "Result", "84"),
                     ("Button", "Delete", None), ("StaticText", "", 'two lines with \\"quotes\\"'),
                     ("Button", "7", None)]
    assert "1234" not in str(window.view)  # text inside a secure field
    assert all("action" not in r for r in window.view if r["role"] == "AXStaticText")
    with pytest.raises(drive.Refused):
        window.token(window.view[1])
    state = real_calculator()
    assert [r["element_token"] for r in rows(state) if "element_token" in r] == ["s:0", "s:1", "s:2", "s:3"]
    del state["tree_markdown"]
    assert rows(state) == state["elements"]


def test_answer_on_a_real_shaped_calculator_is_the_result():
    windows = [win(1, app="Calculator")]
    result = drive.run("Read the result in Calculator", lambda _: '[{"show":[2]}]', Mock(), threading.Event(), Mock(),
                       call=desk(windows, {1: real_calculator()}), level=lambda: "watch")
    assert result == "Visible in Calculator: Result, 84"


def test_repeated_plain_text_can_still_be_shown():
    from leel.voice.drive_view import resolve
    text = dict(role="AXStaticText", value="0", label="", parents=[])
    assert resolve(text, [dict(text), dict(text)]) == 0


def test_closing_the_last_window_is_told_to_the_model(quick):
    windows = [win(1)]

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=True)]}
        if tool == "list_windows":
            return {"windows": list(windows)}
        if tool == "get_window_state":
            return tree("Save")
        windows[:] = [win(1)] if tool == "launch_app" else []
        return {"effect": "unverifiable"}

    prompts = []
    replies = iter(['[{"key":"escape"}]', OPEN, SHOW])

    def propose(prompt):
        prompts.append(prompt)
        return next(replies)

    result = drive.run("Close the panel in Notes", propose, Mock(return_value=True), threading.Event(), Mock(),
                       call=call, level=lambda: "ask")
    assert "Save" in result and "has no window now" in prompts[1]


@pytest.mark.parametrize("texts,sent", [(["a", "b", "b", "a"], 1), (["a"] + ["b"] * 20, 0)])
def test_risky_step_waits_for_the_approved_screen_and_never_acts_on_another(quick, texts, sent):
    texts, clicks = list(texts), []

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=True)]}
        if tool == "list_windows":
            return {"windows": [win(1)]}
        if tool == "get_window_state":
            text = "sent" if clicks else texts.pop(0) if len(texts) > 1 else texts[0]
            return dict(tree("Send"), tree_markdown=f'- AXStaticText = "{text}"\n- [0] AXButton "Send"')
        clicks.append(tool)
        return {"effect": "confirmed"}

    def go():
        return drive.run(
            "Send it in Notes", Mock(side_effect=['[{"click":1}]', SHOW]), Mock(return_value=True),
            threading.Event(), Mock(), call=call, level=lambda: "ask")

    if sent:
        assert "sent" in go()
    else:
        with pytest.raises(drive.Refused, match="changed"):
            go()
    assert len(clicks) == sent


def test_stop_during_app_lookup_prevents_reopening(quick):
    call, calls = opening(blank=True)
    stopped = threading.Event()

    def lookup(tool, args):
        if tool == "list_apps" and calls:
            stopped.set()
        return call(tool, args)

    with pytest.raises(drive.Refused, match="Stopped"):
        drive.run("Do it", lambda _: OPEN, Mock(return_value=True), stopped, Mock(),
                  call=lookup, level=lambda: "ask")
    drive.subprocess.run.assert_not_called()


def test_watch_before_bringing_forward_prevents_action(quick):
    call, calls = opening(front=True)
    progress = []

    with pytest.raises(drive.Refused, match="changed"):
        drive.run("Do it", lambda _: OPEN, Mock(return_value=True), threading.Event(), progress.append,
                  call=call, level=lambda: "watch" if "Bringing Notes forward" in progress else "ask")
    assert [op for op, _ in calls] == ["launch_app"]


def test_window_reports_unanswered_approval(monkeypatch):
    import asyncio
    from leel.voice import hands_broker

    async def check():
        dash = Mock(call=None, voice=None)
        dash.hub.loop = asyncio.get_running_loop()
        dash.hands = hands_broker.Broker(dash)
        session = drive.Session(dash)
        result = Queue()
        market = Market()
        run = drive.run
        monkeypatch.setattr(hands_broker, "TIMEOUT_S", .02)
        monkeypatch.setattr(drive, "run", lambda *args, **kw: run(*args, call=market, level=lambda: "ask", **kw))
        monkeypatch.setattr(drive, "load_defaults", lambda: {"voiceAgent": "claude"})
        with scripted("claude", [[{"click": 2}]]):
            session.submit("Drive: Send in Market", result.put)
            assert "timed out" in await asyncio.to_thread(result.get, True, 2)
        assert not dash.hands.pending and market.writes == 0

    asyncio.run(check())


def test_automatic_to_ask_stops_unapproved_foregrounding(quick):
    call, calls = opening(front=True)
    approve = Mock(return_value=True)
    with pytest.raises(drive.Refused, match="changed"):
        open_notes(call, [OPEN, SHOW], approve, level=lambda: "ask" if calls else "free")
    approve.assert_not_called()
    assert [op for op, _ in calls] == ["launch_app"]


def test_cli_unanswered_approval_expires(monkeypatch, capsys):
    import os
    import pty
    from leel.voice import hands_broker

    market = Market()
    run = drive.run
    monkeypatch.setattr(drive, "run", lambda *args, **kw: run(*args, call=market, level=lambda: "ask", **kw))
    monkeypatch.setattr(hands_broker, "TIMEOUT_S", .02)
    master, slave = pty.openpty()
    try:
        with os.fdopen(slave) as tty, scripted("claude", [[{"click": 2}]]):
            monkeypatch.setattr("sys.stdin", tty)
            # Before the timeout fix, input() would wait forever.
            monkeypatch.setattr("builtins.input", Mock(side_effect=AssertionError("unbounded wait")))
            assert drive.main(["--brain", "claude", "Click Send in Market"]) == 1
    finally:
        os.close(master)
    assert "timed out" in capsys.readouterr().out and market.writes == 0


# ---- a second look before "done"

def checked(replies, verdicts):
    """Click Save in Notes, then show it, with a checker that answers in turn."""
    clicks, asked = [], []

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=True)]}
        if tool == "list_windows":
            return {"windows": [win(1)]}
        if tool == "get_window_state":
            return tree("Saved" if len(clicks) > 1 else "Save" if not clicks else "Save again")
        clicks.append(tool)
        return {"effect": "confirmed"}

    replies, verdicts = iter(replies), iter(verdicts)

    def assess(prompt):
        asked.append(prompt)
        got = next(verdicts)
        if isinstance(got, Exception):
            raise got
        return got

    prompts = []

    def propose(prompt):
        prompts.append(prompt)
        return next(replies)

    result = drive.run("Save the note in Notes", propose, Mock(return_value=True), threading.Event(),
                       Mock(), call=call, level=lambda: "free", assess=assess)
    return result, clicks, asked, prompts


def test_finished_work_is_checked_once_and_stands(quick):
    result, clicks, asked, _ = checked(['[{"click":0}]', SHOW], ['{"done":true}'])
    assert "Save again" in result and len(clicks) == 1 and len(asked) == 1
    assert asked[0].startswith(drive.CHECK) and '"task":"Save the note in Notes"' in asked[0]
    assert "element_token" not in asked[0]


def test_unfinished_work_goes_back_with_what_is_missing(quick):
    result, clicks, asked, prompts = checked(
        ['[{"click":0}]', SHOW, '[{"click":0}]', SHOW],
        ['Sure. {"done":false,"missing":"it still says Save\\nagain"}', '{"done":true}'])
    assert "Saved" in result and len(clicks) == 2 and len(asked) == 2
    assert "not finished: it still says Save again. Finish it" in prompts[2]


def test_the_checker_cannot_keep_a_task_going_or_break_it(quick):
    never = '{"done":false,"missing":"more"}'
    result, clicks, asked, _ = checked(['[{"click":0}]', SHOW, SHOW, SHOW], [never, never, never])
    assert "Save again" in result and len(asked) == 2          # two looks, then it stands
    for bad in ("nonsense", '{"done":"no"}', '[{"done":false},{"done":false}]', RuntimeError("limit")):
        result, clicks, asked, _ = checked(['[{"click":0}]', SHOW], [bad])
        assert "Save again" in result and len(asked) == 1


def test_reading_is_not_checked(quick):
    result, clicks, asked, _ = checked([SHOW], [])
    assert "Save" in result and not clicks and not asked


# --- more than one window, more than one app ---

def two_apps(on_write):
    """Notes and Mail, one window each. on_write(windows, tool, args) answers an action."""
    windows = [win(1), win(5, app="Mail", title="Inbox")]
    states = {1: tree("Total 84", "New"), 2: tree("Body"), 5: tree("Compose")}
    sent = []

    def call(tool, args):
        if tool == "list_apps":
            return {"apps": [dict(name="Notes", running=True), dict(name="Mail", running=True)]}
        if tool == "list_windows":
            return {"windows": [w for w in windows if args.get("app", "") in w["app_name"]]}
        if tool == "get_window_state":
            return states[args["window_id"]]
        sent.append((tool, dict(args)))
        return on_write(windows, tool, args)

    call.sent = sent
    return call


def talk(call, replies, **kw):
    prompts, answers = [], iter(replies)

    def propose(prompt, *rest):
        prompts.append(prompt)
        return next(answers)

    result = drive.run("Use Notes", propose, Mock(return_value=True), threading.Event(), Mock(),
                       call=call, level=lambda: "ask", **kw)
    return result, prompts


def test_a_step_that_opens_a_new_window_is_followed_into_it(quick):
    def new_document(windows, tool, args):
        windows.append(win(2, title="Untitled 2"))
        return {"effect": "unverifiable"}

    call = two_apps(new_document)
    result, prompts = talk(call, ['[{"hotkey":["cmd","n"]}]', SHOW])
    assert "Body" in result and "opened a new window" in prompts[1]
    assert '"Total 84"' not in prompts[1]  # the old document is no longer what is shown


def test_keys_the_driver_holds_back_are_sent_with_the_window_in_front(quick):
    def held(windows, tool, args):
        if "delivery_mode" not in args:
            return {"effect": "refused", "code": "window_not_key", "escalation": {"recommended": "foreground"}}
        windows.append(win(2, title="Untitled 2"))
        return {"effect": "unverifiable"}

    call = two_apps(held)
    talk(call, ['[{"hotkey":["cmd","n"]}]', SHOW])
    assert [args.get("delivery_mode") for _, args in call.sent] == [None, "foreground"]


def test_a_plain_refusal_is_not_tried_again_in_front(quick):
    call = two_apps(lambda windows, tool, args: {"effect": "refused"})
    _, prompts = talk(call, ['[{"click":1}]', SHOW])
    assert len(call.sent) == 1 and "the app refused this step" in prompts[1]


def test_what_one_app_showed_is_carried_to_the_next(quick):
    call = two_apps(lambda *a: {"effect": "unverifiable"})
    _, prompts = talk(call, ['[{"app":"Mail","note":"the total is 84"}]', SHOW])
    assert "noted before leaving this window: the total is 84" in prompts[1]


@pytest.mark.parametrize("raw", ['[{"click":0,"note":"x"}]', '[{"app":"Mail","note":""}]',
                                 '[{"app":"Mail","note":"x"},{"click":0}]', '[{"app":"Mail","note":7}]'])
def test_a_note_only_rides_on_a_switch(raw):
    with pytest.raises(drive.Refused, match="valid"):
        drive.parse(raw, 3)


def test_going_between_apps_is_progress_but_not_for_ever(quick):
    call = two_apps(lambda *a: {"effect": "unverifiable"})
    hop = ['[{"app":"Mail"}]', '[{"app":"Notes"}]']
    result, _ = talk(call, hop * 2 + [SHOW])   # four switches: fine, three turns used to be the limit
    assert "Visible in Notes" in result
    with pytest.raises(drive.Refused, match="No new visible progress"):
        talk(two_apps(lambda *a: {"effect": "unverifiable"}), hop * 3)


def test_a_picture_comes_with_its_size_and_the_position_rule(quick, monkeypatch):
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (1365).to_bytes(4, "big") + (814).to_bytes(4, "big")
    monkeypatch.setattr(drive, "capture", lambda window, path: png)
    _, prompts = talk(two_apps(lambda *a: {"effect": "unverifiable"}), [SHOW], images=True)
    assert prompts[0].startswith("The image is 1365 by 814 pixels.") and "alone in the array" in prompts[0]


def test_a_title_the_model_made_up_falls_back_to_the_window_that_is_there(quick):
    call = two_apps(lambda *a: {"effect": "unverifiable"})
    result, prompts = talk(call, ['[{"app":"Mail","title":"display"}]', SHOW])
    assert "Visible in Mail" in result and 'no Mail window is titled \\"display\\"' in prompts[1]
