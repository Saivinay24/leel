import socket
import subprocess
import sys
import os
import time

import pytest

from leel.voice import settings, memory_ctl


def test_busy_port_keeps_running_window(tmp_path):
    pytest.importorskip("aiohttp")
    state = tmp_path / "state"
    state.mkdir()
    (state / "port").write_text("1234")
    (state / "local-token").write_text("previous")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = str(listener.getsockname()[1])
        result = subprocess.run(
            [sys.executable, "-m", "leel", "voice", "--browser", "--no-voice",
             "--no-usage-probe", "--port", port],
            env=dict(os.environ, HOME=str(tmp_path), LEEL_VOICE_HOME=str(state),
                     PATH=str(tmp_path)), capture_output=True, text=True, timeout=10)
    assert result.returncode and "leel on" not in result.stdout
    assert port in result.stderr and "Traceback" not in result.stderr
    assert (state / "port").read_text() == "1234"
    assert (state / "local-token").read_text() == "previous"


@pytest.mark.parametrize("data", ["null", "[]", '"broken"'])
def test_wrong_config_shape(tmp_path, monkeypatch, data):
    path = tmp_path / "config.json"
    path.write_text(data)
    monkeypatch.setattr(settings, "CONFIG", path)
    monkeypatch.setattr(settings, "VOICE_CONFIG", path)
    monkeypatch.setattr(memory_ctl, "CONFIG", path)
    assert settings.load_defaults() == settings.DEFAULTS
    assert settings.load_voice()["speed"] == 1.06
    assert memory_ctl.load_config()["cadence"] == memory_ctl.DEFAULT_CADENCE
    assert settings.save_defaults({"agent": "codex"})["agent"] == "codex"


def test_corrupt_first_run_state(tmp_path, monkeypatch):
    from leel.voice import setup_ctl
    path = tmp_path / "setup.json"
    monkeypatch.setattr(setup_ctl, "STATE_FILE", path)
    for text in ("null", "[]", '{"done":null,"dismissed":"no"}'):
        path.write_text(text)
        state = setup_ctl.load()
        assert state["done"] == [] and state["dismissed"] is False


def test_quick_restart_keeps_its_port(tmp_path):
    """A phone is paired to one port. Quitting and reopening Leel must not lose it."""
    pytest.importorskip("aiohttp")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = dict(os.environ, HOME=str(tmp_path), LEEL_VOICE_HOME=str(tmp_path / "state"), PATH=str(tmp_path))
    for _ in range(2):
        server = subprocess.Popen([sys.executable, "-m", "leel", "voice", "--browser", "--no-voice",
                                   "--no-usage-probe", "--port", str(port)], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                assert server.poll() is None, server.stderr.read()
                try:
                    page = socket.create_connection(("127.0.0.1", port), timeout=2)
                    break
                except OSError:
                    time.sleep(.1)
            else:
                pytest.fail("the window never opened")
            with page:  # Leel closes first, which is what holds a port afterwards
                page.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
                reply = b"".join(iter(lambda: page.recv(65536), b""))
                assert reply.startswith(b"HTTP/1.1")
        finally:
            server.kill()
            server.wait(5)
            server.stderr.close()
