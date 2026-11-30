"""Leel's own model calls must never be captured or injected by Leel's hooks.

Regression for a loop: with a user-level hook installed (the plugin), every
consolidation `claude -p` call fired the Stop hook, was captured as a session,
and the next pass consolidated that capture with another model call.
"""
import json
import os
import stat
import sys
from pathlib import Path

from leel import consolidate, hooks


def test_dispatch_is_silent_when_skip_env_set(tmp_path, monkeypatch):
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}) + "\n")
    called = []
    monkeypatch.setattr(hooks, "stop", lambda *a, **k: called.append("stop"))
    monkeypatch.setattr(hooks, "session_start", lambda *a, **k: called.append("start") or "ID")
    monkeypatch.setattr(hooks, "prompt_submit", lambda *a, **k: called.append("recall") or "BLOCK")
    monkeypatch.setenv(hooks.SKIP_ENV, "1")
    for event in ("SessionStart", "UserPromptSubmit", "Stop"):
        assert hooks.dispatch({"hook_event_name": event, "prompt": "x",
                               "transcript_path": str(transcript)}, tmp_path) == ""
    assert called == []


def test_dispatch_runs_normally_without_skip_env(tmp_path, monkeypatch):
    called = []
    monkeypatch.delenv(hooks.SKIP_ENV, raising=False)
    monkeypatch.setattr(hooks, "stop", lambda *a, **k: called.append("stop"))
    from leel import switch
    monkeypatch.setattr(switch, "captures", lambda: True)
    hooks.dispatch({"hook_event_name": "Stop"}, tmp_path)
    assert called == ["stop"]


def _fake(tmp_path: Path) -> list[str]:
    script = tmp_path / "fake_extractor.py"
    script.write_text("import os, sys, json\nsys.stdin.read()\n"
                      "print(json.dumps({'candidates': [], 'skip': os.environ.get('LEEL_SKIP_HOOKS')}))\n")
    return [sys.executable, str(script)]


def test_call_extractor_marks_child_env_stdin_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("LEEL_EXTRACTOR_INPUT", raising=False)
    monkeypatch.delenv(hooks.SKIP_ENV, raising=False)
    out = consolidate.call_extractor(_fake(tmp_path), "prompt", timeout=30)
    assert json.loads(out.stdout)["skip"] == "1"
    assert os.environ.get(hooks.SKIP_ENV) is None  # parent env untouched


def test_call_extractor_marks_child_env_argv_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("LEEL_EXTRACTOR_INPUT", "argv")
    script = tmp_path / "fake_argv.py"
    script.write_text("import os, json\nprint(json.dumps({'skip': os.environ.get('LEEL_SKIP_HOOKS')}))\n")
    out = consolidate.call_extractor([sys.executable, str(script)], "prompt", timeout=30)
    assert json.loads(out.stdout)["skip"] == "1"
