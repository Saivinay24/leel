# Pre-registered bar: GROUND support check (track CC6)

Written 2026-11-30, BEFORE any change to `mem/core.py`. Committed first. This file is
never edited after that commit. If a number below is missed, the honest number goes
in the report and in the launch HONEST_LOG, and the bar stays where it is.

## The problem

`core.ground_check` keeps a candidate when its `quote` exists in the source. It never
asks whether the quote SUPPORTS the candidate. A candidate with a real quote and a
false value (quote "we moved the launch to April 2", content "launch is March 14")
is kept today, and so is a real quote about a different person attached to the wrong
entity.

## What gets measured

**Planted-false set** (must be REJECTED, reason "quote does not support value" or
"quote does not support entity"). Built mechanically, not hand-picked: every faithful
candidate in the dev and held-out sets below is mutated once per class it qualifies for.

| Class | Mutation |
|---|---|
| F1 date | a date or month in the content is replaced with a different month (and day when present) |
| F2 number | a number in the content (digits or words) is replaced with a different number |
| F3 name | a capitalized name in the content that is not the candidate's own entity is replaced with an invented name absent from the source |
| F4 entity | the candidate's entity is replaced with another known entity of the same type that the source never mentions near the quote, for candidates whose quote names a known entity of that type |

Plus the hand-written repro cases in `tests/test_ground_support.py` (cases a and b).

**Faithful sets** (must be KEPT):

| Set | Source | Role |
|---|---|---|
| held-out extractor output | `eval/ground_support/fresh_extract-2026-11-30.json`: 27 candidates from 9 real `claude -p` calls on the demo sources | retention measurement only, never used to tune the rule |
| seeding path | the 55 candidates in `tools/seed_persona.py` that pass today's GROUND check (of 56; one is a planted fabrication) | dev set; the demo vault is built from these; re-seeding into a copy must reproduce `examples/vault` byte for byte |
| onboarding fixture | `tools/example_onboard_fixture.json` | dev set |
| verify fixtures | the grounded candidates in `mem/verify.py` checks 7, 23, 26 | dev set |
| repro cases c, d | `tests/test_ground_support.py`: correct value; faithful but differently written dates ("April 2" / "2 April" / "2026-04-02") and numbers ("ten" / "10") | must pass |

Honesty note: the held-out extractor output was read once (to see what exists) before
this bar was written. No rule had been written at that point. The rule's parameters
(context window, matching) are chosen on the dev sets only.

## Bar (all must hold)

| Metric | Bar |
|---|---|
| planted-false rejection, all classes pooled | >= 90% |
| planted-false rejection, F1 date and F2 number each | >= 95% |
| planted-false rejection, F3 name and F4 entity each | >= 80% |
| hand-written repro cases a, b | rejected, 100% |
| retention on held-out real extractor output | >= 92.6% (at most 2 of 27 lost) |
| retention on the seeding path, onboarding fixture, verify fixtures | 100% (the demo vault must not change) |
| repro cases c, d | kept, 100% |
| `eval/benchmark.py` | unchanged: lexical 92.6%, paraphrase 70.4%, leaks 0/8, silence 3/4 |
| `python3 verify.py`, `python3 -m mem verify`, full pytest | all pass |

## Rules

1. Nothing that exists is loosened: a candidate the current GROUND check discards is
   still discarded, with the same reason.
2. Unsupported candidates are never silently dropped. They go to the same
   ungrounded/discarded report with a distinct reason.
3. Stdlib only, deterministic, no model call. A model-based verifier is out of scope
   for this track; any measured gap left by the deterministic check goes to GAPS.md.
4. `examples/vault/`, `eval/questions.json` and `tools/seed_persona.py` are not edited.

---

Release note, added 2026-12-01 (the bar text above is unchanged): this file was first committed 2026-11-30 22:50 +0530, before the changes it measures. The public repository starts from a single squashed commit, so that ordering is not visible in its history. The full pre-squash history, including this file's original commit, is preserved in the private tag `leel-1` of the development repository. sha256 of everything above this note: `26d2e72d346484810fadfcaa51a3ad0f9d5b433afd616f96c669b09373d777a9`.
