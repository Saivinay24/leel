"""eval/benchmark_e2e.py: the subset rule and the capture step, no model calls."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "eval"))

import benchmark_e2e as e2e  # noqa: E402
from leel import capture, core  # noqa: E402


def test_raw_evidence_subset_is_computed_by_rule():
    questions = json.loads((REPO / "eval" / "questions.json").read_text())["questions"]
    raw = e2e.raw_text()
    subset = [q for q in questions if e2e.raw_grounded(q, raw)]
    assert len(subset) == 42
    assert all(q.get("expect") == "abstain" or
               all(e2e.norm(m) in raw for m in q["must_include"]) for q in subset)
    # seeder wording, never said in a session, is out of the subset
    out = {q["id"] for q in questions} - {q["id"] for q in subset}
    assert "q04-lex" in out and len(out) == 18


def test_transcripts_go_through_the_real_capture_with_their_own_dates(tmp_path):
    session = e2e.SESSIONS[0]
    transcript = e2e.write_transcript(tmp_path, session)
    path = capture.write_session(tmp_path / "vault", str(transcript), session["project"], session["id"])
    assert path.name == f"{session['date']}-{session['id']}.md"
    frontmatter, body = core.read_note(path)
    assert frontmatter["consolidated"] is False
    for _, text in session["turns"]:
        assert e2e.norm(text) in e2e.norm(body)
