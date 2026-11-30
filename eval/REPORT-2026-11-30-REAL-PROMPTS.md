# Relevant or silent on real prompts: report, 2026-11-30

> Commit ids in this file refer to the private pre-release development history, preserved in the tag `leel-1`. The public repository starts from a single squashed commit.

The bar was fixed before any retrieval change, in [`BAR-real-prompts.md`](BAR-real-prompts.md) (commit `7b5aa22`), and was not edited afterwards. The fix is commit `2244b82`. The harness is `eval/real_prompts/harness.py`. The prompts, the vault and the labels are personal and stay outside the repository; every number below is an aggregate.

## Result against the bar: missed

The bar is judged on the held-out test split (91 prompts). All four real-prompt criteria are missed. The demo benchmark did not regress.

| Metric (test split) | Baseline | After | Bar | Met |
|---|---|---|---|---|
| junk-injection rate | 50.5% (46/91) | 35.2% (32/91) | <= 25.2% (22/91) | no |
| false-speak rate | 46.9% (30/64) | 29.7% (19/64) | <= 24.2% | no |
| useful-injection rate | 55.6% (15/27) | 51.9% (14/27) | not lower than baseline | no, one prompt lower |
| note precision | 8.0% | 15.3% | >= 16.0% | no, 0.7 points short |

On the dev split, where the setting was chosen, every number moved the right way: junk 51.2% to 33.9%, false-speak 42.3% to 23.1%, useful 48.8% (21/43) to 53.5% (23/43), precision 10.8% to 18.3%. The test split kept about two thirds of the junk gain and lost one useful prompt. That gap is the honest size of the tuning effect.

Across all 212 prompts: blocks injected 112 to 82, junk blocks 108 to 73, false-speak 63 to 37 of 142 should-silent prompts, useful 36 to 37 of 70 should-speak prompts, precision 9.6% to 17.1%.

Denominators moved after pre-registration. Labels grow by protocol: when a variant surfaced a note the judge had not seen, that pair was labelled, and a relevant new note can turn a prompt's should-speak label on. Test should-speak went from 25 to 27 and should-silent from 66 to 64. The baseline column is re-scored on the final labels, so both columns use the same labels. Against the literal pre-registered counts the result is the same: 32 junk prompts against a bar of 22, 19 false-speak against 16, 14 useful against 15.

Re-scored after merging with the auto-consolidation track (provisional recall path): identical numbers on the test split.

### Demo benchmark (non-regression): held

| Metric | Bar | After |
|---|---|---|
| lexical | >= 92.6% (25/27) | 92.6% (25/27) |
| paraphrase | >= 70.4% (19/27) | 70.4% (19/27) |
| superseded leaks | 0/8 | 0/8 |
| correct silence | >= 3/4 | 3/4 |
| live path | zero model calls, no new dependency | zero model calls, stdlib only |

Multi-hop (not in the bar) stays at 6/6. Live path on the 541-note vault: 5.1 ms per prompt, against 5.0 ms with every new rule switched off.

## How the eval was built

- 212 prompts, sampled from the user turns of 396 real session captures plus two recall logs, deduplicated, stratified by a structural class used only for sampling (question 45, long instruction 40, short instruction 35, paste 30, correction 25, programmatic 15, acknowledgement 12, harness notification 10). Text the hook never receives was excluded first.
- Run through the live path (`hooks.prompt_submit`) against a copy of the real vault, re-indexed by Mem's own indexer on every run. The sampled prompts are held out of the prompt background (each one's terms are subtracted from the per-turn counts), because at prompt time the live prompt is never in the captures yet. Labels are keyed by note path, not stem, because the vault holds the same stem in two folders in four places.
- Blind judge: Opus via `claude -p`, five prompts per call, no tools, no session persistence, user-level hooks off. It sees the prompt and a shuffled list of candidate notes, never the system or variant. 88 judge calls in total.
- Hand gold: 30 prompts, 179 note pairs, labelled without looking at the judge. Agreement: should-speak 24/30, notes 170/179, Cohen's kappa 0.665. All disagreements go the same way: the judge called something relevant that the hand label did not. The judge is lenient, so junk is if anything undercounted.
- Split by a stable hash into dev (121) and test (91). Diagnosis and the choice of setting used dev only.

## Diagnosis (dev split, baseline)

418 notes were injected on dev; 45 were relevant.

| Source of the injected note | Notes | Relevant |
|---|---|---|
| graph expansion (neighbour of a hit) | 140 | 10 (7%) |
| direct hit matched only on function words | 43 | 0 |
| direct hit matched on content words | 235 | 35 (15%) |

1. **Function words scored relevance.** The coverage gate already ignored the stopword list, but relevance did not, and on a 240-note vault "can", "do", "on" carry real IDF. A concept note with "Can't Do" in its title was the most injected note in the set (63 of 212 prompts).
2. **The user's everyday words looked like topics.** "agent", "fix", "commit", "time" are rare among the notes but common in this user's prompts.
3. **Notes were picked for words they never show.** Relevance is scored over body prose, but the block injects only title and live facts.
4. **Expansion pulled in unrelated neighbours.** Work-style notes link densely; 93% of expanded notes were irrelevant.
5. **Harness envelopes were queried.** Every background-task notification got a block, and every one was junk.

The gate thresholds were not changed. On dev, 7 should-speak prompts are silenced by the coverage gate because of typos and conversational words in long instructions. Loosening that gate would add useful blocks, but the bar forbids buying useful points that way.

## What was kept

Each rule has a switch that restores the old behaviour, and a synthetic test in `tests/test_recall_real_prompts.py` that fails with the switch off.

| Rule | Switch |
|---|---|
| Relevance is scored on content terms only. | `recall.RELEVANCE_ON_CONTENT_ONLY` |
| Terms in more than 9% of the user's own past prompts are not evidence of topic. The indexer builds the table from the `### user` turns of the vault's captures (`index.json`, `prompt_background`). Below 200 captured turns there is no table and the rule does nothing. | `recall.COMMON_PROMPT_FRACTION` |
| A note goes in only if its title or live facts contain an evidence term. | `recall.VISIBLE_EVIDENCE` |
| An expanded neighbour is kept only under the same rule, and expansion starts only from injected notes. | `recall.EXPANSION_NEEDS_EVIDENCE` |
| The hook drops harness markup by shape (the whole message is one element, or it opens with a bare tag on its own line), and cuts embedded reminder elements out of real messages. No tag-name list. | `hooks.SKIP_HARNESS_MARKUP` |

`mem recall --explain` now reports evidence words, words set aside as everyday vocabulary, the notes that would be injected, and a new stage, `no-visible-evidence`.

**How 9% was chosen.** The rule was fixed before the sweep: on dev, take the lowest junk rate that does not lower the useful rate. Dev junk and useful (baseline useful 21/43) at each threshold: 5% gave 27 and 17, 6% gave 30 and 19, 7% gave 37 and 19, 8% gave 37 and 20, 9% gave 41 and 23, 10% gave 41 and 22, 12% gave 44 and 21, off gave 49 and 21. The curve is jagged: most of the step from 8% to 9% is one word, "agent" (about 8.4% of this user's prompts). A threshold that sensitive to one word is a weak part of this fix.

## What was tried and rejected

Numbers are junk / false-speak / useful / precision, dev then test.

| Variant | dev | test | Why rejected |
|---|---|---|---|
| baseline | 62 / 33 / 21 / 10.8 | 46 / 30 / 15 / 8.0 | |
| content-only relevance alone | 55 / 28 / 21 / 11.4 | 44 / 28 / 16 / 9.0 | right, but small |
| expansion off | 58 / 32 / 20 / 12.6 | 43 / 30 / 14 / 10.2 | demo lexical 24/27 |
| per-note relevance floor 1.5, expand from strong hits only | 61 / 33 / 19 / 11.4 | 46 / 30 / 13 / 9.0 | no junk gain, demo multi-hop 5/6 |
| title match weighted by fraction of title matched | 43 / 19 / 17 / 11.6 | 33 / 19 / 13 / 9.5 | demo lexical 23/27 |
| background filter also feeding the coverage gate | 13 / 5 / 9 / 20.5 | 10 / 6 / 4 / 9.1 | silences most useful blocks |
| abstract notes need two evidence terms | 29 / 13 / 15 / 19.3 | 20 / 10 / 10 / 18.0 | useful falls by six |
| order by raw relevance, cap 2 or 3 notes | junk 23 to 48, useful 9 to 15 | | raw relevance is a worse ranker |
| title matches exempt from the background filter | 44 / 22 / 20 / 16.7 | 35 / 22 / 14 / 16.0 | single title words are the main junk source |
| final rules, threshold 5% | 27 / 12 / 17 / 22.2 | 21 / 11 / 12 / 20.9 | meets three criteria on test but loses three useful prompts; not chosen by the dev rule |
| final rules, no background | 49 / 24 / 21 / 14.3 | 40 / 25 / 16 / 12.1 | no useful loss, junk falls only 13% |
| kept: final rules, 9% | 41 / 18 / 23 / 18.3 | 32 / 19 / 14 / 15.3 | |

No variant met all four criteria on either split. Lexical evidence cannot tell a note matched through a dictionary word in its title ("manual", "research", "depth", "movie") from one matched through a name: both are single title words that are rare in the vault and rare in the user's prompts.

## Still failing

- Pasted text (30 prompts): 12 junk blocks before and after. Not addressed.
- Scripted prompts (15): 9 junk blocks remain; they look like a person's prompt by shape.
- Single dictionary words in note titles: the largest remaining junk source.
- Coverage-gate misses on long instructions with typos (7 should-speak dev prompts). Fixing them needs a principled change to how the gate counts unknown words, not a looser threshold.
- The 9% threshold should be re-measured on a second person's vault.

## Reproduce

```bash
# DIR holds sample.json, vault/ (a copy), labels.json (private, never committed)
python3 eval/real_prompts/harness.py run   --data DIR --tag final
python3 eval/real_prompts/harness.py judge --data DIR
python3 eval/real_prompts/harness.py score --data DIR --tag final --split test
python3 eval/real_prompts/harness.py gold  --data DIR
python3 eval/benchmark.py
MEM_DIR=/path/to/vault mem recall --explain "<prompt>"
```
