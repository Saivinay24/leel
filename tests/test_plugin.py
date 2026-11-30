"""The Claude Code plugin: manifests, launcher, and vault resolution.

No real `claude` binary here. The manifests are checked structurally (the
official validator is run by hand and in the sandbox proof, not in unit tests),
and the launcher is driven the way Claude Code drives it: a subprocess with the
hook JSON on stdin and a throwaway HOME.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from leel import plugin

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
RUN = ROOT / "plugin" / "run.py"
EXAMPLE_VAULT = ROOT / "examples" / "vault"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _plugin_path(ref: str) -> Path:
    """Resolve a manifest path the way Claude Code does, from the plugin root."""
    return ROOT / ref.replace("${CLAUDE_PLUGIN_ROOT}/", "").removeprefix("./")


# ------------------------------------------------------------------ manifests

def test_the_name_lives_in_one_place_and_the_marketplace_agrees():
    """plugin.json `name` is the canonical name. The marketplace entry must
    repeat it (Claude Code matches them), so a rename that misses one fails here."""
    name = _load(MANIFEST)["name"]
    market = _load(MARKETPLACE)
    entries = [p for p in market["plugins"] if p["source"] == "./"]
    assert len(entries) == 1
    assert entries[0]["name"] == name
    assert market["name"] == name


def test_versions_agree_with_pyproject():
    import re
    version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(),
                        re.M).group(1)
    assert _load(MANIFEST)["version"] == version
    assert _load(MARKETPLACE)["plugins"][0]["version"] == version


def test_every_hook_and_the_mcp_server_point_at_a_file_that_exists():
    manifest = _load(MANIFEST)
    hooks = _load(_plugin_path(manifest["hooks"]))["hooks"]
    assert set(hooks) == {"SessionStart", "UserPromptSubmit", "Stop"}
    for event, matchers in hooks.items():
        commands = [h["command"] for m in matchers for h in m["hooks"]]
        assert commands == ['python3 "${CLAUDE_PLUGIN_ROOT}/plugin/run.py" hook'], event
    assert RUN.is_file()

    server = manifest["mcpServers"]["leel"]
    assert server["command"] == "python3"
    assert _plugin_path(server["args"][0]) == RUN
    assert server["args"][1] == "mcp"


def test_the_waiting_hooks_are_bounded_and_stop_is_not():
    hooks = _load(_plugin_path(_load(MANIFEST)["hooks"]))["hooks"]
    for event in ("SessionStart", "UserPromptSubmit"):
        assert hooks[event][0]["hooks"][0]["timeout"] <= 10
    # Nothing waits on Stop, and a long transcript can take a while to write.
    assert "timeout" not in hooks["Stop"][0]["hooks"][0]


def test_no_root_mcp_json_hijacks_people_who_open_the_repo():
    """A .mcp.json at the repo root would double as a project MCP config for
    anyone hacking on Leel itself, with ${CLAUDE_PLUGIN_ROOT} unexpanded."""
    assert not (ROOT / ".mcp.json").exists()


# ------------------------------------------------------------ vault resolution

def test_mem_dir_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, "saved_vault", lambda: tmp_path / "saved")
    assert plugin.resolve_vault({"LEEL_DIR": str(tmp_path / "env")}) == tmp_path / "env"


def test_saved_choice_beats_the_default(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin, "saved_vault", lambda: tmp_path / "saved")
    assert plugin.resolve_vault({}) == tmp_path / "saved"


def test_default_is_home_never_the_plugin_cache(tmp_path, monkeypatch):
    """The plugin cache looks like a source checkout (pyproject + examples), so
    the package's own default would put the vault inside it, where the next
    plugin update deletes it."""
    monkeypatch.setattr(plugin, "saved_vault", lambda: None)
    monkeypatch.setattr(plugin, "PLUGIN_DEFAULT_VAULT", tmp_path / ".leel" / "vault")
    chosen = plugin.resolve_vault({})
    assert chosen == tmp_path / ".leel" / "vault"
    assert ROOT not in chosen.parents


def test_run_exports_the_vault_for_the_handlers(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setenv("LEEL_DIR", str(tmp_path / "v"))
    monkeypatch.setattr(plugin, "_hook", lambda argv: seen.setdefault("env", os.environ["LEEL_DIR"]) and 0)
    assert plugin.run(["hook"]) == 0
    assert seen["env"] == str((tmp_path / "v").resolve())


def test_a_crashing_handler_still_exits_zero(monkeypatch, capsys):
    from leel import hooks

    def boom(argv):
        raise RuntimeError("vault on fire")
    monkeypatch.setattr(hooks, "main", boom)
    assert plugin._hook([]) == 0
    out = capsys.readouterr()
    assert out.out == ""
    assert "vault on fire" in out.err


def test_unknown_command_is_not_the_users_problem(capsys):
    assert plugin.run(["bogus"]) == 0
    assert capsys.readouterr().out == ""


# --------------------------------------------- launcher, as Claude Code runs it

def _fire(event: dict, home: Path, vault: Path | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items()
           if k not in ("LEEL_DIR", "PYTHONPATH")}
    env["HOME"] = str(home)
    if vault is not None:
        env["LEEL_DIR"] = str(vault)
    return subprocess.run([sys.executable, str(RUN), "hook"], input=json.dumps(event),
                          capture_output=True, text=True, env=env, cwd=home, timeout=60)


def _transcript(path: Path) -> Path:
    lines = [
        {"type": "user", "message": {"content": "the staging box is called heron-04"}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "noted, heron-04"}]}},
    ]
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return path


@pytest.mark.parametrize("event", ["SessionStart", "UserPromptSubmit", "Stop"])
def test_first_run_with_no_vault_is_silent_and_succeeds(tmp_path, event):
    home = tmp_path / "home"
    home.mkdir()
    result = _fire({"hook_event_name": event, "session_id": "s1", "cwd": str(home),
                    "prompt": "what licence is Pipeworks released under"}, home)
    assert result.returncode == 0
    assert result.stdout == ""


def test_garbage_on_stdin_exits_zero(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path))
    result = subprocess.run([sys.executable, str(RUN), "hook"], input="not json",
                            capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 0 and result.stdout == ""


def test_three_hooks_round_trip_against_a_seeded_vault(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    vault = tmp_path / "vault"
    shutil.copytree(EXAMPLE_VAULT, vault)

    start = _fire({"hook_event_name": "SessionStart"}, home, vault)
    assert start.returncode == 0
    assert "identity core, always loaded" in start.stdout

    recall = _fire({"hook_event_name": "UserPromptSubmit", "session_id": "s1",
                    "prompt": "what licence is Pipeworks released under"}, home, vault)
    assert recall.returncode == 0
    assert "recalled memory" in recall.stdout and "MIT licence" in recall.stdout

    transcript = _transcript(tmp_path / "abcd1234-session.jsonl")
    stop = _fire({"hook_event_name": "Stop", "session_id": "abcd1234",
                  "transcript_path": str(transcript), "cwd": str(home)}, home, vault)
    assert stop.returncode == 0 and stop.stdout == ""
    captures = list((vault / "episodic" / "sessions").glob("*-abcd1234.md"))
    assert len(captures) == 1
    assert "heron-04" in captures[0].read_text()


def test_default_vault_lands_in_home(tmp_path):
    """No LEEL_DIR, no saved choice: the capture goes to ~/.leel/vault."""
    home = tmp_path / "home"
    home.mkdir()
    transcript = _transcript(tmp_path / "t.jsonl")
    result = _fire({"hook_event_name": "Stop", "session_id": "feedbeef",
                    "transcript_path": str(transcript), "cwd": str(home)}, home)
    assert result.returncode == 0
    assert list((home / ".leel" / "vault" / "episodic" / "sessions").glob("*-feedbeef.md"))
    assert not list((ROOT / "vault" / "episodic" / "sessions").glob("*-feedbeef.md"))
