"""Phase 2: every agent's past sessions in the chooser, resumed by the right CLI."""
from leel.voice import projects, supervisor
from leel import adapters


class FakeAgent:
    name = "opencode"
    label = "OpenCode"

    def sessions(self, cwd=None, limit=50):
        return [{"id": "ses_1", "title": "fix the parser", "cwd": cwd or "/w",
                 "updated": 2_000_000_000.0}]


def _patch(monkeypatch, tmp_path, agents):
    monkeypatch.setattr(projects, "PROJECTS", tmp_path / "nope")   # no Claude Code at all
    monkeypatch.setattr(adapters, "installed", lambda: agents)
    projects._OTHER.clear()


def test_opencode_only_machine_lists_its_sessions(monkeypatch, tmp_path):
    _patch(monkeypatch, tmp_path, [FakeAgent()])
    rows = projects.list_sessions("/w")
    assert [r["id"] for r in rows] == ["ses_1"]
    assert rows[0]["agent"] == "opencode" and rows[0]["agentLabel"] == "OpenCode"
    assert rows[0]["title"] == "fix the parser"


def test_recent_includes_other_agents(monkeypatch, tmp_path):
    _patch(monkeypatch, tmp_path, [FakeAgent()])
    rows = projects.recent_sessions()
    assert rows and rows[0]["agent"] == "opencode" and rows[0]["project"] == "w"


def test_broken_agent_does_not_empty_the_list(monkeypatch, tmp_path):
    class Broken(FakeAgent):
        name = "codex"

        def sessions(self, cwd=None, limit=50):
            raise RuntimeError("boom")
    _patch(monkeypatch, tmp_path, [Broken(), FakeAgent()])
    assert [r["id"] for r in projects.list_sessions("/w")] == ["ses_1"]


def test_resume_opens_the_right_cli():
    assert supervisor.resume_cmd("ses_1", agent="opencode") == ["opencode", "--session", "ses_1"]
    assert supervisor.resume_cmd("t1", agent="codex") == ["codex", "resume", "t1"]
    assert supervisor.resume_cmd("abc", model="opus") == ["claude", "--resume", "abc", "--model", "opus"]


def test_same_dir_handles_private_tmp():
    import os
    import pytest
    if not os.path.isdir("/private/tmp"):
        pytest.skip("/private/tmp is how macOS spells /tmp")
    assert adapters._same_dir("/tmp", "/private/tmp")
    assert not adapters._same_dir("/tmp", "/usr")


def test_import_keeps_only_what_the_user_said(monkeypatch, tmp_path):
    from leel import backfill
    from leel.adapters import VOICE_MARK

    class Reads(FakeAgent):
        def read(self, session):
            return [("user", "VOICE MODE rules...\n\nrecalled memory" + VOICE_MARK + "what is this project"),
                    ("assistant", "a rate limiter")]
    monkeypatch.setattr(adapters, "get", lambda n: Reads())
    item = {"agent": "opencode", "id": "ses_abcdefgh12345678", "short": "12345678",
            "mtime": 2_000_000_000.0, "project": "w"}
    out = backfill._write_other(tmp_path, item).read_text()
    assert "VOICE MODE" not in out and "what is this project" in out
    assert "source: opencode:ses_abcdefgh12345678" in out


def test_extractor_falls_back_to_a_free_agent(monkeypatch):
    from leel import consolidate

    class OC(FakeAgent):
        def extract_argv(self):
            return ["opencode", "run", "-m", "free"]
    monkeypatch.setattr(adapters, "installed", lambda: [OC()])
    assert consolidate.extractor_cmd() == ["opencode", "run", "-m", "free"]
    assert consolidate._extract_cwd(["opencode"]) == str(adapters.EXTRACT_DIR)


def test_wire_opencode_writes_json_never_jsonc(monkeypatch, tmp_path):
    import json
    from leel import agents
    cfg = tmp_path / "cfg"
    (cfg / "opencode").mkdir(parents=True)
    jsonc = cfg / "opencode" / "opencode.jsonc"
    jsonc.write_text('{\n  // mine\n  "$schema": "x"\n}\n')
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    proj = tmp_path / "p"
    proj.mkdir()
    w = agents.wire("opencode", proj, tmp_path / "vault")
    data = json.loads((cfg / "opencode" / "opencode.json").read_text())
    entry = data["mcp"]["leel"]
    assert entry["type"] == "local" and entry["enabled"] is True
    assert entry["command"][-3:] == ["-m", "leel", "mcp"]
    assert "// mine" in jsonc.read_text()                  # user's file untouched
    assert (proj / "AGENTS.md").exists() and w.wrote
    assert agents.verify_wiring("opencode", tmp_path / "vault")[0]
    assert not agents.wire("opencode", proj, tmp_path / "vault").wrote   # idempotent


def test_tiny_vault_answers_a_one_word_question():
    from leel.recall import relevance_bar, MIN_RAW_RELEVANCE
    import math
    assert relevance_bar(1) == math.log(2)          # one exact match is enough
    assert relevance_bar(10) == MIN_RAW_RELEVANCE   # real vaults keep the bar
