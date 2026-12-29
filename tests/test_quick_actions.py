import threading
from types import SimpleNamespace

import pytest

from leel.voice import quick_actions as qa
from leel.voice.hands_broker import Broker
from leel.voice.voice_loop import VoiceLoop


@pytest.fixture
def desk():
    d = SimpleNamespace(level="ask", approval=True, actions=[], asks=[], cancelled=threading.Event(),
                        windows=[dict(pid=46, window_id=12, app_name="FixtureApp")],
                        effect="confirmed", observations=0,
                        rows=[dict(role="AXTextField", label="Search", element_token="field"),
                              dict(role="AXButton", label="Search", element_token="button"),
                              dict(role="AXStaticText", id="result-label", value="No search yet")])

    def call(tool, args):
        if tool == "list_windows":
            return {"windows": d.windows}
        assert args["pid"] == 46 and args["window_id"] == 12
        if tool == "get_window_state":
            d.observations += 1
            assert not args["include_screenshot"]
            return {"elements": d.rows}
        d.actions.append((tool, args))
        return {"effect": d.effect}

    def ask(*args):
        d.asks.append(args)
        return d.approval, "Denied"

    d.call = call
    d.run = lambda text: qa.execute(text, {"macTarget": "FixtureApp"}, call,
                                    lambda: d.level, ask, d.cancelled)
    return d


@pytest.mark.parametrize("text,tool", [
    ("Scroll down.", "scroll"), ("Open the find bar.", "hotkey"),
    ("Click the Search button.", "click"), ("Next tab", "hotkey")])
def test_commands(desk, text, tool):
    desk.run(text)
    assert [op for op, _ in desk.actions] == [tool]


def test_search_and_read(desk):
    assert desk.run("What does the result label say?") == "No search yet"
    desk.run("Type Jev into the search field, then press the Search button.")
    assert [args["element_token"] for op, args in desk.actions] == ["field", "button"]
    assert desk.actions[0][1]["text"] == "Jev"
    assert len(desk.asks) == 2 and all(a[-1] for a in desk.asks)


def test_no_double_click_or_unverified_continuation(desk):
    desk.effect = "unverifiable"
    assert "could not confirm" in desk.run("Search for Jev")
    assert len(desk.actions) == 1 and desk.actions[0][0] == "type_text"


@pytest.mark.parametrize("case", ["denied", "off", "watch", "ambiguous", "duplicate", "stop", "secure"])
def test_refusals(desk, case):
    if case == "denied":
        desk.level = "free"
        desk.approval = False
    elif case in ("off", "watch"):
        desk.level = case
    elif case == "ambiguous":
        desk.windows *= 2
    elif case == "duplicate":
        desk.rows *= 2
    elif case == "secure":
        desk.rows[0]["subrole"] = "AXSecureTextField"
    else:
        desk.cancelled.set()
    with pytest.raises(qa.Refused):
        desk.run("Search for Jev")
    assert not desk.actions


def test_no_arbitrary_commands_from_planner(desk, monkeypatch):
    monkeypatch.setattr(qa, "translate", lambda *_: "open Terminal and run scripts")
    with pytest.raises(qa.Refused):
        desk.run("plan inspect the screen")
    assert not desk.actions


def test_stale_approval_never_answers_a_new_request():
    broker = Broker(None)
    broker.pending["current"] = {"at": 1}
    assert not broker.answer("expired", True)


def test_phone_route_is_independent_of_agent(monkeypatch):
    replies, done = [], threading.Event()
    loop = VoiceLoop(SimpleNamespace())
    monkeypatch.setattr(qa, "load_defaults", lambda: {"macTarget": "FixtureApp"})
    monkeypatch.setattr(qa.hands, "level", lambda: "watch")
    monkeypatch.setattr(qa, "DRIVER", lambda tool, args:
                        {"windows": [{"app_name": "FixtureApp", "pid": 1, "window_id": 2}]}
                        if tool == "list_windows" else
                        {"elements": [{"role": "AXButton", "label": "Search"}]})
    assert loop.submit_remote("Mac, list controls", lambda answer: (replies.append(answer), done.set()))
    assert done.wait(3)
    assert replies == ["Search"]


def test_discovery_returns_only_valid_ids(tmp_path, monkeypatch):
    from leel.voice import agents_ui
    monkeypatch.setattr(agents_ui, "codex_home", lambda: tmp_path)
    (tmp_path / "models_cache.json").write_text(
        '{"models":[{"slug":"available"},{"slug":"hidden","visibility":"hide"}]}')
    monkeypatch.setattr(agents_ui.shutil, "which", lambda _: "/bin/opencode")
    monkeypatch.setattr(agents_ui.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        stdout="ollama/llama3.2:3b\nabc/def\nabc/def\nERROR: /path\n--bad/x\n", returncode=0))
    assert agents_ui.voice_models() == {"codex": ["available"],
                                        "opencode": ["abc/def", "ollama/llama3.2:3b"]}


def test_unverified_click_is_observed_once_and_never_repeated():
    calls = []

    def driver(tool, args):
        calls.append(tool)
        if tool == "list_windows":
            return {"windows": [dict(app_name="Demo", pid=7, window_id=2)]}
        if tool == "click":
            return {"effect": "unverifiable"}
        rows = [dict(role="AXButton", label="Filter", element_token="filter")]
        if "click" in calls:
            rows.append(dict(role="AXButton", label="Reset", element_token="reset"))
        return {"elements": rows}

    msg = qa.execute("click Filter", {"macTarget": "Demo"}, driver, lambda: "ask",
                     lambda *_: (True, ""), threading.Event())
    assert "1 new item appeared" in msg
    assert calls.count("click") == 1


def test_model_plan_never_gets_auto_approval_in_free_mode(desk, monkeypatch):
    monkeypatch.setattr(qa, "translate", lambda *_: "Scroll down")
    desk.level = "free"
    desk.approval = False
    with pytest.raises(qa.Refused):
        desk.run("plan move down the page")
    assert not desk.actions and desk.asks[0][-1]


def test_grid_only_resolves_unique_enabled_named_controls():
    rows = [dict(role="AXWindow", frame=dict(x=40, y=90, w=300, h=300))]
    for x, token in [(42, "left"), (260, "right")]:
        rows.append(dict(role="AXButton", frame=dict(x=x, y=102, w=30, h=40),
                         label="Search", element_token=token))
    rows.extend([dict(role="AXButton", label="Go", enabled=False, element_token="disabled"),
                 dict(role="AXTextField", label="Password", subrole="AXSecureTextField",
                      element_token="secret")])
    grid = qa.ControlMap(rows)
    assert grid.describe(True) == "A1 click Search, C1 click Search"
    assert grid.token("click", "Search") is None
    assert grid.token("click", "Search at c 1") == "right"
    assert grid.token("click", "Search at B2") is None
    assert grid.token("click", "Go") is None
    assert grid.token("type_text", "Password") is None


def test_preview_cannot_authorize_a_click(desk, monkeypatch):
    monkeypatch.setattr(qa, "DRIVER", desk.call)
    monkeypatch.setattr(qa, "_preview", ("FixtureApp", dict(pid=46, window_id=12),
                                       qa.time.monotonic(), "Search", "C1 click Search"))
    desk.rows.pop(1)
    with pytest.raises(qa.Refused):
        qa.execute("click Search", {"macTarget": "FixtureApp"}, qa.DRIVER,
                   lambda: "ask", lambda *_: (True, ""), desk.cancelled)
    assert desk.observations == 1 and not desk.actions
