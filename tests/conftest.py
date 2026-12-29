"""Suite-wide isolation.

hands.level() writes its decision down the first time it is asked on a
machine that never chose one (hands.settle_default). Anything that builds the
voice prompt asks it, so without this a test run on a machine with no
~/.leel-voice/hands.json would create one in the real home. Every test gets its
own LEEL_VOICE_HOME; a test that sets its own still wins (it runs later).

Same for Leel's machine-local pass state (LEEL_STATE_DIR: locks, last-pass
status, last-prompt record), and the background pass is OFF by default: a
SessionStart fired by a test against a vault with pending captures would
otherwise spawn a detached `claude -p` consolidation. Tests of the auto pass
turn it back on with their own LEEL_CONSOLIDATE_EVERY and a fake extractor.

Every LEEL_* and pre-rename MEM_* variable is cleared first: one inherited from
the developer's shell, or leaked by an in-process call that exports the vault
(set_env), must not decide which vault or extractor a later test sees.
"""
import os

import pytest


@pytest.fixture(autouse=True)
def _private_mem_voice_home(tmp_path_factory, monkeypatch):
    for key in [k for k in os.environ if k.startswith(("LEEL_", "MEM_"))]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("LEEL_VOICE_HOME", str(tmp_path_factory.mktemp("leel-voice-home")))
    monkeypatch.setenv("LEEL_STATE_DIR", str(tmp_path_factory.mktemp("leel-state")))
    monkeypatch.setenv("LEEL_CONSOLIDATE_EVERY", "off")
    # Per-session injection ledger (leel.injected) lives in ~/.leel/sessions,
    # resolved at import. A test that passes a session_id must not leave a
    # file there, or the next run's identical session id dedups its block away.
    from leel import injected
    monkeypatch.setattr(injected, "STATE_DIR", tmp_path_factory.mktemp("leel-sessions"))


@pytest.fixture(autouse=True)
def _no_real_other_agents(monkeypatch):
    """The session lists and the import also read OpenCode, Codex, ... through
    their CLIs. A test must never see the developer's real sessions in those
    stores, so the non-Claude adapters report nothing unless a test patches
    `adapters.installed` itself (test_any_agent_sessions does)."""
    from leel import adapters
    real = adapters.installed
    monkeypatch.setattr(adapters, "installed",
                        lambda: [a for a in real() if a.name == "claude"])
