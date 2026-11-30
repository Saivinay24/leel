"""CC1: it runs itself.

The background pass (scheduling, lock, detached spawn, recorded outcome), the
provisional fast path for explicit remembers, the doctor/status reporting, and
the slash-command CLIs. No real `claude` anywhere: the extractor is a small
Python script that grounds one candidate per `- summary::` line.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from leel import autopass, capture, consolidate, hooks, recall, status
from leel import indexer

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "plugin" / "run.py"

FAKE_EXTRACTOR = textwrap.dedent('''
    import json, os, re, sys, time
    prompt = sys.stdin.read()
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
    if os.environ.get("FAKE_BROKEN"):
        print("not json at all"); sys.exit(0)
    sid = re.search(r"SOURCE_ID: (\\S+)", prompt).group(1)
    log = prompt.split("CONVERSATION LOG:", 1)[1]
    out = []
    for n, m in enumerate(re.finditer(r"- summary:: (.+)", log)):
        text = m.group(1).strip()
        out.append({"kind": "fact", "entity_type": "project", "entity": "Heron",
                    "key": f"note{n}", "content": text, "salience": 7,
                    "category": "fact", "provenance": sid, "quote": text})
    print(json.dumps({"candidates": out}))
''')


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = tmp_path / "vault"
    for sub in ("episodic/inbox", "episodic/sessions", "projects", "people"):
        (v / sub).mkdir(parents=True)
    (v / "identity.md").write_text("---\ntype: identity-core\n---\n# Identity\n\nsomeone\n")
    indexer.write_index(v)
    monkeypatch.setenv("LEEL_DIR", str(v))
    return v


@pytest.fixture
def fake_extractor(tmp_path, monkeypatch):
    script = tmp_path / "fake_extractor.py"
    script.write_text(FAKE_EXTRACTOR)
    monkeypatch.setenv("LEEL_EXTRACTOR_CMD", f"{sys.executable} {script}")
    return script


def _pending(vault: Path, name: str = "s1", age: float = 0) -> Path:
    path = vault / "episodic" / "sessions" / f"2026-11-30-{name}.md"
    path.write_text("---\ntype: session\nconsolidated: false\n---\n\n### user\n\nhi\n")
    if age:
        t = time.time() - age
        os.utime(path, (t, t))
    return path


# ----------------------------------------------------------------- interval

@pytest.mark.parametrize("raw,want", [("2h", 7200), ("30m", 1800), ("90s", 90), ("1d", 86400),
                                      ("7200", 7200), ("off", 0), ("0", 0), ("never", 0),
                                      ("banana", None), (None, None)])
def test_parse_interval(raw, want):
    assert autopass.parse_interval(raw) == want


def test_interval_default_env_and_saved(monkeypatch):
    monkeypatch.delenv("LEEL_CONSOLIDATE_EVERY")
    assert autopass.interval_seconds() == autopass.DEFAULT_INTERVAL == 7200
    autopass.set_interval("30m")
    assert autopass.interval_seconds() == 1800
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "6h")      # the shell wins
    assert autopass.interval_seconds() == 21600
    with pytest.raises(ValueError):
        autopass.set_interval("soon")


# ---------------------------------------------------------------------- due

def test_due_rules(vault, monkeypatch):
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    t = 1_000_000_000.0
    assert autopass.due(vault, 0, {}, t) == (False, "nothing pending")
    ok, why = autopass.due(vault, 1, {}, t)
    assert ok and "no pass has run yet" in why
    recent = {"last": {"started": t - 600}}
    ok, why = autopass.due(vault, 1, recent, t)
    assert not ok and why.startswith("next pass in")
    assert autopass.due(vault, 1, {"last": {"started": t - 7200}}, t)[0]
    # pile-up: early, but not inside 15 minutes, and not with a broken extractor
    assert autopass.due(vault, 10, {"last": {"started": t - 16 * 60}}, t)[0]
    assert not autopass.due(vault, 10, {"last": {"started": t - 5 * 60}}, t)[0]
    assert not autopass.due(vault, 10, {"last": {"started": t - 16 * 60,
                                                 "extractor_failed": True}}, t)[0]
    # two sessions opened together spawn once
    assert not autopass.due(vault, 5, {"last_spawn": t - 10}, t)[0]
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "off")
    assert not autopass.due(vault, 50, {}, t)[0]


def test_not_due_while_a_live_pass_holds_the_lock(vault, monkeypatch):
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    assert autopass.acquire(vault, "test")
    try:
        ok, why = autopass.due(vault, 3, {})
        assert not ok and why == "a pass is running"
    finally:
        autopass.release(vault)
    assert autopass.due(vault, 3, {})[0]


# --------------------------------------------------------------------- lock

def test_lock_is_exclusive_and_released(vault):
    assert autopass.acquire(vault)
    assert not autopass.acquire(vault)
    assert autopass.running(vault)["pid"] == os.getpid()
    autopass.release(vault)
    assert autopass.running(vault) is None
    assert not autopass.lock_path(vault).exists()


def test_stale_lock_from_a_dead_pid_is_recovered_and_reported(vault):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    path = autopass.lock_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pid": dead.pid, "started": time.time() - 60}))
    assert autopass.running(vault) is None
    assert autopass.acquire(vault)
    autopass.release(vault)
    died = autopass.load_status(vault)["died"]
    assert died["pid"] == dead.pid
    assert any(p["name"] == "pass died" for p in autopass.problems(vault))


def test_lock_older_than_max_age_is_stale_even_if_pid_lives(vault):
    path = autopass.lock_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pid": os.getpid(),
                                "started": time.time() - autopass.LOCK_MAX_AGE - 5}))
    assert autopass.running(vault) is None


def test_garbled_lock_is_stale(vault):
    path = autopass.lock_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{half")
    assert autopass.acquire(vault)
    autopass.release(vault)


def test_two_vaults_never_share_state(tmp_path):
    a, b = tmp_path / "a" / "vault", tmp_path / "b" / "vault"
    assert autopass.state_dir(a) != autopass.state_dir(b)


# --------------------------------------------------------- the hook's decision

def test_maybe_spawn_respects_switch_and_skip_env(vault, monkeypatch):
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    _pending(vault)
    spawned = []
    monkeypatch.setattr(autopass, "spawn", lambda v, trigger="session-start": spawned.append(v) or 4242)

    monkeypatch.setenv("LEEL_MEMORY", "off")
    assert autopass.maybe_spawn(vault) == "skip: memory is off"
    monkeypatch.setenv("LEEL_MEMORY", "capture-only")      # still learns
    assert autopass.maybe_spawn(vault).startswith("spawned pid 4242")
    monkeypatch.setenv("LEEL_MEMORY", "on")
    monkeypatch.setenv("LEEL_SKIP_HOOKS", "1")
    assert autopass.maybe_spawn(vault) == "skip: LEEL_SKIP_HOOKS"
    assert len(spawned) == 1


def test_maybe_spawn_never_raises(vault, monkeypatch):
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    _pending(vault)

    def boom(*a, **k):
        raise OSError("no fork for you")
    monkeypatch.setattr(autopass, "spawn", boom)
    assert autopass.maybe_spawn(vault).startswith("error: OSError")


def test_session_start_dispatch_spawns_only_when_due(vault, monkeypatch):
    calls = []
    monkeypatch.setattr(autopass, "spawn", lambda v, trigger="session-start": calls.append(v) or 1)
    hooks.dispatch({"hook_event_name": "SessionStart"}, vault)
    assert calls == []                                     # off (conftest default)
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    hooks.dispatch({"hook_event_name": "SessionStart"}, vault)
    assert calls == []                                     # nothing pending
    _pending(vault)
    out = hooks.dispatch({"hook_event_name": "SessionStart"}, vault)
    assert calls == [vault] and "someone" in out
    hooks.dispatch({"hook_event_name": "UserPromptSubmit", "prompt": "a b c d e"}, vault)
    hooks.dispatch({"hook_event_name": "Stop"}, vault)
    assert len(calls) == 1                                 # SessionStart only


# --------------------------------------------- the real detached background pass

def _wait(pred, timeout=30.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_hook_returns_at_once_and_the_detached_pass_completes(vault, fake_extractor, monkeypatch):
    """The whole loop through plugin/run.py, the way Claude Code runs it: the
    hook returns while a slow extractor is still working, the pass runs in its
    own session, and the remembered fact ends up grounded in the graph."""
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    monkeypatch.setenv("FAKE_SLEEP", "2")
    capture.write_manual_summary(vault, "the staging box is called heron-04")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    t0 = time.perf_counter()
    hook = subprocess.run([sys.executable, str(RUN), "hook"],
                          input=json.dumps({"hook_event_name": "SessionStart"}),
                          capture_output=True, text=True, env=env, timeout=30)
    took = time.perf_counter() - t0
    assert hook.returncode == 0
    assert took < 1.5, f"hook waited on the pass ({took:.2f}s)"

    st = autopass.load_status(vault)
    child = st["last_spawn_pid"]
    assert _wait(lambda: autopass.running(vault) is not None, 10), "child never took the lock"
    if sys.platform != "win32":
        assert os.getsid(child) == child != os.getsid(0)   # its own session
    assert _wait(lambda: (autopass.load_status(vault).get("last") or {}).get("finished")
                 and autopass.running(vault) is None, 30)

    last = autopass.load_status(vault)["last"]
    assert last["ok"] and last["kept"] == 1 and last["trigger"] == "session-start"
    log = autopass.log_path(vault).read_text()
    assert autopass.START_MARKER in log and autopass.DONE_MARKER in log
    heron = (vault / "projects" / "heron.md").read_text()
    assert "heron-04" in heron
    assert "consolidated: true" in next((vault / "episodic" / "inbox").glob("*.md")).read_text()
    index = json.loads((vault / "index.json").read_text())
    assert any(n["stem"] == "heron" for n in index["nodes"])   # index ran too
    assert recall.provisional_nodes(vault) == []               # provisional retired


def test_consolidate_cli_takes_the_same_lock_and_records_status(vault, fake_extractor):
    capture.write_manual_summary(vault, "the staging box is called heron-04")
    assert autopass.acquire(vault, "someone-else")
    try:
        assert consolidate.main([]) == 0
        assert "consolidated: false" in next((vault / "episodic" / "inbox").glob("*.md")).read_text()
    finally:
        autopass.release(vault)
    assert consolidate.main([]) == 0
    last = autopass.load_status(vault)["last"]
    assert last["ok"] and last["kept"] == 1 and last["trigger"] == "manual"


def test_run_pass_records_a_broken_extractor(vault, fake_extractor, monkeypatch):
    monkeypatch.setenv("FAKE_BROKEN", "1")
    capture.write_manual_summary(vault, "the staging box is called heron-04")
    assert autopass.run_pass(vault, "test") == 1
    last = autopass.load_status(vault)["last"]
    assert last["extractor_failed"] and not last["ok"]
    names = {p["name"]: p for p in autopass.problems(vault)}
    assert "extractor broken" in names
    assert "leel check-extractor" in names["extractor broken"]["fix"]


# ------------------------------------------------------------------- problems

def test_stall_is_flagged_only_past_twice_the_interval(vault, monkeypatch):
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "1h")
    _pending(vault, "fresh")
    assert not any(p["name"] == "consolidation stalled" for p in autopass.problems(vault))
    _pending(vault, "old", age=3 * 3600)
    stalled = [p for p in autopass.problems(vault) if p["name"] == "consolidation stalled"]
    assert stalled and stalled[0]["level"] == "bad"
    assert "leel autopass run" in stalled[0]["fix"]
    # a pass that succeeded after the old capture was written resets the clock
    autopass.update_status(vault, last_success=time.time() - 60)
    assert not any(p["name"] == "consolidation stalled" for p in autopass.problems(vault))


def test_failed_sources_are_reported_with_the_retry_command(vault):
    autopass.update_status(vault, last={"ok": True, "finished": time.time(),
                                        "failed_sources": [{"source": "s9",
                                                            "reason": "extractor returned no JSON"}]})
    p = next(p for p in autopass.problems(vault) if p["name"] == "failed sources")
    assert "s9" in p["detail"] and "no JSON" in p["detail"]
    assert "leel autopass run" in p["fix"]


def test_doctor_checks_read_the_shared_status(vault, monkeypatch):
    pytest.importorskip("leel.voice.health")
    from leel.voice import health
    monkeypatch.setattr(health, "vault", lambda: vault)
    autopass.update_status(vault, last={"ok": False, "finished": time.time(),
                                        "extractor_failed": True,
                                        "extractor_message": "extractor command 'claude -p' is unavailable"})
    ext = health.check_extractor()
    assert ext["ok"] is False and ext["level"] == "bad" and "check-extractor" in ext["fix"]
    autopass.update_status(vault, last={"ok": True, "finished": time.time(),
                                        "failed_sources": [{"source": "s1", "reason": "timeout"}]})
    assert health.check_pass_failures()["ok"] is False
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "1h")
    _pending(vault, "old", age=5 * 3600)
    autopass.update_status(vault, last_success=time.time() - 6 * 3600)
    loop = health.check_pass_loop()
    assert loop["ok"] is False and "no successful pass" in loop["detail"]
    assert "leel autopass run" in loop["fix"]


# ---------------------------------------------------- provisional freshness path

def test_a_remember_is_recallable_at_once_and_marked_provisional(vault):
    capture.write_manual_summary(vault, "my sister Priya lives in Lisbon and teaches violin")
    block = recall.context_block(vault, "where does my sister Priya live these days")
    assert recall.PROVISIONAL_HEADER in block
    assert "Priya lives in Lisbon" in block
    assert "[provisional]" in block
    assert recall.BLOCK_HEADER not in block               # nothing consolidated matched


def test_provisional_items_pass_the_same_silence_gates(vault):
    capture.write_manual_summary(vault, "my sister Priya lives in Lisbon and teaches violin")
    assert recall.context_block(vault, "how do I configure nginx reverse proxy caching") == ""


def test_provisional_is_deduped_per_session(vault):
    capture.write_manual_summary(vault, "my sister Priya lives in Lisbon and teaches violin")
    q = "where does my sister Priya live these days"
    assert "Lisbon" in recall.context_block(vault, q, session_id="sess-a")
    assert recall.context_block(vault, q, session_id="sess-a") == ""
    assert "Lisbon" in recall.context_block(vault, q, session_id="sess-b")


def test_consolidation_retires_provisional(vault):
    capture.write_manual_summary(vault, "my sister Priya lives in Lisbon and teaches violin")
    assert len(recall.provisional_nodes(vault)) == 1
    inbox = next((vault / "episodic" / "inbox").glob("*.md"))
    consolidate.mark_consolidated(inbox)
    assert recall.provisional_nodes(vault) == []


def test_only_explicit_remembers_are_provisional(vault):
    (vault / "episodic" / "inbox" / "2026-07-24.md").write_text(
        "---\ntype: session\nconsolidated: false\n---\n\n## capture 2026-07-24\n\n"
        "free prose from a seeded capture about Lisbon\n")
    _pending(vault)
    assert recall.provisional_nodes(vault) == []


def test_graph_block_is_unchanged_by_an_unrelated_pending_remember(tmp_path):
    import shutil
    v = tmp_path / "v"
    shutil.copytree(ROOT / "examples" / "vault", v)
    indexer.write_index(v)
    q = "what licence is Pipeworks released under"
    before = recall.context_block(v, q)
    capture.write_manual_summary(v, "my sister Priya lives in Lisbon and teaches violin")
    assert recall.context_block(v, q) == before
    assert "MIT" in before


def test_mcp_remember_then_recall(vault):
    from leel import mcp
    mcp.tool_remember({"text": "the staging box is called heron-04"}, vault)
    out = mcp.tool_recall({"query": "what is the staging box called"}, vault)
    assert "heron-04" in out and "PROVISIONAL" in out


def test_a_second_remember_after_consolidation_goes_to_a_fresh_file(vault):
    first = capture.write_manual_summary(vault, "first thing worth keeping today")
    consolidate.mark_consolidated(first)
    second = capture.write_manual_summary(vault, "second thing worth keeping today")
    assert second != first and second.name.endswith("-2.md")
    assert "consolidated: false" in second.read_text()
    assert [n["facts"][0]["value"] for n in recall.provisional_nodes(vault)] == \
        ["second thing worth keeping today"]
    third = capture.write_manual_summary(vault, "third")
    assert third == second                                 # still open, append


def test_a_source_that_changed_mid_pass_is_not_retired(vault, monkeypatch):
    """A remember appended (or a Stop rewrite) between extraction and marking
    must not be marked consolidated unseen."""
    path = capture.write_manual_summary(vault, "the staging box is called heron-04")

    def extractor(text, source_id, catalog):
        capture.write_manual_summary(vault, "appended while the pass was running")
        return [], None
    monkeypatch.setattr(consolidate, "extract_reason", extractor)
    consolidate.run(vault)
    assert "consolidated: false" in path.read_text()
    assert len(recall.provisional_nodes(vault)) == 2


# ----------------------------------------------------------------- why/status

def test_prompts_are_noted_for_why_but_slash_commands_are_not(vault):
    hooks.dispatch({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                    "prompt": "okay go"}, vault)
    rec = json.loads((autopass.state_root() / hooks.LAST_PROMPT).read_text())
    assert rec["prompt"] == "okay go" and rec["decision"].startswith("too short")
    hooks.dispatch({"hook_event_name": "UserPromptSubmit", "prompt": "/leel:why"}, vault)
    assert json.loads((autopass.state_root() / hooks.LAST_PROMPT).read_text())["prompt"] == "okay go"
    assert "too short" in status.why()


def test_why_explains_a_provisional_hit_and_a_silent_prompt(vault):
    capture.write_manual_summary(vault, "my sister Priya lives in Lisbon and teaches violin")
    hooks.dispatch({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                    "prompt": "where does my sister Priya live these days"}, vault)
    text = status.why()
    assert "block injected: yes" in text and "provisional" in text and "1 cleared" in text
    hooks.dispatch({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                    "prompt": "how do I tune postgres autovacuum thresholds"}, vault)
    text = status.why()
    assert "block injected: no" in text and "graph: no-lexical-hit" in text


def test_why_reports_the_switch(vault, monkeypatch):
    monkeypatch.setenv("LEEL_MEMORY", "off")
    hooks.dispatch({"hook_event_name": "UserPromptSubmit", "prompt": "tell me about my projects"}, vault)
    assert "memory is off" in status.why()


def test_status_renders_everything_the_slash_command_promises(vault, monkeypatch, capsys):
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "2h")
    _pending(vault)
    capture.write_manual_summary(vault, "the staging box is called heron-04")
    autopass.update_status(vault, last={"ok": True, "finished": time.time() - 30, "trigger": "manual",
                                        "kept": 3, "failed_sources": [{"source": "s7", "reason": "timeout"}]},
                           last_success=time.time() - 30)
    assert status.main([]) == 0
    out = capsys.readouterr().out
    for want in ("vault", str(vault), "memory       on", "every 2h", "pending      2",
                 "1 remembered item", "kept 3", "FAILED s7", "last success", "pass.log",
                 "failed sources"):
        assert want in out, want


def test_remember_cli_from_args_and_stdin(vault, capsys, monkeypatch):
    import io
    assert status.main_remember(["--", "the", "box", "is", "heron-04"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO("Priya's cat is called $(Biscuit)\n"))
    assert status.main_remember([]) == 0
    values = [n["facts"][0]["value"] for n in recall.provisional_nodes(vault)]
    assert values == ["the box is heron-04", "Priya's cat is called $(Biscuit)"]


# -------------------------------------------------------------- plugin wiring

def test_plugin_cli_runs_mem_subcommands(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("LEEL_DIR", "PYTHONPATH")}
    env["HOME"] = str(home)
    r = subprocess.run([sys.executable, str(RUN), "cli", "remember", "the box is heron-04"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0 and "Recallable now as provisional" in r.stdout
    assert list((home / ".leel" / "vault" / "episodic" / "inbox").glob("*.md"))
    r = subprocess.run([sys.executable, str(RUN), "cli", "status"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0 and str(home / ".leel" / "vault") in r.stdout


def _frontmatter(path: Path) -> dict:
    text = path.read_text()
    assert text.startswith("---\n")
    head = text.split("---", 2)[1]
    return dict(line.split(":", 1) for line in head.strip().splitlines())


@pytest.mark.parametrize("name,cli", [("status", "cli status"), ("why", "cli why"),
                                      ("off", "cli memory off"), ("on", "cli memory on"),
                                      ("remember", "cli remember")])
def test_slash_commands_are_thin_wrappers_over_real_subcommands(name, cli):
    from leel.__main__ import COMMANDS
    path = ROOT / "commands" / f"{name}.md"
    fm = _frontmatter(path)
    assert fm["description"].strip()
    assert fm["disable-model-invocation"].strip() == "true"   # never self-invoked
    assert "Bash(python3:*)" in fm["allowed-tools"]
    body = path.read_text()
    assert f'"${{CLAUDE_PLUGIN_ROOT}}/plugin/run.py" {cli}' in body
    assert cli.split()[1] in COMMANDS
    assert "—" not in body                               # no em dashes outward


def test_remember_command_never_puts_user_text_in_a_shell_line():
    body = (ROOT / "commands" / "remember.md").read_text()
    assert "<<'LEEL_REMEMBER_EOF'" in body
    assert "!`" not in body          # no preprocessed shell line carries $ARGUMENTS


def test_maintain_and_index_run_while_the_lock_is_held(vault, fake_extractor, monkeypatch):
    """Regression: the lock used to be released after consolidation, so a
    second pass could start while maintain and index were still writing."""
    from leel import indexer, maintain
    capture.write_manual_summary(vault, "the staging box is called heron-04")
    seen = []
    monkeypatch.setattr(maintain, "main", lambda argv=None: seen.append(("maintain", autopass.running(vault) is not None)))
    monkeypatch.setattr(indexer, "main", lambda argv=None: seen.append(("index", autopass.running(vault) is not None)))
    assert autopass.run_pass(vault, "manual") == 0
    assert seen == [("maintain", True), ("index", True)]
    assert autopass.running(vault) is None
