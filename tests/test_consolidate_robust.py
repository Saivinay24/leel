"""Consolidation robustness: big captures, the extractor input contract, and
per-source isolation.

Regression for the real failure in the consolidate log:
``OSError: [Errno 7] Argument list too long: 'claude'`` followed by
"`leel consolidate` exited 1". The prompt (catalog + whole transcript) went in
argv; a multi-MB capture blew past ARG_MAX, execve failed with E2BIG, and the
uncaught OSError killed the whole run, stalling every queued source behind it.

Every test drives a fake extractor script, never the real `claude`.
"""
from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from leel import consolidate as cs
from leel import core

# The fake extractor reads its prompt from stdin, or from its final argument
# when FAKE_ARGV=1, logs the call, and proposes one fact per "MARKER <n>" line
# it can see in the conversation log, quoting that line verbatim. Lines
# containing "POISON" make it exit non-zero with no output.
FAKE = r'''
import json, os, re, sys
prompt = sys.argv[-1] if os.environ.get("FAKE_ARGV") == "1" else sys.stdin.read()
log = prompt.split("CONVERSATION LOG:\n", 1)[-1]
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv_len": len(sys.argv), "prompt_chars": len(prompt),
                        "log_chars": len(log)}) + "\n")
if "POISON" in log:
    sys.exit(3)
m = re.search(r"SOURCE_ID: (\S+)", prompt)
src = m.group(1) if m else "probe"
cands = []
for m in re.finditer(r"^MARKER (\d+) [^\n]*$", log, re.M):
    cands.append({"kind": "fact", "entity_type": "project", "entity": "Bigproj",
                  "key": "marker_" + m.group(1), "content": "marker " + m.group(1) + " recorded",
                  "salience": 7, "category": "fact", "provenance": src,
                  "quote": m.group(0)})
print(json.dumps({"candidates": cands}))
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    script = tmp_path / "fake_extractor.py"
    script.write_text(FAKE, encoding="utf-8")
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("LEEL_EXTRACTOR_CMD", f"{shlex.quote(sys.executable)} {shlex.quote(str(script))}")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.delenv("LEEL_EXTRACTOR_INPUT", raising=False)
    monkeypatch.delenv("FAKE_ARGV", raising=False)
    monkeypatch.delenv("LEEL_EXTRACTOR_CHUNK_CHARS", raising=False)
    monkeypatch.delenv("LEEL_EXTRACTOR_MAX_CHUNKS", raising=False)

    def calls():
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]
    return calls


def big_transcript(total_chars: int, markers: int) -> str:
    """Filler conversation with `markers` MARKER lines spread evenly through it."""
    filler = "user: this is a long tool output line that carries no durable fact at all\n"
    lines_needed = total_chars // len(filler)
    step = max(1, lines_needed // markers)
    out = []
    n = 0
    for i in range(lines_needed):
        if i % step == 0 and n < markers:
            out.append(f"MARKER {n} the team decided item {n}\n")
            n += 1
        else:
            out.append(filler)
    return "".join(out)


def make_vault(tmp: Path) -> Path:
    vault = tmp / "vault"
    for sub in ("people", "projects", "concepts", "goals", "episodic/inbox",
                "episodic/sessions", "episodic/2026"):
        (vault / sub).mkdir(parents=True, exist_ok=True)
    return vault


def write_capture(vault: Path, name: str, body: str) -> Path:
    path = vault / "episodic" / "inbox" / f"{name}.md"
    path.write_text(f"---\nid: {name}\ntype: capture\nconsolidated: false\n---\n# {name}\n\n{body}",
                    encoding="utf-8")
    return path


def is_consolidated(path: Path) -> bool:
    fm, _ = core.read_note(path)
    return fm.get("consolidated") is True


# --------------------------------------------------------------------------- #
# 1. the E2BIG regression: a >2MB capture through extract()
# --------------------------------------------------------------------------- #


def test_a_2mb_capture_goes_through_extract_without_e2big(fake, monkeypatch):
    monkeypatch.setenv("LEEL_EXTRACTOR_MAX_CHUNKS", "50")  # cover all of it
    text = big_transcript(2_500_000, markers=5)
    assert len(text) > 2_000_000
    candidates, failed = cs.extract(text, "huge-session", "(vault is empty)")
    assert failed is False
    assert sorted(c["key"] for c in candidates) == [f"marker_{i}" for i in range(5)]
    calls = fake()
    assert calls, "extractor never ran"
    # stdin is the default contract: the prompt is not in argv at all.
    assert all(c["argv_len"] == 1 for c in calls)


def test_check_extractor_uses_the_same_stdin_path(fake, tmp_path, monkeypatch):
    ok, message = cs.check_extractor()
    assert ok, message
    assert fake()[-1]["argv_len"] == 1  # probe arrived on stdin, not argv


def test_argv_mode_is_an_explicit_opt_in_for_old_custom_extractors(fake, monkeypatch):
    monkeypatch.setenv("LEEL_EXTRACTOR_INPUT", "argv")
    monkeypatch.setenv("FAKE_ARGV", "1")
    candidates, failed = cs.extract("MARKER 7 small session\n", "s1", "(vault is empty)")
    assert failed is False
    assert [c["key"] for c in candidates] == ["marker_7"]
    assert fake()[-1]["argv_len"] == 2  # prompt was the final argument
    ok, message = cs.check_extractor()
    assert ok, message


def test_unknown_input_mode_is_a_clear_failure_not_a_guess(fake, monkeypatch):
    monkeypatch.setenv("LEEL_EXTRACTOR_INPUT", "pipe")
    candidates, failed = cs.extract("MARKER 1 x\n", "s1", "(vault is empty)")
    assert (candidates, failed) == ([], True)
    ok, message = cs.check_extractor()
    assert not ok and "LEEL_EXTRACTOR_INPUT" in message


# --------------------------------------------------------------------------- #
# 2. per-call input bound: chunking
# --------------------------------------------------------------------------- #


def test_chunk_text_is_lossless_ordered_and_bounded():
    text = big_transcript(600_000, markers=20)
    chunks = cs.chunk_text(text, 50_000)
    assert "".join(chunks) == text
    assert all(len(c) <= 50_000 for c in chunks)
    assert len(chunks) >= 12
    # cuts land on line boundaries, so no MARKER line is split across chunks
    assert all(c.endswith("\n") for c in chunks[:-1])
    # one giant line still gets hard-cut, losslessly
    blob = "x" * 10_500
    assert "".join(cs.chunk_text(blob, 1_000)) == blob
    assert cs.chunk_text("", 1_000) == [""]


def test_select_chunks_spreads_from_first_to_last_in_order():
    assert cs.select_chunks(list("abc"), 8) == [0, 1, 2]
    picked = cs.select_chunks(list(range(100)), 8)
    assert picked[0] == 0 and picked[-1] == 99 and len(picked) == 8
    assert picked == sorted(picked)


def test_big_capture_is_chunked_and_every_call_is_bounded(fake, monkeypatch):
    monkeypatch.setenv("LEEL_EXTRACTOR_CHUNK_CHARS", "200000")
    text = big_transcript(1_000_000, markers=10)
    candidates, failed = cs.extract(text, "big", "(vault is empty)")
    assert failed is False
    calls = fake()
    assert len(calls) == len(cs.chunk_text(text, 200_000)) >= 5
    assert max(c["log_chars"] for c in calls) <= 200_001  # chunk + trailing newline of the prompt
    assert sorted(int(c["key"].split("_")[1]) for c in candidates) == list(range(10))
    assert all(c["provenance"] == "big" for c in candidates)


def test_chunk_cap_is_enforced_and_logged(fake, monkeypatch, capsys):
    monkeypatch.setenv("LEEL_EXTRACTOR_CHUNK_CHARS", "100000")
    monkeypatch.setenv("LEEL_EXTRACTOR_MAX_CHUNKS", "3")
    text = big_transcript(1_000_000, markers=10)
    candidates, failed = cs.extract(text, "huge", "(vault is empty)")
    assert failed is False
    assert len(fake()) == 3
    err = capsys.readouterr().err
    assert "capped at 3 chunks" in err and "not sent to the extractor" in err
    # first and last pieces always covered
    assert "marker_0" in {c["key"] for c in candidates}


def test_one_failing_chunk_fails_the_whole_source(fake, monkeypatch):
    monkeypatch.setenv("LEEL_EXTRACTOR_CHUNK_CHARS", "100000")
    text = big_transcript(300_000, markers=4) + "POISON line\n"
    candidates, failed = cs.extract(text, "half", "(vault is empty)")
    assert (candidates, failed) == ([], True)


def test_ground_check_runs_against_the_original_source_not_the_chunk(fake, tmp_path, monkeypatch):
    """A candidate quoting a line that is in the capture is kept; one whose
    quote exists nowhere in the capture is dropped, chunking or not."""
    monkeypatch.setenv("LEEL_EXTRACTOR_CHUNK_CHARS", "100000")
    vault = make_vault(tmp_path)
    body = big_transcript(400_000, markers=6)
    src = write_capture(vault, "chunked", body)
    real_extract = cs.extract_reason

    def with_a_fabrication(text, source_id, catalog):
        got, reason = real_extract(text, source_id, catalog)
        assert body.strip() in text  # extraction got the whole capture, not a chunk
        fabricated = dict(got[0], key="fabricated", quote="MARKER 99 never said this")
        return got + [fabricated], reason

    monkeypatch.setattr(cs, "extract_reason", with_a_fabrication)
    report = cs.run(vault)
    assert [d["key"] for d in report["ungrounded"]] == ["fabricated"]
    assert is_consolidated(src)
    assert len(fake()) >= 4


# --------------------------------------------------------------------------- #
# 3. isolation: one bad source never kills the run
# --------------------------------------------------------------------------- #


def three_sources(vault: Path, middle: str) -> tuple[Path, Path, Path]:
    a = write_capture(vault, "a-good", "MARKER 1 the demo moves to friday\n")
    b = write_capture(vault, "b-bad", middle)
    c = write_capture(vault, "c-good", "MARKER 2 the launch stays in march\n")
    return a, b, c


def test_real_e2big_in_argv_mode_is_isolated_to_its_source(fake, tmp_path, monkeypatch):
    """The exact failure from the log, for real: argv mode, chunking out of
    the way, a 2.5MB capture -> execve raises E2BIG. Before the fix that
    OSError escaped run() and killed the pass."""
    monkeypatch.setenv("LEEL_EXTRACTOR_INPUT", "argv")
    monkeypatch.setenv("FAKE_ARGV", "1")
    monkeypatch.setenv("LEEL_EXTRACTOR_CHUNK_CHARS", "5000000")
    vault = make_vault(tmp_path)
    a, b, c = three_sources(vault, big_transcript(2_500_000, markers=3))
    report = cs.run(vault)
    assert is_consolidated(a) and is_consolidated(c)
    assert not is_consolidated(b)
    assert [f["source"] for f in report["failed_sources"]] == ["b-bad"]
    assert "Argument list too long" in report["failed_sources"][0]["reason"]
    assert report["extractor_failed"] is False  # others produced candidates
    assert len(report["kept"]) == 2
    assert any("marker_1" in line for line in report["log"])
    assert any("marker_2" in line for line in report["log"])


def test_unexpected_exception_in_one_source_is_isolated(fake, tmp_path, monkeypatch):
    vault = make_vault(tmp_path)
    a, b, c = three_sources(vault, "MARKER 3 fine text\n")
    real_extract = cs.extract_reason

    def boom(text, source_id, catalog):
        if source_id == "b-bad":
            raise RuntimeError("extractor wrapper exploded")
        return real_extract(text, source_id, catalog)

    monkeypatch.setattr(cs, "extract_reason", boom)
    report = cs.run(vault)
    assert is_consolidated(a) and is_consolidated(c) and not is_consolidated(b)
    assert report["failed_sources"] == [
        {"source": "b-bad", "reason": "RuntimeError: extractor wrapper exploded"}]


def test_partial_failure_exits_zero_and_is_listed_in_the_summary(fake, tmp_path, monkeypatch, capsys):
    vault = make_vault(tmp_path)
    a, b, c = three_sources(vault, "POISON this one always fails\n")
    monkeypatch.setenv("LEEL_DIR", str(vault))
    rc = cs.main([])
    out = capsys.readouterr()
    assert rc == 0
    assert "failed 1 (left unconsolidated, retried next pass): b-bad" in out.out
    assert is_consolidated(a) and is_consolidated(c) and not is_consolidated(b)


def test_every_source_failing_still_exits_non_zero(fake, tmp_path, monkeypatch, capsys):
    vault = make_vault(tmp_path)
    write_capture(vault, "x", "POISON one\n")
    write_capture(vault, "y", "POISON two\n")
    monkeypatch.setenv("LEEL_DIR", str(vault))
    rc = cs.main([])
    out = capsys.readouterr()
    assert rc == 1
    assert "FAIL:" in out.err and "x, y" in out.err


def test_onboarding_uses_the_same_isolation(fake, tmp_path):
    from leel import onboard
    vault = make_vault(tmp_path)
    a, b, c = three_sources(vault, "POISON this section always fails\n")
    report = onboard.consolidate_captures(vault, [a, b, c])
    assert [f["source"] for f in report["failed_sources"]] == ["b-bad"]
    assert report["extractor_failed"] is False
    assert is_consolidated(a) and is_consolidated(c) and not is_consolidated(b)


def test_extractor_cannot_redirect_provenance(monkeypatch):
    monkeypatch.setattr(cs, "_extract_one", lambda *args: (
        [{"provenance": "different-session"}], None))
    candidates, error = cs.extract_reason("source text", "actual-session", "")
    assert error is None
    assert candidates[0]["provenance"] == "actual-session"
