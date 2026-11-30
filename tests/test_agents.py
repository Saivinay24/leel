"""
Wiring the vault into agents that are not Claude Code.

These exist because neither Codex nor Gemini CLI was installed on the machine
the adapters were written on. The formats came from each project's docs, so the
one thing that must be nailed down in a test is that what we WRITE is what that
format actually accepts — a TOML file that no longer parses, or a settings.json
that lost the user's other servers, is the whole failure mode.

The TOML case is not hypothetical: the first implementation wrapped its block in
HTML comments, which is a syntax error in TOML, and the config became unreadable
to Codex. `verify_wiring` caught it on the first real run. This locks it down.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leel import agents                                       # noqa: E402

tomllib = pytest.importorskip("tomllib")


@pytest.fixture(autouse=True)
def _no_real_home(tmp_path, monkeypatch):
    """Every test gets a throwaway HOME and no inherited agent-home variables.

    Not hypothetical: the red run of test_gemini_honours_gemini_cli_home, before
    the fix, fell through to Path.home() / ".gemini" and wrote the developer's
    real ~/.gemini/settings.json (restored from its backup, see HONEST_LOG). A
    test of a config writer must not be able to reach a real config, pass or
    fail.
    """
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for var in ("CODEX_HOME", "GEMINI_HOME", "GEMINI_CLI_HOME",
                "GEMINI_CLI_TRUST_WORKSPACE", "GEMINI_CLI_TRUSTED_FOLDERS_PATH"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def wired(tmp_path, monkeypatch):
    """A machine with a Codex and a Gemini config the user already uses."""
    codex, gemini, project = (tmp_path / "codex", tmp_path / "gemini",
                              tmp_path / "project")
    for d in (codex, gemini, project):
        d.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex))
    monkeypatch.setenv("GEMINI_HOME", str(gemini))
    (codex / "config.toml").write_text(
        'model = "gpt-5.5"\n\n[mcp_servers.other]\ncommand = "npx"\n'
        'args = ["thing"]\n', encoding="utf-8")
    (gemini / "settings.json").write_text(json.dumps({
        "security": {"auth": {"selectedType": "oauth-personal"}},
        "mcpServers": {"git": {"command": "uvx", "args": ["mcp-server-git"]}},
    }), encoding="utf-8")
    return project, codex, gemini


def test_codex_config_still_parses_as_toml(wired, tmp_path):
    """The bug that shipped for exactly one run. A config we cannot parse back
    is a config Codex cannot read, which is worse than not wiring at all."""
    project, codex, _ = wired
    agents.wire("codex", project, tmp_path / "vault", apply=True)

    data = tomllib.loads((codex / "config.toml").read_text(encoding="utf-8"))
    assert "leel" in data["mcp_servers"]
    assert data["mcp_servers"]["leel"]["args"] == ["-m", "leel", "mcp"]


def test_codex_keeps_what_the_user_already_had(wired, tmp_path):
    project, codex, _ = wired
    agents.wire("codex", project, tmp_path / "vault", apply=True)

    data = tomllib.loads((codex / "config.toml").read_text(encoding="utf-8"))
    assert data["model"] == "gpt-5.5", "clobbered a top-level setting"
    assert data["mcp_servers"]["other"]["command"] == "npx", "dropped their server"


def test_gemini_keeps_what_the_user_already_had(wired, tmp_path):
    project, _, gemini = wired
    agents.wire("gemini", project, tmp_path / "vault", apply=True)

    data = json.loads((gemini / "settings.json").read_text(encoding="utf-8"))
    assert data["security"]["auth"]["selectedType"] == "oauth-personal"
    assert data["mcpServers"]["git"]["command"] == "uvx"
    assert data["mcpServers"]["leel"]["command"] == sys.executable


@pytest.mark.parametrize("agent", ["codex", "gemini"])
def test_wiring_twice_changes_nothing_the_second_time(wired, tmp_path, agent):
    """Idempotence is the property that makes the command safe to put in a
    README, where people will paste it more than once."""
    project, codex, gemini = wired
    config = (codex / "config.toml") if agent == "codex" else (gemini / "settings.json")

    agents.wire(agent, project, tmp_path / "vault", apply=True)
    once = config.read_text(encoding="utf-8")
    second = agents.wire(agent, project, tmp_path / "vault", apply=True)

    assert config.read_text(encoding="utf-8") == once
    assert second.wrote is False
    assert second.backup is None, "backed up a file it did not change"


def test_a_hand_written_entry_is_left_alone(wired, tmp_path):
    """Somebody who wired this themselves gets to keep their version. Two
    definitions of one server is worse than one we did not write."""
    project, codex, _ = wired
    (codex / "config.toml").write_text(
        '[mcp_servers.mem]\ncommand = "my-own-thing"\n', encoding="utf-8")

    agents.wire("codex", project, tmp_path / "vault", apply=True)

    data = tomllib.loads((codex / "config.toml").read_text(encoding="utf-8"))
    assert data["mcp_servers"]["mem"]["command"] == "my-own-thing"


def test_context_file_wraps_rather_than_repeats(wired, tmp_path):
    """Appending blindly is how a GEMINI.md ends up with the same paragraph
    six times."""
    project, _, _ = wired
    (project / "AGENTS.md").write_text("# Mine\n\nBuild with make.\n", encoding="utf-8")

    for _ in range(3):
        agents.wire("codex", project, tmp_path / "vault", apply=True)

    text = (project / "AGENTS.md").read_text(encoding="utf-8")
    assert text.count(agents.BLOCK_START) == 1
    assert text.count("## Your memory of this user") == 1
    assert "Build with make." in text, "ate the user's own instructions"


def test_dry_run_writes_nothing(wired, tmp_path):
    project, codex, gemini = wired
    before = ((codex / "config.toml").read_text(encoding="utf-8"),
              (gemini / "settings.json").read_text(encoding="utf-8"))

    agents.wire("codex", project, tmp_path / "vault", apply=False)
    agents.wire("gemini", project, tmp_path / "vault", apply=False)

    assert ((codex / "config.toml").read_text(encoding="utf-8"),
            (gemini / "settings.json").read_text(encoding="utf-8")) == before
    assert not (project / "AGENTS.md").exists()
    assert not (project / "GEMINI.md").exists()


def test_broken_json_is_refused_not_overwritten(wired, tmp_path):
    """Their file is damaged; ours is not the hand that finishes it off."""
    project, _, gemini = wired
    (gemini / "settings.json").write_text("{ not json", encoding="utf-8")

    with pytest.raises(SystemExit):
        agents.wire("gemini", project, tmp_path / "vault", apply=True)
    assert (gemini / "settings.json").read_text(encoding="utf-8") == "{ not json"


def test_unknown_agent_is_a_clean_error(tmp_path):
    with pytest.raises(SystemExit):
        agents.wire("copilot", tmp_path, tmp_path / "vault", apply=False)


# ------------------------------------------------- live-CLI findings (track C)
#
# Found by running `leel init` against a real gemini 0.56.0 and codex 0.147.0 on
# 2026-11-30 (eval/CROSS_VENDOR-2026-11-30.md). Each test failed before its fix.

def test_gemini_honours_gemini_cli_home(tmp_path, monkeypatch):
    """Gemini CLI resolves its config dir as $GEMINI_CLI_HOME/.gemini (bundle:
    `homedir() { return process.env["GEMINI_CLI_HOME"] || os.homedir() }`).
    mem only knew a GEMINI_HOME that Gemini never reads, so a user who had
    pointed Gemini elsewhere got the server written into ~/.gemini instead:
    a config Gemini would not load, in a directory they had moved away from."""
    cli_home = tmp_path / "gem"
    monkeypatch.delenv("GEMINI_HOME", raising=False)
    monkeypatch.setenv("GEMINI_CLI_HOME", str(cli_home))
    project = tmp_path / "project"
    project.mkdir()

    result = agents.wire("gemini", project, tmp_path / "vault", apply=True)

    assert result.path == cli_home / ".gemini" / "settings.json"
    data = json.loads(result.path.read_text(encoding="utf-8"))
    assert "leel" in data["mcpServers"]
    assert agents.verify_wiring("gemini", tmp_path / "vault")[0]


def test_claude_verify_checks_the_project_it_wired_not_cwd(tmp_path, monkeypatch):
    """`leel init claude --project X` from another directory wrote the hooks
    into X and then verified by reading ./.claude/settings.json, so it printed
    `verified: NO` for a correct install (or `yes` for the wrong project)."""
    project, elsewhere = tmp_path / "project", tmp_path / "elsewhere"
    project.mkdir()
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    agents.wire("claude", project, tmp_path / "vault", apply=True)

    ok, where = agents.verify_wiring("claude", tmp_path / "vault", project=project)
    assert ok, where
    assert where.startswith(str(project.resolve()))


def _gemini_home(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_HOME", raising=False)
    monkeypatch.delenv("GEMINI_CLI_TRUST_WORKSPACE", raising=False)
    monkeypatch.delenv("GEMINI_CLI_TRUSTED_FOLDERS_PATH", raising=False)
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path / "gh"))
    gdir = tmp_path / "gh" / ".gemini"
    gdir.mkdir(parents=True)
    project = tmp_path / "work" / "project"
    project.mkdir(parents=True)
    return gdir, project


def test_gemini_untrusted_project_is_warned_about(tmp_path, monkeypatch):
    """Live, gemini 0.56.0 printed "MCP servers are configured but disabled
    because this folder is untrusted. User-level servers are also suppressed".
    So a clean `leel init gemini` in a folder the user never trusted gives a
    Gemini with no memory and no error. mem must not trust folders on the
    user's behalf (that is a security decision), but it must say so."""
    _, project = _gemini_home(tmp_path, monkeypatch)
    result = agents.wire("gemini", project, tmp_path / "vault", apply=False)
    assert any("untrusted" in line for line in result.changed), result.changed
    assert agents.gemini_trusts(project) is False


@pytest.mark.parametrize("rule,level", [("project", "TRUST_FOLDER"),
                                        ("work", "TRUST_FOLDER"),
                                        ("project", "TRUST_PARENT")])
def test_gemini_trusted_project_is_not_warned_about(tmp_path, monkeypatch, rule, level):
    gdir, project = _gemini_home(tmp_path, monkeypatch)
    target = project if rule == "project" else project.parent
    (gdir / "trustedFolders.json").write_text(
        json.dumps({str(target): level}), encoding="utf-8")
    assert agents.gemini_trusts(project) is True
    result = agents.wire("gemini", project, tmp_path / "vault", apply=False)
    assert not any("untrusted" in line for line in result.changed)


def test_gemini_do_not_trust_wins_by_longest_match(tmp_path, monkeypatch):
    gdir, project = _gemini_home(tmp_path, monkeypatch)
    (gdir / "trustedFolders.json").write_text(json.dumps({
        str(project.parent): "TRUST_FOLDER", str(project): "DO_NOT_TRUST"}),
        encoding="utf-8")
    assert agents.gemini_trusts(project) is False


def test_gemini_trust_env_and_disabled_feature(tmp_path, monkeypatch):
    gdir, project = _gemini_home(tmp_path, monkeypatch)
    monkeypatch.setenv("GEMINI_CLI_TRUST_WORKSPACE", "true")
    assert agents.gemini_trusts(project) is True
    monkeypatch.delenv("GEMINI_CLI_TRUST_WORKSPACE")
    (gdir / "settings.json").write_text(json.dumps(
        {"security": {"folderTrust": {"enabled": False}}}), encoding="utf-8")
    assert agents.gemini_trusts(project) is True
