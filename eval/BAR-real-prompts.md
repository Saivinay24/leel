# Pre-registered bar: relevant or silent on real prompts (Phase CC, track CC2)

Written 2026-11-30, BEFORE any change to retrieval or to the hook. Committed first,
together with the harness. This file is never edited after that commit. If a number
below is missed, the honest number goes in the report and in the launch HONEST_LOG,
and the bar stays where it is.

## Why this set exists

The demo benchmark (`eval/benchmark.py`) asks 60 clean questions. Real prompts to a
coding agent are mostly instructions, corrections, acknowledgements, pasted logs and
harness notifications. On the author's daily vault, the predecessor of this code was
seen injecting unrelated notes against exactly those prompts. The demo set never sees
them, so it could not catch it.

## The set (private, never committed)

- 212 prompts sampled from the author's real Claude Code sessions (user turns of the
  session captures) and the predecessor's recall logs, deduplicated, stratified by a
  structural class used only for sampling: question 45, long instruction 40, short
  instruction 35, pasted text/logs 30, correction 25, scripted/programmatic 15,
  acknowledgement 12, harness notification 10. Text the hook never sees (interrupt
  markers, compaction summaries, skill bodies, image placeholders, slash commands)
  was excluded before sampling.
- Run against a COPY of the author's real vault (541 notes), indexed with Mem's own
  indexer. The original vault is never written.
- Split by a stable hash of the prompt id into dev (121) and test (91). Diagnosis
  looks at dev only. **The bar is judged on test.** Dev and all are reported too.
- Prompts, vault and labels stay outside the repository. Only the harness
  (`eval/real_prompts/harness.py`), this bar, and aggregate numbers are committed.

## Labels

A blind judge: one `claude -p` call per batch of five prompts (Opus, no tools, no
session persistence, user-level hooks off so the judge's own sessions are never
captured). It sees the prompt (first 1500 characters) and a shuffled list of candidate
notes, never which system produced them. Candidates are every note any measured run
injected for that prompt, plus what the live path would inject with both silence gates
switched off. Per note: relevant or not. Per prompt: should an ideal memory have
injected anything.

A variant that surfaces a note not yet labelled gets that (prompt, note) pair labelled
by the same protocol. Existing labels are never edited by hand. A relabel may only turn
`should_speak` on (a newly shown relevant note means the vault did have something).

Hand gold subset: 30 prompts, 179 (prompt, note) pairs, labelled by hand without
looking at the judge's labels. Agreement: should-speak 24/30, note labels 170/179,
Cohen's kappa 0.665. Every disagreement is the judge calling a note or a prompt
relevant where the hand label said not (9 note pairs, 6 prompts). The judge is more
lenient than the hand labels, so the junk numbers below are, if anything, understated.

## Metrics (definitions are those of `harness.py score`)

| Metric | Definition |
|---|---|
| junk-injection rate | prompts whose injected block has fewer than half of its notes relevant, over all prompts |
| false-speak rate | prompts the judge says should be silent that got any block, over should-silent prompts |
| useful-injection rate | should-speak prompts that got a block with at least one relevant note, over should-speak prompts |
| note precision | relevant injected notes over all injected notes |

## Baseline (main at 28ee18a, measured 2026-11-30)

| Metric | test (bar) | dev | all |
|---|---|---|---|
| prompts | 91 | 121 | 212 |
| blocks injected | 47 | 65 | 112 |
| junk-injection rate | 50.5% (46/91) | 51.2% (62/121) | 50.9% (108/212) |
| false-speak rate | 48.5% (32/66) | 49.4% (44/89) | 49.0% (76/155) |
| useful-injection rate | 60.0% (15/25) | 65.6% (21/32) | 63.2% (36/57) |
| note precision | 8.0% | 10.8% | 9.6% |

108 of 112 injected blocks are mostly irrelevant. When a block helps, it is usually one
relevant note among four to eight irrelevant ones.

## Bar (all must hold)

| Metric | Bar (test split) | In whole prompts |
|---|---|---|
| junk-injection rate | at most half of baseline: <= 25.2% | at most 22 of 91 |
| false-speak rate | at most half of baseline: <= 24.2% | at most 16 of 66 should-silent |
| useful-injection rate | not lower than baseline: >= 60.0% | at least 15 of 25 should-speak |
| note precision | at least double baseline: >= 16.0% | n/a |

Demo benchmark non-regression (`python3 eval/benchmark.py` on examples/vault):

| Metric | Bar |
|---|---|
| paraphrase phrasing | >= 70.4% (19/27) |
| lexical phrasing | >= 92.6% (25/27) |
| superseded leaks | 0 of 8 |
| correct silence on unanswerable | >= 3 of 4 |
| live path | ZERO model calls, no new mandatory dependency |

Plus: full test suite green, `python3 verify.py` and `python3 -m mem verify` pass.

## Anti-gaming rules

1. No hand list of the author's words, project names or phrases, and nothing keyed to
   his vault. Any word list must be a published, corpus-independent resource (as the
   NLTK stopword list already is) or the rule must be structural (markup, length,
   shape of the text).
2. The sample, the split, the judge prompt and the metric definitions are frozen by
   this commit. Labels only grow, by the protocol above.
3. Silence is not free: a variant that silences everything meets the junk and
   false-speak bars and fails the useful bar. That is the point of having all three.
4. Every variant tried is measured on the same set and reported, including the
   rejected ones. A variant that wins on dev and loses on test is reported as such.
5. The silence gates are not loosened to buy useful-rate points.

---

Release note, added 2026-12-01 (the bar text above is unchanged): this file was first committed 2026-11-30 22:11 +0530, before the changes it measures. The public repository starts from a single squashed commit, so that ordering is not visible in its history. The full pre-squash history, including this file's original commit, is preserved in the private tag `leel-1` of the development repository. sha256 of everything above this note: `796af6f02640f60338910c815198734d3eebfcc258bb6857bda2e7d4c92cfcf8`.
