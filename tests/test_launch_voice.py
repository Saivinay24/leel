import io
import pytest
import json
from types import SimpleNamespace

from leel.adapters import get
from leel.voice import settings
from leel.voice.voice_loop import VoiceLoop, _Remote


def test_codex_resume_flags():
    cmd = get("codex").headless_argv("-hello", "sid", "account-model")
    assert cmd[:6] == ["codex", "exec", "--sandbox", "workspace-write", "resume", "sid"]
    assert cmd[-4:] == ["-m", "account-model", "--", "-hello"]
    assert "--full-auto" not in cmd


def test_model_scope(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CONFIG", tmp_path / "config.json")
    dash = SimpleNamespace(focused_cwd=lambda: tmp_path)
    loop = VoiceLoop(dash)
    orig = loop._hl_route("opencode")
    model = "ollama/llama3.2:3b"
    settings.save_defaults({"opencodeVoiceModel": model, "codexVoiceModel": "--bad"})
    key, actual, cwd = loop._hl_route("opencode")
    assert actual == model and key != orig[0]
    assert model in get("opencode").headless_argv("hi", model=actual)
    assert loop._hl_route("codex")[1] == ""
    dash.focused_cwd = lambda: tmp_path / "other"
    assert key != loop._hl_route("opencode")[0]


def test_phone_survives_heartbeat_and_cli_failure(monkeypatch):
    replies = []
    dash = SimpleNamespace(panes={}, emit=lambda *a: None,
                           hub=SimpleNamespace(send_threadsafe=lambda msg: None))
    loop = VoiceLoop(dash)
    loop._remote[loop.HEADLESS] = _Remote(replies.append, False)
    loop._turns.add(loop.HEADLESS)
    loop._reap_dead_turns()
    assert not replies and loop.HEADLESS in loop._turns
    fail = {"type": "turn.failed", "error": {"message": "model refused"}}
    loop._hl_proc = SimpleNamespace(stdout=io.StringIO(json.dumps(fail)), stderr=io.StringIO(),
                                    wait=lambda: None, returncode=1)
    loop._headless_read(get("codex"), loop._hl_proc, "", "key")
    assert len(replies) == 1 and "model" in replies[0]
    assert not loop._turns


def test_local_status_does_not_interrupt_phone_turn_or_start_a_model():
    loop = VoiceLoop(SimpleNamespace(focused_cwd=lambda: "/projects/atlas"))
    loop._remote[loop.HEADLESS] = pending = _Remote(lambda _: None, False)
    replies = []
    assert loop.submit_remote("What project is open?", replies.append)
    assert replies == ["The focused folder is atlas."]
    assert loop._remote[loop.HEADLESS] is pending
    assert not loop._local_answer("What project is open? Then run tests.")


def test_a_driver_refusal_is_an_answer_and_any_other_error_still_raises(monkeypatch):
    from leel.voice import control_map

    driver = control_map.Driver()
    driver.proc = type("P", (), {"poll": lambda self: None})()
    replies = iter([dict(isError=True, structuredContent={"effect": "refused", "code": "window_not_key"}),
                    dict(isError=True, structuredContent={"error": "boom"})])
    monkeypatch.setattr(driver, "_rpc", lambda *a, **k: next(replies))
    monkeypatch.setattr(driver, "close", lambda: None)
    assert driver("hotkey", {})["code"] == "window_not_key"
    with pytest.raises(RuntimeError):
        driver("hotkey", {})
    if driver.timer:
        driver.timer.cancel()
