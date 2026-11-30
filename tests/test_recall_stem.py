"""Retrieval matches word forms, not just exact tokens, and the gates still hold.

Synthetic vault, deliberately unrelated to the demo corpus, so these tests say
nothing about the benchmark questions and everything about the mechanism.
"""
from pathlib import Path

import pytest

from leel import indexer as ix
from leel import recall as rc
from leel.stem import stem


# Vectors from Porter's published sample vocabulary.
@pytest.mark.parametrize("word,expected", [
    ("caresses", "caress"), ("ponies", "poni"), ("cats", "cat"), ("feed", "feed"),
    ("agreed", "agre"), ("plastered", "plaster"), ("motoring", "motor"),
    ("sing", "sing"), ("conflated", "conflat"), ("hopping", "hop"),
    ("falling", "fall"), ("filing", "file"), ("happy", "happi"),
    ("relational", "relat"), ("conditional", "condit"), ("digitizer", "digit"),
    ("vietnamization", "vietnam"), ("hopefulness", "hope"),
    ("sensibiliti", "sensibl"), ("triplicate", "triplic"), ("formative", "form"),
    ("electrical", "electr"), ("goodness", "good"), ("allowance", "allow"),
    ("replacement", "replac"), ("adjustment", "adjust"), ("adoption", "adopt"),
    ("homologous", "homolog"), ("effective", "effect"), ("bowdlerize", "bowdler"),
    ("rate", "rate"), ("cease", "ceas"), ("controll", "control"), ("roll", "roll"),
    ("generalizations", "gener"), ("oscillators", "oscil"),
])
def test_porter_reference_vectors(word, expected):
    assert stem(word) == expected


def test_inflections_meet_at_one_stem():
    for a, b in (("released", "release"), ("working", "work"), ("migrated", "migration"),
                 ("contacted", "contact"), ("opens", "open"), ("hosting", "hosts")):
        assert stem(a) == stem(b), (a, b)


NOTE = """---
id: project-ledgerline
type: project
salience: 6
created: 2026-03-01
updated: 2026-03-02
---
# Ledgerline

## Current facts

- licence:: release under the Apache licence (valid_from: 2026-03-02)
- database:: migration to Postgres finished (valid_from: 2026-03-02)
"""


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    (tmp_path / "projects").mkdir()
    (tmp_path / "projects" / "ledgerline.md").write_text(NOTE, encoding="utf-8")
    (tmp_path / "people").mkdir()
    (tmp_path / "people" / "oren-sato.md").write_text(
        NOTE.replace("project-ledgerline", "person-oren-sato").replace("type: project", "type: person")
            .replace("# Ledgerline", "# Oren Sato")
            .replace("- licence:: release under the Apache licence", "- role:: maintainer of Ledgerline")
            .replace("- database:: migration to Postgres finished", "- city:: Lisbon"),
        encoding="utf-8")
    ix.write_index(tmp_path)
    return tmp_path


def test_an_inflected_question_reaches_the_note(vault, monkeypatch):
    query = "under which licence was Ledgerline released after they migrated"
    block = rc.context_block(vault, query)
    assert "Apache" in block
    # The same question with exact-token matching: "released" and "migrated" are
    # words the vault has never seen, coverage falls under the floor, silence.
    monkeypatch.setattr(rc, "STEM", False)
    assert rc.context_block(vault, query) == ""


def test_possessives_do_not_count_as_unknown_topic_words(vault):
    explained = rc.explain(ix.load_index(vault), "who maintains its licence for Ledgerline")
    assert "it" not in explained["unknown_tokens"] and "its" not in explained["content_tokens"]


@pytest.mark.parametrize("junk", [
    "what is the capital of france",
    "how do i bake sourdough bread",
    "which cloud provider hosts the build server",
])
def test_stemming_does_not_open_the_gates_to_junk(vault, junk):
    assert rc.context_block(vault, junk) == ""


def test_explain_names_the_stage_that_silenced_a_query(vault):
    index = ix.load_index(vault)
    assert rc.explain(index, "what is her cat called")["stage"] == "no-lexical-hit"
    assert rc.explain(index, "who maintains Ledgerline")["stage"] == "passed-gates"
    stage = rc.explain(index, "does Ledgerline ship a cloud provider hosting server deal")["stage"]
    assert stage == "coverage-gate"
