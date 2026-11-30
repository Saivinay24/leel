"""CC4: the window's Memory card reads the same pass status as `leel doctor`.

Before this, memory_ctl.last_run() only parsed ~/.leel-voice/consolidate.log,
which only the window's own Consolidator writes. A background pass started by
the SessionStart hook (mem/autopass.py) records its outcome in the shared
status file instead, so the card said "Last folded in never" right after a
background pass had written facts, while `leel doctor` and the Health panel
reported it correctly. Reproduced live in the CC4 sandbox (eval/WINDOW_E2E).
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from leel import autopass
from leel.voice import memory_ctl


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = tmp_path / "vault"
    (v / "episodic" / "sessions").mkdir(parents=True)
    monkeypatch.setenv("LEEL_DIR", str(v))
    monkeypatch.setattr(memory_ctl, "vault", lambda: v)
    # paths.CONSOLIDATE_LOG is resolved at import; point it somewhere private.
    log = tmp_path / "mem-voice" / "consolidate.log"
    log.parent.mkdir()
    monkeypatch.setattr(memory_ctl, "CONSOLIDATE_LOG", log)
    return v


def _background_pass(vault, **report):
    started = time.time() - 5
    rep = {"kept": [1] * report.pop("kept", 0), "rejected": [], "ungrounded": [],
           "failed_sources": [], **report}
    autopass.record_consolidation(vault, "session-start", started, rep, None)


def test_background_pass_shows_on_the_memory_card(vault):
    _background_pass(vault, kept=3)
    lr = memory_ctl.last_run()
    assert lr["at"] is not None, "card would say 'Last folded in never'"
    assert lr["wrote"] == 3
    assert lr["ok"] is True and lr["completed"] is True
    assert lr["by"] == "session-start"
    assert lr["problem"] == ""


def test_broken_background_extractor_is_a_problem_on_the_card(vault):
    _background_pass(vault, extractor_failed=True,
                     extractor_message="claude: not logged in")
    lr = memory_ctl.last_run()
    assert lr["failed"] >= 1
    assert lr["ok"] is False
    # Same words as `leel doctor` / `leel status`: one source of truth.
    doctor = [p for p in autopass.problems(vault) if p["name"] == "extractor broken"][0]
    assert doctor["detail"] in lr["problem"]


def test_failed_sources_count_on_the_card(vault):
    _background_pass(vault, kept=2, failed_sources=[
        {"source": "a.md", "reason": "timeout"}, {"source": "b.md", "reason": "timeout"}])
    lr = memory_ctl.last_run()
    assert lr["wrote"] == 2 and lr["failed"] == 2


def test_running_background_pass_is_reported(vault):
    assert autopass.acquire(vault, "session-start")
    try:
        lr = memory_ctl.last_run()
        assert lr["running"] and lr["running"]["trigger"] == "session-start"
    finally:
        autopass.release(vault)


def test_window_log_newer_than_status_still_reports_verify_fail(vault):
    _background_pass(vault, kept=1)
    time.sleep(0.01)
    memory_ctl.CONSOLIDATE_LOG.write_text(
        f"[x] {memory_ctl.START_MARKER}\n  wrote: fact[a] -> a.md\nFAIL: 1 dangling link\n"
        f"[x] {memory_ctl.DONE_MARKER}\n")
    lr = memory_ctl.last_run()
    assert lr["at"] is not None
    assert lr["problem"] == "The last pass reported an unsound graph."


def test_log_only_install_keeps_the_old_reading(vault):
    memory_ctl.CONSOLIDATE_LOG.write_text(
        f"[x] {memory_ctl.START_MARKER}\n  wrote: fact[a] -> a.md\n  wrote: fact[b] -> b.md\n"
        f"OK: sound\n[x] {memory_ctl.DONE_MARKER}\n")
    lr = memory_ctl.last_run()
    assert lr["wrote"] == 2 and lr["completed"] is True and lr["problem"] == ""


def test_nothing_ever_ran(vault):
    lr = memory_ctl.last_run()
    assert lr["at"] is None and lr["problem"] == ""


def test_snapshot_tooltip_names_the_background_pass(vault, monkeypatch):
    _background_pass(vault, kept=1)
    s = memory_ctl.snapshot()
    assert "last pass" in s["tooltip"]


def test_window_cadence_off_is_not_nothing_scheduled_when_the_background_pass_is_on(
        vault, tmp_path, monkeypatch):
    """Same split, other field: with the window's own cadence off, the card
    claimed "Nothing will fold sessions into memory on its own" while
    `leel doctor` (check_scheduler) correctly said the session-start pass runs
    every 2h."""
    monkeypatch.setattr(memory_ctl, "CONFIG", tmp_path / "config.json")
    memory_ctl.save_config({"cadence": "off", "autoConsolidate": False})
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    s = memory_ctl.snapshot()
    assert s["scheduled"] is True
    assert "Nothing will fold" not in s["lastRun"]["problem"]
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "off")
    s = memory_ctl.snapshot()
    assert s["scheduled"] is False
    assert "Nothing will fold" in s["lastRun"]["problem"]
