"""The product was renamed Mem -> Leel. An install made under the old name must
keep working with no action from its owner: old commands, old environment
variables, old state directories, old hook and agent wiring. These tests pin
each of those, and that fresh installs get only the new name."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from leel import agents, config, hooks

ROOT = Path(__file__).resolve().parents[1]


def _run(args, env=None, stdin=""):
    full = {**os.environ, "PYTHONPATH": str(ROOT), **(env or {})}
    return subprocess.run([sys.executable, *args], input=stdin, capture_output=True,
                          text=True, env=full, cwd=str(ROOT), timeout=60)


def _vault(tmp_path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "identity.md").write_text("# Identity\n\nsomeone who ships\n", encoding="utf-8")
    return vault


# ------------------------------------------------------------- the mem shim

def test_python_m_mem_forwards_with_a_note_on_stderr_only():
    new = _run(["-m", "leel", "--help"])
    old = _run(["-m", "mem", "--help"])
    assert old.returncode == new.returncode == 0
    assert old.stdout == new.stdout, "the alias must run the exact same command"
    assert "usage: leel" in old.stdout
    assert "now `leel`" in old.stderr and len(old.stderr.strip().splitlines()) == 1
    assert "now `leel`" not in new.stderr


def test_an_old_hook_command_still_injects_identity(tmp_path):
    """`MEM_DIR=... python3 -m mem hook` is what pre-rename installs wrote into
    .claude/settings.json. Stdout is the agent's context: it must be clean."""
    vault = _vault(tmp_path)
    out = _run(["-m", "mem", "hook"], env={"MEM_DIR": str(vault)},
               stdin=json.dumps({"hook_event_name": "SessionStart"}))
    assert out.returncode == 0
    assert "someone who ships" in out.stdout
    assert "leel" not in out.stdout


def test_old_skip_variable_alone_still_silences_hooks(tmp_path):
    vault = _vault(tmp_path)
    out = _run(["-m", "mem", "hook"], env={"MEM_DIR": str(vault), "MEM_SKIP_HOOKS": "1"},
               stdin=json.dumps({"hook_event_name": "SessionStart"}))
    assert out.returncode == 0 and out.stdout == ""


def test_import_mem_is_the_same_modules_as_leel():
    import leel.recall
    import mem
    import mem.recall
    from mem.config import vault_path
    assert mem.recall is leel.recall, "one module object, not a copy"
    assert vault_path is config.vault_path
    assert mem.__version__ == __import__("leel").__version__


def test_old_hands_gate_command_still_answers():
    """A hands session started before the rename has `-m mem.voice.hands gate`
    as its PreToolUse hook. If it stopped answering, the gate fails closed."""
    payload = json.dumps({"tool_name": "mcp__hands__click", "tool_input": {}})
    new = _run(["-m", "leel.voice.hands", "gate"], stdin=payload)
    old = _run(["-m", "mem.voice.hands", "gate"], stdin=payload)
    assert old.returncode == new.returncode == 0
    assert old.stdout == new.stdout and '"deny"' in old.stdout


# --------------------------------------------------------- environment names

def test_env_reads_new_name_then_old(monkeypatch):
    monkeypatch.setenv("MEM_EXTRACTOR_CMD", "old-cli")
    assert config.env("EXTRACTOR_CMD") == "old-cli"
    monkeypatch.setenv("LEEL_EXTRACTOR_CMD", "new-cli")
    assert config.env("EXTRACTOR_CMD") == "new-cli", "the new name wins"
    monkeypatch.delenv("LEEL_EXTRACTOR_CMD")
    monkeypatch.delenv("MEM_EXTRACTOR_CMD")
    assert config.env("EXTRACTOR_CMD", "dflt") == "dflt"


def test_old_mem_dir_still_picks_the_vault(monkeypatch, tmp_path):
    monkeypatch.setenv("MEM_DIR", str(tmp_path / "old"))
    assert config.vault_path() == (tmp_path / "old").resolve()
    monkeypatch.setenv("LEEL_DIR", str(tmp_path / "new"))
    assert config.vault_path() == (tmp_path / "new").resolve()


def test_children_get_both_names():
    env: dict = {}
    hooks.mark_skip_hooks(env)
    config.set_env(env, "DIR", "/v")
    assert env == {"LEEL_SKIP_HOOKS": "1", "MEM_SKIP_HOOKS": "1",
                   "LEEL_DIR": "/v", "MEM_DIR": "/v"}
    assert hooks.hooks_skipped({"MEM_SKIP_HOOKS": "1"})
    assert hooks.hooks_skipped({"LEEL_SKIP_HOOKS": "1"})
    assert not hooks.hooks_skipped({})


# ------------------------------------------------------------ state folders

@pytest.mark.parametrize("existing,expected", [
    ((), ".leel"),                    # fresh install: the new name
    ((".mem",), ".mem"),              # upgraded install: keep using its state
    ((".mem", ".leel"), ".leel"),     # both: the new one, never a merge
    ((".leel",), ".leel"),
])
def test_state_dir_falls_back_to_an_existing_old_one(monkeypatch, tmp_path, existing, expected):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in existing:
        (tmp_path / name).mkdir()
    assert config.home_dir(".leel", ".mem") == tmp_path / expected
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(existing), \
        "resolving a directory must never create or move one"


def test_voice_home_falls_back_and_honours_both_variables(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("LEEL_VOICE_HOME", raising=False)
    assert config.voice_home() == tmp_path / ".leel-voice"
    (tmp_path / ".mem-voice").mkdir()
    assert config.voice_home() == tmp_path / ".mem-voice"
    monkeypatch.setenv("MEM_VOICE_HOME", str(tmp_path / "x"))
    assert config.voice_home() == tmp_path / "x"


# ------------------------------------------------------------- hook wiring

def test_new_install_writes_the_leel_command(tmp_path):
    cmd = hooks.hook_command(tmp_path, tmp_path / "vault", tmp_path)
    assert cmd.endswith("python3 -m leel hook") and cmd.startswith("LEEL_DIR=")


def test_reinit_over_an_old_install_replaces_never_doubles(tmp_path):
    old = 'MEM_DIR="$CLAUDE_PROJECT_DIR"/vault python3 -m mem hook'
    settings = {"hooks": {e: [{"hooks": [{"type": "command", "command": old}]}]
                          for e in ("SessionStart", "UserPromptSubmit", "Stop")}}
    new = hooks.hook_command(tmp_path, tmp_path / "vault", tmp_path)
    merged, changed = hooks.merge_hooks(settings, new)
    for event in ("SessionStart", "UserPromptSubmit", "Stop"):
        commands = [h["command"] for m in merged["hooks"][event] for h in m["hooks"]]
        assert commands == [new], event
    assert all(c.endswith("updated") for c in changed)
    assert hooks.is_our_hook(old) and hooks.is_our_hook(new)
    assert not hooks.is_our_hook("prettier --write")


# ------------------------------------------------------------ agent wiring

def test_old_context_block_is_replaced_in_place(tmp_path):
    path = tmp_path / "AGENTS.md"
    path.write_text("mine above\n\n<!-- mem:start -->\nold text\n<!-- mem:end -->\n\nmine below\n",
                    encoding="utf-8")
    text, changed = agents.merge_context_file(path, agents.CONTEXT_INSTRUCTIONS)
    assert changed and "mem:start" not in text and "old text" not in text
    assert text.count(agents.BLOCK_START) == 1
    assert text.startswith("mine above") and text.rstrip().endswith("mine below")


def test_old_codex_block_is_replaced_not_duplicated(tmp_path):
    current = ('model = "x"\n\n# >>> mem start\n[mcp_servers.mem]\ncommand = "py"\n'
               'args = ["-m", "mem", "mcp"]\n# <<< mem end\n')
    updated, changed = agents.merge_codex_toml(current, agents.render_codex_block(tmp_path))
    assert changed and "[mcp_servers.mem]" not in updated
    assert updated.count("[mcp_servers.leel]") == 1 and updated.startswith('model = "x"')


def test_gemini_moves_our_old_server_and_leaves_a_foreign_one(tmp_path):
    ours = {"mcpServers": {"mem": {"command": "py", "args": ["-m", "mem", "mcp"]}}}
    merged, changed = agents.merge_gemini_settings(ours, tmp_path)
    assert changed and set(merged["mcpServers"]) == {"leel"}

    foreign = {"mcpServers": {"mem": {"command": "some-other-memory-tool"}}}
    merged, _ = agents.merge_gemini_settings(foreign, tmp_path)
    assert merged["mcpServers"]["mem"] == {"command": "some-other-memory-tool"}
    assert "leel" in merged["mcpServers"]


def test_shim_finds_leel_beside_it_when_only_mem_is_mapped(tmp_path):
    """The author's machine has an editable install from before the rename
    whose finder maps only `mem` to the checkout. After the rename, `leel`
    is not on sys.path through it; the shim must still find its sibling."""
    finder = tmp_path / "only_mem_finder.py"
    finder.write_text(
        "import importlib.util, sys\n"
        "class F:\n"
        "    @classmethod\n"
        "    def find_spec(cls, name, path=None, target=None):\n"
        "        if name == 'mem':\n"
        f"            return importlib.util.spec_from_file_location('mem', {str(ROOT / 'mem' / '__init__.py')!r},\n"
        f"                submodule_search_locations=[{str(ROOT / 'mem')!r}])\n"
        "sys.meta_path.insert(0, F)\n", encoding="utf-8")
    code = ("import sys; sys.path[:] = [p for p in sys.path if p not in ('', %r)]; "
            "import only_mem_finder, mem, mem.recall, leel.recall; "
            "assert mem.recall is leel.recall; print('ok')") % str(ROOT)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = str(tmp_path)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env=env, cwd=str(tmp_path), timeout=60)
    assert out.stdout.strip() == "ok", out.stderr
