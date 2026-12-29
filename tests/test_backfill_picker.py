"""First run: every Claude Code session is listed, and only the picked ones import."""
import json
from pathlib import Path

from leel import backfill


def _t(projects: Path, folder: str, sid: str, cwd: str, text: str, mtime: float | None = None,
       entry: str = "cli") -> Path:
    p = projects / folder / f"{sid}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    recs = [{"type": "user", "timestamp": "2026-03-02T12:00:00Z", "cwd": cwd, "entrypoint": entry,
             "message": {"role": "user", "content": text + " " + "x" * 4200}},
            {"type": "assistant", "timestamp": "2026-03-02T12:00:01Z",
             "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}}]
    p.write_text("".join(json.dumps(r) + "\n" for r in recs))
    if mtime is not None:
        import os
        os.utime(p, (mtime, mtime))
    return p


def _setup(tmp_path, monkeypatch):
    projects = tmp_path / ".claude" / "projects"
    monkeypatch.setattr(backfill, "PROJECTS", projects)
    monkeypatch.setattr(backfill, "desktop_titles", lambda: {})
    return projects


def test_nothing_is_capped_or_windowed_by_default(tmp_path, monkeypatch):
    """The old default took the 150 newest from 180 days and dropped the rest silently."""
    projects = _setup(tmp_path, monkeypatch)
    for i in range(160):
        _t(projects, "-a", f"{i:08d}-x", "/w/alpha", f"task {i}")
    _t(projects, "-b", "old00000-x", "/w/beta", "an old one", mtime=1_500_000_000)  # 2017
    r = backfill.run(tmp_path / "vault", apply=False)
    assert r["selected"] == r["found"] == 161


def test_inventory_lists_every_project_with_titles_and_marks_noise(tmp_path, monkeypatch):
    projects = _setup(tmp_path, monkeypatch)
    _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "fix the login bug")
    _t(projects, "-w-beta", "bbbbbbbb-1", "/w/beta", "write the readme")
    _t(projects, "-private-tmp", "cccccccc-1", "/private/tmp/claude-501/x/scratchpad", "reply ok")
    inv = backfill.inventory(tmp_path / "vault")
    assert inv["total"] == 3
    by = {g["project"]: g for g in inv["groups"]}
    assert set(by) == {"alpha", "beta", "scratchpad"}
    assert by["alpha"]["sessions"][0]["title"].startswith("fix the login bug")
    assert by["scratchpad"]["noise"] and not by["alpha"]["noise"]
    assert inv["groups"][-1]["noise"], "noise sorts last"
    json.dumps(inv)                                    # the picker gets it over a websocket


def test_only_the_picked_sessions_are_imported(tmp_path, monkeypatch):
    projects = _setup(tmp_path, monkeypatch)
    _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "one")
    _t(projects, "-w-alpha", "bbbbbbbb-1", "/w/alpha", "two")
    _t(projects, "-w-beta", "cccccccc-1", "/w/beta", "three")
    picked = tmp_path / "picked.json"
    picked.write_text(json.dumps(["aaaaaaaa-1", "cccccccc-1"]))
    assert backfill.main(["--apply", "--ids-file", str(picked), "--vault", str(tmp_path / "v")]) == 0
    names = sorted(p.name for p in (tmp_path / "v" / "episodic" / "sessions").glob("*.md"))
    assert names == ["2026-03-02-aaaaaaaa.md", "2026-03-02-cccccccc.md"]


def test_an_empty_pick_imports_nothing_and_does_not_fail_setup(tmp_path, monkeypatch, capsys):
    projects = _setup(tmp_path, monkeypatch)
    _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "one")
    picked = tmp_path / "picked.json"
    picked.write_text("[]")
    assert backfill.main(["--apply", "--ids-file", str(picked), "--vault", str(tmp_path / "v")]) == 0
    assert not (tmp_path / "v" / "episodic").exists()


def test_already_imported_sessions_are_listed_as_in(tmp_path, monkeypatch):
    projects = _setup(tmp_path, monkeypatch)
    _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "one")
    v = tmp_path / "v"
    backfill.run(v, apply=True)
    inv = backfill.inventory(v)
    assert inv["already"] == 1 and inv["groups"][0]["sessions"][0]["already"]


def test_list_prints_json(tmp_path, monkeypatch, capsys):
    projects = _setup(tmp_path, monkeypatch)
    _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "one")
    assert backfill.main(["--list", "--vault", str(tmp_path / "v")]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1


def test_desktop_app_titles_win_and_odd_files_are_ignored(tmp_path, monkeypatch):
    home = tmp_path / "home"
    d = home / "Library" / "Application Support" / "Claude" / "claude-code-sessions" / "a" / "b"
    d.mkdir(parents=True)
    (d / "local_1.json").write_text(json.dumps({"cliSessionId": "aaaaaaaa-1", "title": "Login bug hunt"}))
    (d / "other.json").write_text("[1, 2]")
    (d / "broken.json").write_text("{nope")
    monkeypatch.setattr(Path, "home", lambda: home)
    assert backfill.desktop_titles() == {"aaaaaaaa-1": "Login bug hunt"}


def test_setup_backfill_step_uses_the_selection(tmp_path, monkeypatch):
    from leel.voice import setup_ctl
    monkeypatch.setattr(setup_ctl, "SELECTION_FILE", tmp_path / "sel.json")
    monkeypatch.setattr(setup_ctl, "ensure_state", lambda: None)
    step = next(s for s in setup_ctl.STEPS if s["id"] == "backfill")
    assert setup_ctl.step_args(step) == ["backfill", "--apply"]
    assert setup_ctl.save_selection(["b", "a", "a", " "]) == 2
    assert setup_ctl.step_args(step)[-2:] == ["--ids-file", str(tmp_path / "sel.json")]
    assert setup_ctl.load_selection() == {"a", "b"}


def test_setup_backfill_preview_uses_the_selection_too(tmp_path, monkeypatch):
    """Preview after ticking one session must not describe importing all of them."""
    from leel.voice import setup_ctl
    monkeypatch.setattr(setup_ctl, "SELECTION_FILE", tmp_path / "sel.json")
    monkeypatch.setattr(setup_ctl, "ensure_state", lambda: None)
    step = next(s for s in setup_ctl.STEPS if s["id"] == "backfill")
    assert setup_ctl.step_args(step, dry=True) == ["backfill"]
    setup_ctl.save_selection(["a"])
    assert setup_ctl.step_args(step, dry=True) == [
        "backfill", "--ids-file", str(tmp_path / "sel.json")]
    check = next(s for s in setup_ctl.STEPS if s["id"] == "check")
    assert setup_ctl.step_args(check, dry=True) is None      # no dry run to offer


def test_a_setup_preview_does_not_tick_the_step(tmp_path, monkeypatch):
    """A dry run proves nothing about the real one, so it never marks it done.

    `dry` was dropped on the way to the worker thread, so Preview on "Wire it
    into your agents" showed all four steps complete with nothing wired.
    """
    import time
    from leel.voice import setup_ctl
    monkeypatch.setattr(setup_ctl, "STATE_FILE", tmp_path / "setup.json")
    monkeypatch.setattr(setup_ctl, "SELECTION_FILE", tmp_path / "sel.json")
    monkeypatch.setattr(setup_ctl, "ensure_state", lambda: None)
    monkeypatch.setattr(setup_ctl, "vault", lambda: tmp_path / "vault")

    class Dash:
        def __init__(self):
            self.sent = []

        def emit_raw(self, m):
            self.sent.append(m)

    def run(dry):
        dash = Dash()
        runner = setup_ctl.Runner(dash)
        monkeypatch.setattr(runner, "_exec", lambda step, args, sid="": 0)
        assert runner.start("wire", dry=dry)["ok"]
        deadline = time.time() + 5
        # The worker clears `running` before it records the result, so wait
        # for its last message rather than for the flag.
        while not any(m.get("t") == "setup" for m in dash.sent) and time.time() < deadline:
            time.sleep(0.01)
        return dash

    dash = run(dry=True)
    assert setup_ctl.load()["done"] == []
    assert [m for m in dash.sent if m.get("done")][0]["dry"] is True
    run(dry=False)
    assert setup_ctl.load()["done"] == ["wire"]


def test_scripted_claude_p_calls_are_grouped_apart_and_unticked(tmp_path, monkeypatch):
    """One-prompt `sdk-cli` sessions are programs calling the model, not a person."""
    projects = _setup(tmp_path, monkeypatch)
    _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "fix the login bug", entry="claude-desktop")
    _t(projects, "-w-alpha", "bbbbbbbb-1", "/w/alpha", "Summarize this conversation log", entry="sdk-cli")
    inv = backfill.inventory(tmp_path / "vault")
    by = {g["project"]: g for g in inv["groups"]}
    assert set(by) == {"alpha", "alpha · scripted calls"}
    assert not by["alpha"]["noise"] and by["alpha · scripted calls"]["noise"]
    assert inv["people"] == 1


def test_a_multi_turn_sdk_session_is_a_person(tmp_path, monkeypatch):
    projects = _setup(tmp_path, monkeypatch)
    p = _t(projects, "-w-alpha", "aaaaaaaa-1", "/w/alpha", "first", entry="sdk-cli")
    with p.open("a") as f:
        f.write(json.dumps({"type": "user", "entrypoint": "sdk-cli",
                            "message": {"role": "user", "content": "and now the second thing"}}) + "\n")
    item = backfill.discover()[0]
    assert not item["scripted"] and not item["noise"]
