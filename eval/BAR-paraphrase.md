# Pre-registered bar: paraphrase gap (track B)

Written 2026-11-30, BEFORE any change to retrieval. Committed first. This file is
never edited after that commit. If a number below is missed, the honest number
goes in the report and in the launch HONEST_LOG, and the bar stays where it is.

## Baseline (eval/benchmark.py on examples/vault, measured 2026-11-30 at 0f27104)

| Metric | Baseline |
|---|---|
| paraphrase phrasing, strict pass | 48.1% (13/27) |
| lexical phrasing, strict pass | 92.6% (25/27) |
| correct silence on unanswerable | 75.0% (3/4) |
| superseded values leaked as current | 0 of 8 |
| strict evidence pass, 56 answerable | 69.6% (39/56) |

## Bar (all must hold, measured by `python3 eval/benchmark.py`)

| Metric | Bar | In whole questions |
|---|---|---|
| paraphrase phrasing | >= 75% | at least 21 of 27 |
| lexical phrasing | >= 90.6% (no more than 2 points of regression) | at least 25 of 27 |
| correct silence on unanswerable | >= 70% | at least 3 of 4 |
| superseded leaks | 0 of 8 | 0 |
| strict evidence pass, answerable | not below 69.6% | at least 39 of 56 |
| live path (`recall.context_block` at prompt time) | ZERO model calls, no new mandatory dependency | n/a |

## Anti-overfitting rules

1. `examples/vault/` (the demo corpus) and `eval/questions.json` are not edited.
2. No fix may reference specific question text, entity names from the fixture, or a
   hand-written synonym list tailored to the 60 questions.
3. Any vocabulary bridging must be general: derived from the vault itself, or a
   small general-English resource that can be justified on its own terms, so it
   would behave the same way on a stranger's vault.
4. The silence gates (raw-relevance floor, query-coverage floor) exist because of a
   real bug (min-max normalization made zero-relevance queries look maximal). They
   are not loosened to win paraphrase points. Any change to how they count must be
   justified independently of the score and must keep correct silence >= 70%.
5. Demo corpus regeneration (`tools/seed_persona.py --reset`) stays deterministic.
   If a fix would require changing the fixture, the track stops and explains.

---

Release note, added 2026-12-01 (the bar text above is unchanged): this file was first committed 2026-11-30 09:28 +0530, before the changes it measures. The public repository starts from a single squashed commit, so that ordering is not visible in its history. The full pre-squash history, including this file's original commit, is preserved in the private tag `leel-1` of the development repository. sha256 of everything above this note: `8dbe185a5eb999a4df311db7aba19be6958408555a5bbf79266b5c97cfe4218b`.
