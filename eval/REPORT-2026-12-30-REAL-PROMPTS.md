# Relevant or silent on real prompts: second pass, 2026-12-30

Same private set, labels, split and harness as
[the first report](REPORT-2026-11-30-REAL-PROMPTS.md). The bar in
[`BAR-real-prompts.md`](BAR-real-prompts.md) is unchanged. No new labels were
needed: the change only removes notes from blocks.

## The change

Until now only the best hit had to clear a relevance bar. Every other note in
the top five rode along on recency and salience, even when it shared a single
common word with the message. Now a lesser note must share two of the
message's words (`recall._strong`). The rule is off in vaults under 100 notes.

## Result against the bar: closer, still missed on two of four

Held-out test split, 91 prompts.

| Metric | Before | After | Bar | Met |
|---|---|---|---|---|
| junk-injection rate | 35.2% (32/91) | 29.7% (27/91) | <= 25.2% | no |
| false-speak rate | 29.7% (19/64) | 25.0% (16/64) | <= 24.2% | no, one prompt short |
| useful-injection rate | 51.9% (14/27) | 51.9% (14/27) | not lower than 55.6% baseline | no, unchanged |
| note precision | 15.3% | 19.8% | >= 16.0% | yes |

Dev split, 121 prompts, where the setting was chosen: junk 33.9% to 26.4%,
false-speak 18 to 13 of 78, useful 23 to 21 of 43, precision 18.3% to 21.5%.

## What was tried and dropped

- A floor on each note's relevance as a share of the best hit's. At 0.5 it
  cut useful blocks on dev from 23 to 18 of 43. The relevant note is often
  not the one with the most word overlap.
- Fewer linked neighbours. No expansion at all gave precision 21.0% on dev
  with one useful block lost, and the demo benchmark needs expansion for its
  multi-hop questions.
- Letting a single shared word pass when few notes hold it. It let junk back
  in on both splits.

## Demo benchmark (non-regression): held

Lexical 25/27, paraphrase 19/27, multi-hop 6/6, superseded leaks 0/8, correct
silence 3/4. Applied to the 54-note demo vault, the two-word rule cost three
of those answers and removed no junk, which is why it waits for a vault of 100
notes. The demo benchmark therefore does not exercise it.

## What this says

Word matching alone tops out near one relevant note in five on real prompts.
Even the first-ranked note was relevant 13 times in 47 on dev before this
change. Getting past that needs a signal about meaning, not more rules about
words. For the retrieval stage of LongMemEval see
[the LongMemEval report](REPORT-2026-12-30-LONGMEMEVAL.md).
