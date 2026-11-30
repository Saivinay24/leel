# Paraphrase gap: report, 2026-11-30

> Commit ids in this file refer to the private pre-release development history, preserved in the tag `leel-1`. The public repository starts from a single squashed commit.

The bar was fixed before any retrieval change, in [`BAR-paraphrase.md`](BAR-paraphrase.md) (commit `7c8dfe8`), and was not edited afterwards. Raw numbers: [`RESULTS-2026-11-30.json`](RESULTS-2026-11-30.json).

## Result against the bar

| Metric | Before | After | Bar | Met |
|---|---|---|---|---|
| paraphrase | 48.1% (13/27) | **70.4% (19/27)** | 75% (21/27) | **no** |
| lexical | 92.6% (25/27) | 92.6% (25/27) | 90.6% | yes |
| correct silence | 3/4 | 3/4 | 70% | yes |
| superseded values leaked | 0/8 | 0/8 | 0 | yes |
| strict evidence, 56 answerable | 69.6% (39/56) | **82.1% (46/56)** | 69.6% | yes |
| model calls on the live path | 0 | 0 (stdlib only) | 0 | yes |

The paraphrase bar is missed by two questions. That is the honest number, and it was not tuned around.

Side effects: multi-hop rose from 66.7% to 100% and single-hop from 83.3% to 93.3%, because several of those questions were paraphrased ones silenced by the same gate. On the demo vault recall takes 0.42 ms before and 0.44 ms after. On a real 541-note vault it takes 2.3 ms before and 3.4 ms after.

## Diagnosis: what silenced each failing paraphrased question (baseline)

| Stage | Count |
|---|---|
| vocabulary coverage gate | 12 |
| IDF-mass gate | 1 |
| passed both gates, answer withheld by block policy | 1 |
| ranking | 0 |
| hop expansion | 0 |

In 13 of the 14 failures, the right note was already ranked in the top 3. The coverage gate judged the question to be about something the vault had never heard of. The words it treated as unknown fell into three groups:
1. Inflections of words the vault knows (released/release, working/work).
2. Function words missing from the stopword list ("its", "these").
3. True synonyms ("financial cushion" for runway, "terms" for licence).

## What was tried and rejected

Each variant was a full benchmark run with everything else held fixed.

| Variant | Paraphrase | Silence | Why rejected |
|---|---|---|---|
| NLTK function words only, no stemming | 13/27 | 3/4 | no effect on its own |
| also count identity/now words for coverage | 18/27 | 2/4 | an unanswerable question got through |
| 4-character prefix match | 21/27 | 3/4 | reaches the bar, but one of the two gains was a coincidence ("long" matching a fictional company name), so keeping it would be overfitting |
| 5-character prefix match | 19/27 | 3/4 | no gain |
| character trigram similarity, threshold 0.6 | 20/27 | 3/4 | junk pairs (studio/audio, cloud/loud, host/cost) |
| character trigram similarity, threshold 0.5 | 21/27 | 2/4 | breaks silence |

Gate thresholds were not changed. Lowering the coverage threshold to 0.5 would let an unanswerable question through, because it sits at exactly 0.5.

## What was kept

- `mem/stem.py`: Porter (1980) stemmer, stdlib only, applied to both the query and the notes inside `recall.score`. The index format is unchanged. `recall.STEM = False` turns it off.
- The NLTK English stopword list, added to `FUNCTION_WORDS`. It is used only by the coverage gate; relevance scoring still sees every token.
- `mem recall --explain`: shows which stage silenced a query.
- `tests/test_recall_stem.py`: 43 tests.

## Still failing (8 paraphrased questions)

- **Six are true synonym gaps.** The next step is to capture alternative phrasings at consolidation time, off the live path. That needs a change to the extractor contract and a policy decision on the deterministic demo fixture. Measure it on a held-out question set, not these 60.
- **Two are temporal-history questions** ("what was it originally?"). They fail in their lexical phrasing too, because the injected block withholds superseded values. Fixing them needs an injection-policy change that keeps knowledge-update leaks at 0/8.

## Reproduce

```bash
python3 eval/benchmark.py --verbose
MEM_DIR=examples/vault mem recall --explain "<question>"
```

`eval/benchmark_agent.py` was not re-run. Its 2026-07-28 numbers predate stemming.
