"""Launch fixes: voice size tiers, the offline voice list, the engine upgrade,
no surprise Automation prompt, the menu's default tab, clickable answers."""
import json
from pathlib import Path

from leel.voice import models, settings, health

UI = Path(__file__).resolve().parents[1] / "leel" / "voice" / "ui"


def _size(tmp_path, monkeypatch, size):
    cfg = tmp_path / "voice.json"
    cfg.write_text(json.dumps({"size": size}))
    monkeypatch.setattr("leel.voice.paths.VOICE_CONFIG", cfg)
    return cfg


def test_each_size_downloads_what_it_says(tmp_path, monkeypatch):
    names = lambda s: {a.name for a in models.wanted(s)}
    assert "kokoro-v1.0.onnx" in names("best")
    assert "kokoro-v1.0.int8.onnx" in names("small")
    assert "kokoro-v1.0.onnx" not in names("small")
    assert not any(n.startswith("kokoro") or n.startswith("voices") for n in names("system"))
    sizes = {o["id"]: o["bytes"] for o in models.size_options()}
    assert sizes["system"] < sizes["small"] < sizes["best"]


def test_status_follows_the_chosen_size(tmp_path, monkeypatch):
    _size(tmp_path, monkeypatch, "small")
    st = models.status(tmp_path / "m")
    assert st["size"] == "small"
    assert {i["name"] for i in st["items"]} == {a.name for a in models.wanted("small")}
    assert st["totalBytes"] == sum(a.size for a in models.wanted("small"))


def test_unknown_size_is_best(tmp_path, monkeypatch):
    _size(tmp_path, monkeypatch, "huge")
    assert models.size_choice() == "best"


def test_voice_list_is_real_before_the_download(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "MODELS_DIR", tmp_path)        # nothing here
    ids = {v["id"] for v in settings.available_voices()}
    assert len(ids) == 54 and set(settings.SUGGESTED_VOICES) <= ids


def test_size_is_saved(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "VOICE_CONFIG", tmp_path / "voice.json")
    assert settings.save_voice({"size": "small"})["size"] == "small"
    assert settings.save_voice({"size": "nonsense"})["size"] == "small"


def test_kokoro_ready_respects_the_mac_voice_choice(tmp_path):
    from leel.voice.tts import kokoro_ready
    (tmp_path / "voices-v1.0.bin").write_bytes(b"x")
    (tmp_path / "kokoro-v1.0.int8.onnx").write_bytes(b"x")
    cfg = tmp_path / "voice.json"
    cfg.write_text(json.dumps({"size": "small"}))
    assert kokoro_ready(tmp_path, cfg)
    cfg.write_text(json.dumps({"size": "system"}))
    assert not kokoro_ready(tmp_path, cfg)


def test_the_system_voice_is_swapped_out_once_models_arrive(monkeypatch):
    from leel.voice import voice_loop
    from leel.voice.tts import SayTTS

    class Spk:
        engine = SayTTS()
        half_duplex = True

    class Fake:
        pass

    v = voice_loop.VoiceLoop.__new__(voice_loop.VoiceLoop)
    v.speaker = Spk()
    made = Fake()
    monkeypatch.setattr("leel.voice.tts.kokoro_ready", lambda *a: True)
    monkeypatch.setattr(voice_loop.VoiceLoop, "_make_engine", lambda self: made)
    v._upgrade_voice()
    assert v.speaker.engine is made and v.speaker.half_duplex is False


def test_health_never_probes_automation_while_hands_are_off(monkeypatch):
    from leel.voice import act, hands
    monkeypatch.setattr(hands, "enabled", lambda: False)
    called = []
    monkeypatch.setattr(act, "osa", lambda *a, **k: called.append(a) or (True, ""))
    r = health.check_hands()
    assert not called and r["ok"] is None


def test_menu_opens_on_a_tab_that_exists():
    js = (UI / "app.js").read_text()
    html = (UI / "index.html").read_text()
    import re
    tab = re.search(r'let menuTab = "(\w+)"', js).group(1)
    assert f'data-tab="{tab}"' in html


def test_show_everything_is_gone():
    for f in ("app.js", "index.html", "style.css"):
        assert "opt-everything" not in (UI / f).read_text()


def test_terminal_menus_get_buttons():
    js = (UI / "app.js").read_text()
    assert "readMenu()" in js and "pane-choices" in js and "choose(n)" in js


def test_nothing_downloads_in_the_background():
    """GPU copies come with the Get them button, never from engine startup."""
    src = Path(__file__).resolve().parents[1] / "leel" / "voice"
    for f in ("tts.py", "stt.py"):
        assert "gpu.prefetch(" not in (src / f).read_text(), f


def test_one_transcriber_per_machine(monkeypatch):
    from leel.voice import gpu
    monkeypatch.setattr(models, "_gpu_ok", lambda m: True)
    assert models._whisper_repo("small") == gpu.WHISPER_REPO["small"]
    monkeypatch.setattr(models, "_gpu_ok", lambda m: False)
    assert models._whisper_repo("small") == models.WHISPER_REPO["small"]


def test_best_counts_the_gpu_voice_where_it_runs(monkeypatch):
    monkeypatch.setattr(models, "_gpu_ok", lambda m: True)
    with_gpu = {o["id"]: o["bytes"] for o in models.size_options()}["best"]
    monkeypatch.setattr(models, "_gpu_ok", lambda m: False)
    without = {o["id"]: o["bytes"] for o in models.size_options()}["best"]
    assert with_gpu - without == models.GPU_KOKORO_BYTES
