# LongMemEval, retrieval stage: 2026-12-30

The first run of Leel's recall on a public benchmark. It covers one stage
only. Read the limits before quoting a number.

## What was run

LongMemEval S, cleaned release (`longmemeval_s_cleaned.json`, 500 questions,
about 50 chat sessions behind each). The 30 abstention questions have nothing
to retrieve and are left out, as in the benchmark's own retrieval scoring,
which leaves 470. Each session became one note, tokenised the way Leel's
indexer does it, and `recall.score` ranked the notes for the question. A
question counts for any@k when at least one evidence session is in the top k,
and for all@k when every evidence session is.

```bash
python3 eval/longmemeval/retrieval.py longmemeval_s_cleaned.json
```

No model is called. The whole run takes about 25 seconds on a laptop.

## Result

Whole sessions as notes, 470 questions.

| Ranking | any@1 | any@5 | any@10 | all@5 | all@10 | Time a question |
|---|---|---|---|---|---|---|
| As the per-message hook ranks (relevance weight 1) | 68.5% | 90.9% | 96.4% | 62.3% | 77.0% | 6.0 ms |
| As the recall tool ranks from today (relevance weight 3) | 79.4% | 96.0% | 98.1% | 79.1% | 87.7% | 6.1 ms |

With only the user's turns in each note, the recall tool's ranking gives
any@5 96.4% and all@5 84.0%.

By question type, recall tool ranking, whole sessions, any@5: knowledge-update
100.0%, temporal-reasoning 96.9%, multi-session 96.7%, single-session-user
96.9%, single-session-assistant 100.0%, single-session-preference 73.3%.
Preference questions are the weak spot: they rarely share words with the
session that answers them.

## What changed because of it

The run showed that recency and salience, weighted the same as the word
match, pushed evidence out of the top five. A question put to memory directly
(the `recall` tool and `leel recall`) now weights the match three times as
much. Weights 2, 3, 4, 6 and 10 were tried: any@5 was 95.7%, 96.0%, 96.4%,
95.7% and 95.3%. Three was chosen because the demo benchmark is unchanged up
to 4 and loses answers at 6.

The per-message hook keeps weight 1. On the private real-prompt set, weight 3
there cut junk further on the held-out half (27 to 23 of 91) but lost useful
blocks on both halves (21 to 18 of 43 on dev, 14 to 13 of 27 on test). A
message to a coding agent is not a question to memory, and for those a recent
note is more often the right one.

## Limits

- **Retrieval only.** LongMemEval's headline number is answer accuracy judged
  by a model. That needs a reader and a judge for 500 questions and was not
  run. A retrieved session is not a correct answer.
- **Not Leel's write path.** Leel normally stores extracted facts, not whole
  sessions. Extraction over 500 histories of 50 sessions each was not run.
  This measures the scorer on raw sessions.
- **The weight was chosen on this same set.** There is no held-out split, so
  the weight-3 row is an optimistic estimate. The weight-1 row was measured
  before any change.
- **No comparison row.** No other system was run here under the same
  conditions, so this report does not say Leel is ahead of or behind anyone.
