"""The first hour, as a stranger lives it (eval/FIRST_HOUR-2026-11-30.md).

Each test here is a friction found by walking the README in a sandbox HOME
with an installed wheel, and each failed before its fix.
"""
import json
import os
import time
from pathlib import Path

import pytest

from leel import backfill, capture, onboard


def _transcript(path: Path, iso: str, text: str = "the launch is on March 14") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    recs = [
        {"type": "session-owner", "sessionId": path.stem},
        {"type": "user", "timestamp": iso, "cwd": "/tmp/tidepool",
         "message": {"role": "user", "content": text + " " + "x" * 4200}},
        {"type": "assistant", "timestamp": iso,
         "message": {"role": "assistant", "content": [{"type": "text", "text": "noted"}]}},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    return path


# ---- backfilled history keeps its own dates ---------------------------------

def test_a_capture_is_dated_by_the_session_not_by_the_day_of_the_backfill(tmp_path):
    t = _transcript(tmp_path / "p" / "aaaabbbb-1.jsonl", "2026-03-02T12:00:00.000Z")
    out = capture.write_session(tmp_path / "vault", str(t))
    assert out.name == "2026-03-02-aaaabbbb.md"
    assert "date: 2026-03-02" in out.read_text()


def test_backfilled_sessions_sort_in_the_order_they_happened(tmp_path):
    """Consolidation reads sources in filename order. With every capture
    stamped today, "moved to April 2" could be read before "March 14" purely
    because of two random session ids."""
    late = _transcript(tmp_path / "p" / "00000000-late.jsonl", "2026-03-09T09:00:00Z",
                       "launch moved to April 2")
    early = _transcript(tmp_path / "p" / "ffffffff-early.jsonl", "2026-03-01T09:00:00Z")
    v = tmp_path / "vault"
    a = capture.write_session(v, str(late))
    b = capture.write_session(v, str(early))
    assert sorted([a.name, b.name]) == [b.name, a.name]


def test_a_transcript_without_timestamps_falls_back_to_its_mtime(tmp_path):
    t = tmp_path / "p" / "cccc0000.jsonl"
    t.parent.mkdir(parents=True)
    t.write_text(json.dumps({"type": "user", "message": {"content": "hello there"}}) + "\n")
    stamp = time.mktime((2026, 5, 4, 12, 0, 0, 0, 0, -1))
    os.utime(t, (stamp, stamp))
    assert capture.session_date(str(t)) == "2026-05-04"


# ---- running backfill twice does not re-queue what was already learned ------

def test_a_second_backfill_does_not_reset_consolidated_sessions(tmp_path, monkeypatch):
    projects = tmp_path / ".claude" / "projects"
    _transcript(projects / "-tmp-tidepool" / "abcd1234-0000.jsonl", "2026-03-02T12:00:00Z")
    monkeypatch.setattr(backfill, "PROJECTS", projects)
    vault = tmp_path / "vault"

    first = backfill.run(vault, apply=True)
    assert len(first["written"]) == 1
    cap = first["written"][0]
    cap.write_text(cap.read_text().replace("consolidated: false", "consolidated: true"))

    second = backfill.run(vault, apply=True)
    assert second["written"] == [] and second["already"] == 1
    assert "consolidated: true" in cap.read_text(), \
        "re-capturing queued an already-distilled session for another model call"


def test_backfill_next_steps_are_commands_an_installed_user_can_run(tmp_path, monkeypatch, capsys):
    projects = tmp_path / ".claude" / "projects"
    _transcript(projects / "-tmp-tidepool" / "abcd1234-0000.jsonl", "2026-03-02T12:00:00Z")
    monkeypatch.setattr(backfill, "PROJECTS", projects)
    monkeypatch.setattr("leel.config.IS_SOURCE_CHECKOUT", False)
    assert backfill.main(["--apply", "--vault", str(tmp_path / "vault")]) == 0
    out = capsys.readouterr().out
    assert "python3 -m leel" not in out, "a venv's python3 may be another interpreter"
    assert "leel consolidate" in out
    assert "verify" not in out, "`leel verify` refuses to run outside a clone"
    assert str(tmp_path / "vault") in out, "say where the vault is"
    assert "—" not in out


# ---- the ten questions without the repo ------------------------------------

def test_onboard_template_writes_the_ten_questions_for_a_pip_install(tmp_path, capsys):
    """`cp docs/QUICKSTART.md` is a dead end: docs/ is not in the wheel."""
    path = tmp_path / "my-answers.md"
    assert onboard.main(["--template", str(path)]) == 0
    sections = onboard.parse_answers(path.read_text())
    assert sum(len(s["questions"]) for s in sections) == 10
    assert not any(q["answered"] for s in sections for q in s["questions"])
    filled = path.read_text().replace("\nskip\n", "\nI am Marta, I build Tidepool.\n", 1)
    path.write_text(filled)
    answered = [q for s in onboard.parse_answers(path.read_text())
                for q in s["questions"] if q["answered"]]
    assert len(answered) == 1


def test_onboard_template_never_overwrites_answers(tmp_path):
    path = tmp_path / "my-answers.md"
    path.write_text("my real answers")
    assert onboard.main(["--template", str(path)]) == 1
    assert path.read_text() == "my real answers"


# ---- doctor: is memory wired into Claude Code, and only once? ---------------

def _claude_home(tmp_path, plugin=False, user_hooks=False):
    home = tmp_path / ".claude"
    (home / "plugins").mkdir(parents=True)
    settings = {}
    if plugin:
        settings["enabledPlugins"] = {"leel@leel": True}
        (home / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"version": 2, "plugins": {"leel@leel": [{"scope": "user"}]}}))
    if user_hooks:
        settings["hooks"] = {"Stop": [{"hooks": [{"type": "command",
                                                  "command": "python3 -m leel hook"}]}]}
    (home / "settings.json").write_text(json.dumps(settings))
    return home


def _project(tmp_path, hooks=False):
    proj = tmp_path / "proj"
    (proj / ".claude").mkdir(parents=True)
    if hooks:
        (proj / ".claude" / "settings.json").write_text(json.dumps(
            {"hooks": {"Stop": [{"hooks": [{"type": "command",
                                            "command": "LEEL_DIR=x python3 -m leel hook"}]}]}}))
    return proj


def test_doctor_says_when_memory_is_not_wired_at_all(tmp_path, monkeypatch):
    from leel.voice import health
    monkeypatch.setattr(health.shutil, "which", lambda b: "/bin/" + b)
    monkeypatch.setattr(health, "CLAUDE_HOME", _claude_home(tmp_path))
    r = health.check_wiring(_project(tmp_path))
    assert r["ok"] is False and r["level"] == "bad"
    assert "claude plugin install leel@leel" in r["fix"] and "leel init" in r["fix"]


def test_doctor_names_the_plugin_and_project_hooks(tmp_path, monkeypatch):
    from leel.voice import health
    monkeypatch.setattr(health, "CLAUDE_HOME", _claude_home(tmp_path, plugin=True))
    assert health.check_wiring(_project(tmp_path))["ok"] is True

    monkeypatch.setattr(health, "CLAUDE_HOME", _claude_home(tmp_path / "b"))
    r = health.check_wiring(_project(tmp_path / "b", hooks=True))
    assert r["ok"] is True and "this project only" in r["detail"]


def test_doctor_flags_plugin_and_hooks_wired_twice(tmp_path, monkeypatch):
    from leel.voice import health
    monkeypatch.setattr(health, "CLAUDE_HOME", _claude_home(tmp_path, plugin=True))
    r = health.check_wiring(_project(tmp_path, hooks=True))
    assert r["ok"] is False and "twice" in r["detail"]
    assert "claude plugin disable leel@leel" in r["fix"]


def test_mem_init_warns_when_the_plugin_already_wires_claude(tmp_path, monkeypatch, capsys):
    from leel import agents
    from leel.voice import health
    monkeypatch.setattr(health, "CLAUDE_HOME", _claude_home(tmp_path, plugin=True))
    proj = _project(tmp_path)
    assert agents.main(["claude", "--project", str(proj),
                        "--vault", str(tmp_path / "vault")]) == 0
    assert "run every event" in capsys.readouterr().out



def test_auto_init_skips_claude_when_the_plugin_already_wires_it(tmp_path, monkeypatch, capsys):
    """The window's Setup runs `leel init` with no agent named. On a machine
    where install.sh already installed the plugin, writing project hooks too
    made every event run twice. Auto-detect now leaves Claude to the plugin;
    naming `claude` explicitly still writes (and warns), as before."""
    from leel import agents
    from leel.voice import health
    monkeypatch.setattr(health, "CLAUDE_HOME", _claude_home(tmp_path, plugin=True))
    monkeypatch.setattr(agents, "detect", lambda: ["claude"])
    proj = _project(tmp_path)
    assert agents.main(["--project", str(proj), "--vault", str(tmp_path / "vault")]) == 0
    out = capsys.readouterr().out
    assert not (proj / ".claude" / "settings.json").exists(), "auto init wrote hooks next to the plugin"
    assert "leel@leel" in out and "skipped" in out


# ---- doctor: a window-only install is not a broken voice install ------------

def test_no_voice_extra_means_no_red_speech_models_row(monkeypatch):
    from leel.voice import health, models
    monkeypatch.setattr(health, "voice_extra_installed", lambda: False)
    real = models.status
    monkeypatch.setattr(models, "status", lambda *a, **k: {
        **real(*a, **k), "ready": False, "missingBytes": 365_000_000,
        "items": [{"name": "kokoro-v1.0.onnx", "present": False}]})
    for check in (health.check_voice_models, health.check_mic):
        r = check()
        assert r["ok"] is None, f"{r['name']} is red on a supported install"
        assert 'leel[voice]' in r["fix"]
        assert "ModuleNotFoundError" not in r["detail"]


def test_with_the_voice_extra_missing_weights_are_still_a_failure(monkeypatch, tmp_path):
    from leel.voice import health, models
    monkeypatch.setattr(health, "voice_extra_installed", lambda: True)
    real = models.status
    monkeypatch.setattr(models, "status", lambda *a, **k: {
        **real(*a, **k), "ready": False, "missingBytes": 365_000_000,
        "items": [{"name": "kokoro-v1.0.onnx", "present": False}]})
    r = health.check_voice_models()
    assert r["ok"] is False and "leel models" in r["fix"]
    assert "—" not in r["detail"]


# ---- backfill does not feed Leel its own extractor calls ---------------------

def test_backfill_skips_mems_own_extractor_and_probe_transcripts(tmp_path, monkeypatch):
    """Found live: after one `leel consolidate`, the next backfill captured
    the extractor's `claude -p` sessions (prompt + an embedded earlier
    session) as new sessions, for the next pass to extract all over again."""
    from leel.consolidate import EXTRACT_PROMPT, PROBE_PROMPT
    projects = tmp_path / ".claude" / "projects" / "-home"
    _transcript(projects / "11111111-x.jsonl", "2026-03-02T12:00:00Z",
                EXTRACT_PROMPT % ("2026-03-01-abcd1234", "(none)", "### user\n\nhi"))
    _transcript(projects / "22222222-x.jsonl", "2026-03-02T12:00:00Z", PROBE_PROMPT)
    _transcript(projects / "33333333-x.jsonl", "2026-03-02T12:00:00Z",
                "please extract the config loader into its own module")
    monkeypatch.setattr(backfill, "PROJECTS", projects.parent)
    res = backfill.run(tmp_path / "vault", apply=True)
    assert [p.name[-11:] for p in res["written"]] == ["33333333.md"]


# ---- approving drafts installs the person's words, not our instructions ----

def _sections(answer_identity: bool):
    from leel.voice.interview import render_markdown
    answers = {"1": "Tidepool, a tide forecast API. I am Marta Kovac."}
    if answer_identity:
        answers["8"] = "Em dashes. Never use them."
    return onboard.parse_answers(render_markdown(answers, "t"))


def test_approved_identity_does_not_carry_the_drafting_instructions(tmp_path):
    """identity.md loads into every session, and the draft's note ends with
    "Until you do, identity.md is untouched", false once installed."""
    v = tmp_path / "vault"
    onboard.draft_identity(v, _sections(True), "a.md")
    onboard.approve_identity(v)
    installed = (v / "identity.md").read_text()
    assert "Em dashes. Never use them." in installed
    assert "Until you do" not in installed and "--approve-identity" not in installed
    assert "draft-note" not in installed


def test_a_draft_with_no_answered_sections_is_not_installed(tmp_path):
    v = tmp_path / "vault"
    onboard.draft_identity(v, _sections(False), "a.md")
    lines = onboard.approve_identity(v)
    assert not (v / "identity.md").exists()
    assert any("no answered sections" in line for line in lines)


def test_doctor_does_not_call_a_skipped_option_a_failure(monkeypatch, capsys):
    """A first install with Free and no speech models is healthy, and says so."""
    from leel.voice import cli, health, models
    monkeypatch.setattr(health.shutil, "which", lambda b: "/bin/opencode" if b == "opencode" else None)
    monkeypatch.setattr(health, "_plugin_enabled", lambda: "")
    monkeypatch.setattr(health, "_mem_hooks_in", lambda f: False)
    monkeypatch.setattr(health, "voice_extra_installed", lambda: True)
    monkeypatch.setattr(models, "status", lambda: dict(
        ready=False, missingBytes=1e6, items=[dict(name="a.onnx", present=False)]))
    checks = (health.check_claude, health.check_wiring, health.check_voice_models)
    monkeypatch.setattr(health, "CHECKS", checks)
    assert cli.main_doctor([]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "all clear" in out and "You can skip it" in out
    monkeypatch.setattr(health.shutil, "which", lambda b: None)
    assert cli.main_doctor([]) == 1  # no agent at all is a real problem
    assert "FAIL Claude Code" in capsys.readouterr().out
