"""Phone access: who gets in, what they reach, and that answers come back."""
from __future__ import annotations

import time

import pytest

from leel.voice import phone, telegram
from leel.voice.voice_loop import VoiceLoop

TOKEN = "123456789:" + "A" * 35


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "CONFIG", tmp_path / "phone.json")
    monkeypatch.setenv("LEEL_TELEGRAM_TOKEN", TOKEN)


# ---- pairing --------------------------------------------------------------------

def test_pairing_needs_the_right_fresh_code_once():
    code = phone.new_pair_code()
    assert not phone.try_pair(7, "000000" if code != "000000" else "111111")
    assert phone.try_pair(7, code, "Ada")
    assert phone.is_allowed(7)
    assert not phone.try_pair(8, code)                 # single use
    assert not phone.is_allowed(8)


def test_expired_code_fails(monkeypatch):
    code = phone.new_pair_code()
    later = time.time() + phone.PAIR_TTL_S + 5
    monkeypatch.setattr(phone.time, "time", lambda: later)
    assert not phone.try_pair(7, code)


def test_lock_blocks_and_rotates_the_web_token():
    phone.try_pair(7, phone.new_pair_code())
    tok = phone.web_token()
    assert phone.web_token_ok(tok)
    phone.lock()
    assert not phone.is_allowed(7)
    assert not phone.web_token_ok(tok)


def test_config_is_private():
    phone.update(enabled=True)
    assert oct(phone.CONFIG.stat().st_mode & 0o777) == "0o600"


def test_token_shape():
    assert phone.looks_like_token(TOKEN)
    assert not phone.looks_like_token("hello")


# ---- the bridge -----------------------------------------------------------------

class Pty:
    def __init__(self):
        self.alive, self.wrote = True, []

    def write(self, b):
        self.wrote.append(b)

    def scrollback(self):
        return b"\x1b[1mDo you want to proceed?\x1b[0m\r\n 1. Yes\r\n 2. No\r\n"


class Pane:
    def __init__(self, pid="p1", title="clone"):
        self.id, self.title, self.cwd, self.pty = pid, title, "/tmp/x", Pty()


class Panes:
    def __init__(self):
        self.p = Pane()
        self.target_set = None

    def target_pane(self):
        return self.p

    def info(self):
        return [{"id": "p1", "title": "clone", "shortCwd": "x", "state": "idle", "voice": True},
                {"id": "p2", "title": "api", "shortCwd": "api", "state": "blocked", "voice": False}]

    def set_voice_target(self, pid):
        self.target_set = pid


class Voice:
    def __init__(self):
        self.asked, self.on_blocked, self.state = [], [], "listening"

    def submit_remote(self, text, sink, speak_on_mac=False, progress=None):
        self.asked.append(text)
        sink(f"answer to {text}")
        return True

    def attach_target_pane(self):
        pass


class Hub:
    def send_threadsafe(self, m):
        pass


class Dash:
    def __init__(self):
        self.panes, self.voice, self.hub = Panes(), Voice(), Hub()
        self.phone_url = ""


@pytest.fixture
def bridge(monkeypatch):
    b = telegram.TelegramBridge(Dash(), token=TOKEN, api="http://fake")
    b.sent = []
    monkeypatch.setattr(b, "send", lambda chat, text, buttons=None: b.sent.append((chat, text, buttons)))
    monkeypatch.setattr(b, "typing", lambda chat: None)
    monkeypatch.setattr(telegram.threading, "Thread", Inline)
    return b


class Inline:
    """Run "threads" immediately, so the round trip is synchronous in tests."""

    def __init__(self, target=None, args=(), daemon=None, name=None):
        self.t, self.a = target, args

    def start(self):
        if getattr(self.t, "__name__", "") != "keep_typing":
            self.t(*self.a)


def msg(uid, text="", chat_type="private", **extra):
    return {"update_id": 1, "message": {"from": {"id": uid, "first_name": "Ada"},
                                        "chat": {"id": uid, "type": chat_type},
                                        "text": text, **extra}}


def test_strangers_get_silence(bridge):
    bridge.handle(msg(99, "hi"))
    bridge.handle(msg(99, "/start 123456"))
    assert bridge.sent == [] and bridge.ignored == 2
    assert bridge.dash.voice.asked == []


def test_groups_are_never_answered(bridge):
    phone.try_pair(7, phone.new_pair_code())
    bridge.handle(msg(7, "hi", chat_type="group"))
    assert bridge.sent == []


def test_pair_by_start_link_then_talk(bridge):
    code = phone.new_pair_code()
    bridge.handle(msg(7, f"/start {code}"))
    assert "Paired" in bridge.sent[-1][1]
    bridge.handle(msg(7, "what am I building?"))
    assert bridge.dash.voice.asked == ["what am I building?"]
    assert bridge.sent[-1][1] == "answer to what am I building?"


def test_voice_note_is_heard_and_answered_with_voice(bridge, monkeypatch, tmp_path):
    phone.try_pair(7, phone.new_pair_code())
    f = tmp_path / "n.ogg"; f.write_bytes(b"x")
    monkeypatch.setattr(bridge, "download", lambda fid, suf: str(f))
    import leel.voice.phone_audio as pa
    monkeypatch.setattr(pa, "hear", lambda path, voice=None: "open the plan")
    monkeypatch.setattr(pa, "speak", lambda text, voice=None, out_dir=None: "/tmp/r.m4a")
    voiced = []
    monkeypatch.setattr(bridge, "send_voice", lambda chat, path: voiced.append(path))
    bridge.handle(msg(7, voice={"file_id": "F"}))
    assert bridge.sent[0][1] == "heard: open the plan"
    assert bridge.dash.voice.asked == ["open the plan"]
    assert voiced == ["/tmp/r.m4a"]
    assert not f.exists()                             # the recording is not kept


def test_commands(bridge):
    phone.try_pair(7, phone.new_pair_code())
    bridge.handle(msg(7, "/sessions"))
    assert "2. api" in bridge.sent[-1][1] and "<- talking to" in bridge.sent[-1][1]
    bridge.handle(msg(7, "/use 2"))
    assert bridge.dash.panes.target_set == "p2"
    bridge.handle(msg(7, "/keys 1 enter"))
    assert bridge.dash.panes.p.pty.wrote == [b"1", b"\r"]
    bridge.handle(msg(7, "/keys rm"))
    assert "do not know the key" in bridge.sent[-1][1]
    bridge.handle(msg(7, "/screen"))
    assert "Do you want to proceed?" in bridge.sent[-1][1] and "\x1b" not in bridge.sent[-1][1]
    bridge.handle(msg(7, "/stop"))
    assert bridge.dash.panes.p.pty.wrote[-1] == b"\x1b"
    bridge.handle(msg(7, "/lock"))
    assert not phone.is_allowed(7)


def test_blocked_pushes_with_buttons(bridge):
    phone.try_pair(7, phone.new_pair_code())
    bridge.notify_blocked(["api"])
    chat, text, buttons = bridge.sent[-1]
    assert chat == 7 and text == "api needs you." and buttons


def test_buttons_from_a_stranger_do_nothing(bridge, monkeypatch):
    monkeypatch.setattr(bridge, "call", lambda *a, **k: None)
    bridge.handle({"callback_query": {"id": "q", "from": {"id": 99}, "data": "k:1",
                                      "message": {"chat": {"id": 99}}}})
    assert bridge.dash.panes.p.pty.wrote == []


def test_token_never_escapes():
    assert TOKEN not in telegram.scrub(f"https://api.telegram.org/bot{TOKEN}/x failed", TOKEN)


def test_long_answers_are_split():
    parts = telegram.chunks("line\n" * 2000)
    assert len(parts) > 1 and all(len(p) <= telegram.MAX_MSG for p in parts)


# ---- reply routing in the real voice loop -------------------------------------------

class VDash:
    def __init__(self):
        self.events, self.panes, self.hub = [], Panes(), self

    def emit(self, k, v):
        self.events.append((k, v))

    def send_threadsafe(self, m):
        self.events.append(("raw", m))


def test_remote_turn_collects_the_answer_and_keeps_the_mac_quiet(monkeypatch):
    loop = VoiceLoop(VDash())
    spoken = []
    monkeypatch.setattr(loop, "_say", lambda t: spoken.append(t))

    def fake_submit(text):
        loop._on_event("p1", {"kind": "user", "text": text})
        return True
    monkeypatch.setattr(loop, "submit_text", fake_submit)
    got = []
    assert loop.submit_remote("hi", got.append)
    loop._on_event("p1", {"kind": "assistant", "text": "First part."})
    loop._on_event("p1", {"kind": "assistant", "text": "Second part."})
    assert got == []
    loop._on_event("p1", {"kind": "turn_end"})
    assert got == ["First part.\n\nSecond part."]
    assert spoken == []                                   # nobody in the room to hear it


def test_remote_turn_that_never_lands_says_so(monkeypatch):
    loop = VoiceLoop(VDash())
    monkeypatch.setattr(loop, "submit_text", lambda text: False)
    got = []
    assert not loop.submit_remote("hi", got.append)
    assert "did not reach the session" in got[0]


def test_blocked_listeners_fire_once():
    loop = VoiceLoop(VDash())
    seen = []
    loop.on_blocked.append(seen.append)
    loop.set_blocked(["api"])
    loop.set_blocked(["api"])
    assert seen == [["api"]]


def test_the_mac_says_nothing_while_a_phone_call_is_live():
    """Its speakers would reach the phone's mic and be heard as you."""
    dash = VDash()
    loop = VoiceLoop(dash)

    class Spk:
        said = []
        def resume(self): pass
        def speak(self, t): self.said.append(t)
    loop.speaker = Spk()

    class LiveCall:
        closed = False
    dash.call = LiveCall()
    loop._enqueue("reading the config", "progress")
    loop._enqueue("here is the answer", "reply")
    assert Spk.said == []
    dash.call.closed = True
    loop._enqueue("back in the room", "reply")
    assert Spk.said == ["back in the room"]


def test_go_is_the_whole_phone_app_setup_in_one_step(monkeypatch, capsys):
    from leel.voice import phone_cli, tunnel
    calls = []
    monkeypatch.setattr(tunnel, "public_url", lambda port: "")
    monkeypatch.setattr(tunnel, "serve", lambda port: (calls.append(port) or True, "https://mac.tail.ts.net"))
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert phone_cli.main(["go"]) == 0
    out = capsys.readouterr().out
    assert phone.load()["enabled"] and calls == [phone.load()["port"]]
    assert f"https://mac.tail.ts.net/phone?k={phone.web_token()}" in out


def test_go_says_why_when_tailscale_is_not_ready(monkeypatch, capsys):
    from leel.voice import phone_cli, tunnel
    monkeypatch.setattr(tunnel, "public_url", lambda port: "")
    monkeypatch.setattr(tunnel, "serve", lambda port: (False, "Tailscale is installed but not connected."))
    assert phone_cli.main(["go"]) == 1
    assert "not connected" in capsys.readouterr().out


def test_go_keeps_the_login_token_out_of_process_arguments(monkeypatch, capsys):
    """Arguments are readable by every user on the Mac (`ps`); stdin is not."""
    from leel.voice import phone_cli, tunnel
    ran = []

    class Done:
        returncode = 0
    monkeypatch.setattr(tunnel, "public_url", lambda port: "https://mac.tail.ts.net")
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("subprocess.run", lambda argv, **kw: ran.append((argv, kw.get("input"))) or Done())
    assert phone_cli.main(["go"]) == 0
    tok = phone.web_token()
    assert len(ran) == 2 and all(tok not in " ".join(argv) for argv, _ in ran)
    assert all(tok.encode() in data for _, data in ran)          # qrencode and pbcopy both got it on stdin
    assert "Scan this" in capsys.readouterr().out


def test_go_does_not_claim_a_qr_code_that_was_not_drawn(monkeypatch, capsys):
    from leel.voice import phone_cli, tunnel

    class Failed:
        returncode = 1
    monkeypatch.setattr(tunnel, "public_url", lambda port: "https://mac.tail.ts.net")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/qrencode" if name == "qrencode" else None)
    monkeypatch.setattr("subprocess.run", lambda argv, **kw: Failed())
    assert phone_cli.main(["go"]) == 0
    out = capsys.readouterr().out
    assert "Scan this" not in out and "/phone?k=" in out


def test_go_that_fails_leaves_phone_access_as_it_was(monkeypatch, capsys):
    from leel.voice import phone_cli, tunnel
    monkeypatch.setattr(tunnel, "public_url", lambda port: "")
    monkeypatch.setattr(tunnel, "serve", lambda port: (False, "Install Tailscale on this Mac and your phone"))
    assert not phone.load()["enabled"]
    assert phone_cli.main(["go"]) == 1 and not phone.load()["enabled"]      # was off: still off
    phone.update(enabled=True)
    assert phone_cli.main(["go"]) == 1 and phone.load()["enabled"]          # was on: still on


def test_go_says_to_restart_leel_when_it_just_turned_phone_access_on(monkeypatch, capsys):
    from leel.voice import phone_cli, tunnel
    monkeypatch.setattr(tunnel, "public_url", lambda port: "https://mac.tail.ts.net")
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert phone_cli.main(["go"]) == 0
    assert "restart" in capsys.readouterr().out.lower()
    assert phone_cli.main(["go"]) == 0                                       # already on: nothing to restart
    assert "restart" not in capsys.readouterr().out.lower()


def test_phone_help_has_no_em_dash(capsys):
    from leel.voice import phone_cli
    assert phone_cli.main(["help"]) == 0
    assert "\u2014" not in capsys.readouterr().out


@pytest.mark.parametrize("ext,codec,rate", [("webm", "libopus", 48000), ("mp4", "aac", 44100)])
def test_voice_notes_decode_with_the_installed_audio_library(tmp_path, ext, codec, rate):
    """Android records webm, the iPhone mp4. Uses the real library, whose newer
    releases broke the decoder this used to borrow."""
    av = pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    from leel.voice.phone_audio import decode
    path = str(tmp_path / f"note.{ext}")
    x = (0.5 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate) * 32767).astype("int16")
    with av.open(path, "w") as out:
        st = out.add_stream(codec, rate=rate)
        for i in range(0, rate - 960, 960):
            f = av.AudioFrame.from_ndarray(x[i:i + 960].reshape(1, -1), format="s16", layout="mono")
            f.sample_rate, f.pts = rate, i
            for p in st.encode(f):
                out.mux(p)
        for p in st.encode(None):
            out.mux(p)
    got = decode(path, 16000)
    assert abs(len(got) - 16000) < 1600
    freq = np.fft.rfft(got[2000:14000])
    assert abs(int(np.abs(freq).argmax()) * 16000 / 12000 - 440) < 5
