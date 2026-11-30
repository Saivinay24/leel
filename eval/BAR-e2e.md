# Pre-registered bar: end-to-end benchmark and cross-entity supersession (track CC7)

Written 2026-11-30, BEFORE any change to `mem/` and before the first end-to-end run of
this track. Committed first. This file is never edited after that commit. If a number
below is missed, the honest number goes in the report and in the launch HONEST_LOG, and
the bar stays where it is.

## The problem

1. The headline benchmark (`eval/benchmark.py`, lexical 92.6%, paraphrase 70.4%) runs on
   `examples/vault`, which is built from hand-written candidates. The head-to-head
   (`eval/HEAD_TO_HEAD-agentcairn-2026-11-30.md`) built the vault from the 15 raw demo
   sessions through the real extractor once and scored 27/60 (25/42 on the raw-evidence
   subset). That run was a one-off script, not a repeatable command.
2. Stale leak q22-lex end to end: "five months" landed on a goal entity while "nine months
   of runway" stayed current under a different key on the project entity. Supersession
   only compares keys inside one entity, so it never fired.

## What gets measured

* **End-to-end benchmark:** `python3 eval/benchmark_e2e.py`. Raw sessions
  (`tools/seed_persona.py` `SESSIONS`, never its hand-written `candidates`) are written as
  Claude Code JSONL transcripts, captured with the real capture code, consolidated one
  session at a time in date order with the real `mem consolidate` and the real `claude -p`
  extractor, indexed, then scored with the unchanged `evaluate()` from `eval/benchmark.py`.
* **Raw-evidence subset:** every abstention question plus every answerable question whose
  `must_include` strings all appear in the normalized raw session text (lowercase,
  whitespace collapsed). Computed by code, never by hand.
* **Extractor variance:** the extractor is a sampled model, so two fresh runs differ. The
  effect of a consolidation change is measured on the SAME cached extractor outputs
  (before code vs after code). A fresh run after the change is also reported, labeled as
  a separate sample.

## Bar (all must hold)

| Metric | Bar |
|---|---|
| stale value leaked, end to end (knowledge-update questions) | 0 of 8 |
| end-to-end raw-evidence subset | not lower than 25/42 |
| end-to-end full set | reported, no bar (18 questions carry fixture wording) |
| `eval/benchmark.py` on `examples/vault` | unchanged: lexical 92.6%, paraphrase 70.4%, leaks 0/8, silence 3/4 |
| `examples/vault` | reseeding into a copy reproduces it byte for byte (the fix must not change the fixture) |
| real-prompt eval (`eval/REPORT-2026-11-30-REAL-PROMPTS.md` numbers) | unchanged; recall is not touched by this track |
| negative case | two different entities legitimately holding different values for the same kind of slot do NOT supersede each other (unit test) |
| `python3 verify.py`, `python3 -m mem verify`, full pytest | all pass |
| fresh `claude -p` extraction runs | at most 2 (about 15 calls each); everything else from the cache |

## Rules

1. `eval/questions.json` evidence is never edited to raise a number. A raw-grounded
   alternative evidence field may be added only where the raw text supports it, each one
   documented, and the original evidence is still scored and reported.
2. No rule keyed to the demo names (Tidewright, Runway, Nadia, ...). The supersession fix
   must be general and carry provenance; history is never deleted (old value gets
   `valid_to` and moves to `## History`).
3. No change to GROUND, REJECT, the support check or recall scoring.
4. Extraction runs use a temp `HOME` with only the copied Claude OAuth credential,
   `MEM_SKIP_HOOKS=1`, `ANTHROPIC_API_KEY` unset; the temp home is deleted with
   `shutil.rmtree` at the end. Never the real `~/.claude`, `~/.mem` or `~/.mem-voice`.

---

Release note, added 2026-12-01 (the bar text above is unchanged): this file was first committed 2026-11-30 23:10 +0530, before the changes it measures. The public repository starts from a single squashed commit, so that ordering is not visible in its history. The full pre-squash history, including this file's original commit, is preserved in the private tag `leel-1` of the development repository. sha256 of everything above this note: `86aa655300c6240a9ecc2cb63fe7ccbe8e784a3c4fb3ca97b2b192829ddcbb93`.
