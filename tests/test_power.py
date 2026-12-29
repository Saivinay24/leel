"""First run against scripted CLI status reports and disposable settings."""
from types import SimpleNamespace

import pytest

from leel.voice import hands, settings, setup_ctl


@pytest.mark.parametrize("installed, expected", [
    ({}, "opencode"),
    ({"claude": True}, "claude"),
    ({"codex": True}, "codex"),
    ({"opencode": True}, "opencode"),
    ({"claude": False, "codex": False}, "opencode"),
    ({"claude": False, "codex": True}, "codex"),
    ({"opencode": True, "claude": True, "codex": True}, "claude"),
])
def test_provider_suggestion(tmp_path, monkeypatch, installed, expected):
    monkeypatch.setattr(settings, "CONFIG", tmp_path / "defaults")
    monkeypatch.setattr(setup_ctl, "status", lambda: {"needed": True})
    monkeypatch.setattr(hands, "driver", lambda: "")
    monkeypatch.setattr(setup_ctl.shutil, "which", lambda name: name if name in installed else None)

    def probe(args, **kwargs):
        assert args in (["claude", "auth", "status", "--json"], ["codex", "login", "status"])
        ok = installed[args[0]]
        if args[0] == "claude":
            return SimpleNamespace(stdout='{"loggedIn": %s}' % str(ok).lower(), returncode=int(not ok))
        return SimpleNamespace(stdout="", stderr="Logged in using ChatGPT" if ok else "Not logged in",
                               returncode=int(not ok))

    monkeypatch.setattr(setup_ctl.subprocess, "run", probe)
    p = setup_ctl.window_status()["power"]
    assert p["selected"] == expected
    assert p["first"] and not p["web"]
    for name, state in p["agents"].items():
        assert state == ("missing" if name not in installed else
                         "ready" if installed[name] else "signed out")
    assert not settings.CONFIG.exists()
    settings.save_defaults({"voiceAgent": expected, "agent": expected})
    assert not setup_ctl.window_status()["power"]["first"]


def test_unknown_login_is_never_reported_as_ready(monkeypatch):
    monkeypatch.setattr(setup_ctl.shutil, "which", lambda name: name)
    monkeypatch.setattr(setup_ctl.subprocess, "run",
                        lambda *a, **kw: SimpleNamespace(stdout="ok", stderr="", returncode=0))
    assert setup_ctl._availability("claude") == setup_ctl._availability("codex") == "unknown"


def test_web_consent_is_explicit_and_revoked_on_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CONFIG", tmp_path / "defaults")
    save = settings.save_defaults
    assert not save({"voiceAgent": "opencode"})["driveWeb"]
    assert not save({"voiceAgent": "opencode", "driveWeb": "yes"})["driveWeb"]
    assert save({"voiceAgent": "opencode", "driveWeb": True})["driveWeb"]
    assert save({"model": "haiku"})["driveWeb"]
    assert not save({"voiceAgent": "codex", "driveWeb": True})["driveWeb"]
    assert save({})["webSites"] == ["chatgpt"]
    assert save({"webSites": ["gemini", "nope", "chatgpt", "gemini"]})["webSites"] == ["gemini", "chatgpt"]
    assert save({"webSites": []})["webSites"] == ["gemini", "chatgpt"]      # never none
    assert save({"webSites": "grok"})["webSites"] == ["gemini", "chatgpt"]
    assert not save({"voiceAgent": "opencode"})["driveWeb"]


def test_mic_worker_waits_for_first_hold(monkeypatch):
    from threading import Event
    from leel.voice import tts, voice_loop

    opened = Event()
    loop = voice_loop.VoiceLoop(SimpleNamespace(emit=lambda *args: None))
    monkeypatch.setattr(tts, "Speaker", lambda engine: None)
    monkeypatch.setattr(loop, "_make_engine", lambda: None)
    monkeypatch.setattr(loop, "attach_voice_pane", lambda: None)
    monkeypatch.setattr(loop.watcher, "start", lambda: None)
    monkeypatch.setattr(loop, "_tick_run", lambda: None)
    monkeypatch.setattr(loop, "_mic_run", opened.set)
    loop.start()
    assert loop._mic_thread.ident is None
    loop.set_ptt(True)
    assert opened.wait(timeout=1)
    loop.set_ptt(False)


def test_missing_explicit_agent_does_not_route_elsewhere(monkeypatch):
    from leel import adapters
    from leel.voice.voice_loop import VoiceLoop

    monkeypatch.setattr(settings, "load_defaults", lambda: {"voiceAgent": "codex"})
    monkeypatch.setattr(type(adapters.get("codex")), "installed", lambda self: False)
    monkeypatch.setattr(adapters, "default_voice_agent", lambda: "claude")
    assert VoiceLoop(None).voice_agent() == "codex"


def test_setup_offers_only_known_provider_commands():
    command = setup_ctl.provider_command
    assert command("claude", "login") == "claude auth login"
    assert command("codex", "login") == "codex login"
    for name in ("claude", "codex", "opencode"):
        assert command(name, "install").startswith("npm i -g ")
    assert hands.PINNED in command("driver", "install")
    assert not command("opencode", "login")
    assert not command("codex; echo bad", "login")
    assert not command("claude", "shell")


def test_mac_permission_panels_open_individually(monkeypatch):
    opened = []
    monkeypatch.setattr(setup_ctl.subprocess, "Popen", opened.append)
    monkeypatch.setattr(hands, "driver", lambda: "")
    assert setup_ctl.drive_access("screen") == {"driver": False}
    monkeypatch.setattr(hands, "driver", lambda: "fake")
    permissions = {"accessibility": False, "screen": False}
    monkeypatch.setattr(hands, "permissions", lambda: permissions)
    assert setup_ctl.drive_access() == dict(permissions, driver=True)
    setup_ctl.drive_access("unknown")
    assert not opened
    setup_ctl.drive_access("accessibility")
    assert len(opened) == 1 and opened[0][-1].endswith("Privacy_Accessibility")
    permissions["accessibility"] = True
    setup_ctl.drive_access("accessibility")
    assert len(opened) == 1
    setup_ctl.drive_access("screen")
    assert len(opened) == 2 and opened[1][-1].endswith("Privacy_ScreenCapture")


def test_nothing_installed_and_no_node_still_has_one_next_step(tmp_path, monkeypatch):
    """The window needs to know npm is missing to offer "Get Node.js" first."""
    monkeypatch.setattr(settings, "CONFIG", tmp_path / "defaults")
    monkeypatch.setattr(setup_ctl, "status", lambda: {"needed": True})
    monkeypatch.setattr(hands, "driver", lambda: "")
    monkeypatch.setattr(setup_ctl.shutil, "which", lambda name: None)
    p = setup_ctl.window_status()["power"]
    assert set(p["agents"].values()) == {"missing"}
    assert p["first"] and not p["npm"] and not p["driver"] and not p["web"]
    monkeypatch.setattr(setup_ctl.shutil, "which", lambda name: name if name == "npm" else None)
    assert setup_ctl.window_status()["power"]["npm"]


def test_sign_in_checks_run_side_by_side(tmp_path, monkeypatch):
    """Two slow CLIs must not add up while the person reads "Checking"."""
    from threading import Barrier
    both = Barrier(2, timeout=5)
    monkeypatch.setattr(settings, "CONFIG", tmp_path / "defaults")
    monkeypatch.setattr(setup_ctl, "status", lambda: {"needed": True})
    monkeypatch.setattr(hands, "driver", lambda: "")
    monkeypatch.setattr(setup_ctl.shutil, "which", lambda name: name)

    def probe(args, **kwargs):
        both.wait()         # raises unless claude and codex are probed together
        if args[0] == "claude":
            return SimpleNamespace(stdout='{"loggedIn": false}', returncode=1)
        return SimpleNamespace(stdout="Logged in using ChatGPT", stderr="", returncode=0)

    monkeypatch.setattr(setup_ctl.subprocess, "run", probe)
    p = setup_ctl.window_status()["power"]
    assert p["agents"] == {"claude": "signed out", "codex": "ready", "opencode": "ready"}
    assert p["selected"] == "codex"


def test_the_question_is_drawn_before_anything_else(tmp_path, monkeypatch):
    """A fresh install gets the first-run page; a made choice or "no" does not."""
    import asyncio
    pytest.importorskip("aiohttp")
    from leel.voice import server

    monkeypatch.setattr(settings, "CONFIG", tmp_path / "defaults")
    monkeypatch.setattr(setup_ctl, "STATE_FILE", tmp_path / "setup.json")
    monkeypatch.setattr(setup_ctl, "ensure_state", lambda: None)
    dash = SimpleNamespace(is_remote=lambda req: False)
    page = lambda: asyncio.run(server.Dashboard._index(dash, None)).text

    assert '<body class="driving first-run">' in page()
    settings.save_defaults({"voiceAgent": "opencode", "agent": "opencode"})
    assert '<body class="driving">' in page()
    settings.CONFIG.unlink()
    setup_ctl.dismiss()
    assert '<body class="driving">' in page()
