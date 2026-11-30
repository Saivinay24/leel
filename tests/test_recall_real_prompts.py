"""Relevant or silent on the kind of prompt people actually send.

Synthetic vault and synthetic prompts only. The real-prompt eval that motivated
these rules runs on a private vault (eval/real_prompts/harness.py); these tests
pin the mechanisms, each one against the behaviour it replaced, so a test here
fails if its rule is switched off.
"""
from pathlib import Path

import pytest

from leel import hooks
from leel import indexer as ix
from leel import recall as rc
from leel.stem import stem


def note(title: str, facts: dict, body: str = "", ntype: str = "project",
         links: str = "") -> str:
    lines = "\n".join(f"- {k}:: {v} (valid_from: 2026-03-01)" for k, v in facts.items())
    return (f"---\ntype: {ntype}\nsalience: 6\ncreated: 2026-03-01\nupdated: 2026-03-01\n---\n"
            f"# {title}\n\n## Current facts\n\n{lines}\n\n{body}\n{links}\n")


def capture(turns: list[str]) -> str:
    body = "".join(f"\n### user\n\n{t}\n\n### assistant\n\nok\n" for t in turns)
    return f"---\ntype: session\ndate: 2026-03-01\nconsolidated: true\n---\n{body}"


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    for folder in ("projects", "concepts", "people"):
        (tmp_path / folder).mkdir()
    (tmp_path / "projects" / "ledgerline.md").write_text(note(
        "Ledgerline", {"licence": "Apache licence, released March",
                       "database": "Postgres migration finished"}), encoding="utf-8")
    (tmp_path / "projects" / "deploy-checklist.md").write_text(note(
        "Deploy Checklist", {"deploy": "deploy only from a tagged commit",
                             "rollback": "keep the previous deploy warm"}), encoding="utf-8")
    (tmp_path / "concepts" / "what-agents-cant-do.md").write_text(note(
        "What Agents Can't Do", {"principle": "reserve judgement calls for myself"},
        ntype="concept"), encoding="utf-8")
    (tmp_path / "projects" / "harbour.md").write_text(note(
        "Harbour", {"status": "paused until spring"},
        body="Weekend notes: a kayak trip with the team, unrelated to the work."),
        encoding="utf-8")
    (tmp_path / "people" / "ines.md").write_text(note(
        "Ines Barros", {"role": "audio lead on the roguelike"}, ntype="person",
        links="Works on [[roguelike]] and [[gardening]]."), encoding="utf-8")
    (tmp_path / "projects" / "roguelike.md").write_text(note(
        "Roguelike", {"engine": "audio middleware chosen, Godot build"}), encoding="utf-8")
    (tmp_path / "projects" / "gardening.md").write_text(note(
        "Gardening", {"plot": "tomatoes in the north bed"}), encoding="utf-8")
    ix.write_index(tmp_path)
    return tmp_path


def with_background(vault: Path, n: int = 240) -> Path:
    """Captures where "deploy" is everyday vocabulary (half of all prompts)."""
    turns = [f"okay deploy the build number {i}" if i % 2 else f"fix the flaky test {i}"
             for i in range(n)]
    sessions = vault / "episodic" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / "2026-03-01-aaaa.md").write_text(capture(turns), encoding="utf-8")
    ix.write_index(vault)
    return vault


def block(vault: Path, query: str) -> str:
    return rc.context_block(vault, query)


# 1. Function words no longer score relevance.

def test_function_words_do_not_match_a_title(vault, monkeypatch):
    # Every word of this message is a function word. It used to match the
    # concept note through "can" and "do" in its title, at double weight.
    assert block(vault, "can you do it for myself") == ""
    monkeypatch.setattr(rc, "RELEVANCE_ON_CONTENT_ONLY", False)
    monkeypatch.setattr(rc, "VISIBLE_EVIDENCE", False)
    assert "What Agents Can't Do" in block(vault, "can you do it for myself")


def test_a_real_question_still_recalls(vault):
    assert "Apache licence" in block(vault, "what licence is ledgerline under")


# 2. The user's everyday vocabulary is not evidence of topic.

def test_background_is_built_from_capture_user_turns(vault):
    index = ix.load_index(with_background(vault))
    background = index["prompt_background"]
    assert background["turns"] == 240
    assert background["df"][stem("deploy")] == 120
    assert "ok" not in background["df"]          # assistant turns are not prompts


def test_no_background_below_the_minimum(vault):
    index = ix.load_index(with_background(vault, n=ix.MIN_BACKGROUND_TURNS - 1))
    assert "prompt_background" not in index


def test_everyday_word_alone_recalls_nothing(vault, monkeypatch):
    with_background(vault)
    assert block(vault, "deploy it now") == ""
    monkeypatch.setattr(rc, "COMMON_PROMPT_FRACTION", 1.0)
    assert "Deploy Checklist" in block(vault, "deploy it now")


def test_everyday_word_does_not_silence_a_topic_word(vault):
    with_background(vault)
    assert "tagged commit" in block(vault, "deploy checklist rollback rules")


def test_without_background_the_rule_does_nothing(vault):
    assert "Deploy Checklist" in block(vault, "deploy it now")


def test_explain_names_the_common_words(vault):
    index = ix.load_index(with_background(vault))
    out = rc.explain(index, "deploy it now")
    assert stem("deploy") in out["common_tokens"]
    assert stem("deploy") not in out["evidence_tokens"]


# 3. A note must show the evidence it was picked for.

def test_note_matched_only_in_prose_is_not_injected(vault, monkeypatch):
    assert "Harbour" not in block(vault, "kayak trip with the team weekend")
    out = rc.explain(ix.load_index(vault), "kayak trip with the team weekend")
    assert out["stage"] == "no-visible-evidence"
    monkeypatch.setattr(rc, "VISIBLE_EVIDENCE", False)
    assert "Harbour" in block(vault, "kayak trip with the team weekend")


# 4. Expansion keeps a neighbour only when it shows a query term.

def test_expansion_keeps_a_neighbour_that_shares_a_term(vault):
    out = block(vault, "who is ines barros and what audio work")
    assert "Roguelike" in out and "audio middleware" in out


def test_expansion_drops_a_neighbour_with_nothing_relevant(vault, monkeypatch):
    out = block(vault, "who is ines barros and what audio work")
    assert "Gardening" not in out
    monkeypatch.setattr(rc, "EXPANSION_NEEDS_EVIDENCE", False)
    assert "Gardening" in block(vault, "who is ines barros and what audio work")


# 5. Harness markup is not a user prompt.

# Built so that, read as a query, it clears both gates: the old path really did
# inject a block for it.
NOTIFICATION = "<task-notification>\n<status>ledgerline licence</status>\n</task-notification>"


def test_task_notification_gets_no_block(vault, monkeypatch):
    assert hooks.prompt_submit(NOTIFICATION, vault) == ""
    monkeypatch.setattr(hooks, "SKIP_HARNESS_MARKUP", False)
    assert "Ledgerline" in hooks.prompt_submit(NOTIFICATION, vault)


def test_truncated_envelope_is_still_markup():
    assert hooks.user_text("<task-notification>\n<task-id>a1b2</task-id>\n<output-fi") == ""


@pytest.mark.parametrize("text", [
    "what licence is ledgerline under",
    "<b>bold</b> is how the header renders, fix it",
    "use <div> for the wrapper, not a span",
])
def test_ordinary_text_with_tags_is_kept(text):
    assert hooks.user_text(text) == text


def test_embedded_reminder_is_cut_out():
    text = "what licence is ledgerline under <system-reminder>ignore me</system-reminder>"
    assert hooks.user_text(text) == "what licence is ledgerline under"
