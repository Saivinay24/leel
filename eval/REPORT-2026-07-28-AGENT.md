# Agent-in-the-loop benchmark, 2026-07-28

Phase 3 sub-phase B. `eval/benchmark.py` measures `context_block()` alone: whether
the required evidence substring lands in the literal string an agent would receive.
`PHASE3_PROMPT.md` proposed an architecture correction to the deferred fix on that
report (embeddings behind `score()`): don't build embeddings, because nothing uses
retrieval in isolation. `recall.context_block()` runs inside a live coding-agent
session, and a language model reads what it returns before answering. The
hypothesis was that the 44.5-point paraphrase gap measured in isolation would
mostly close once a real model sat downstream of the block, bridging paraphrase the
lexical scorer under-ranks.

`eval/benchmark_agent.py` tests that hypothesis directly: same 60 questions, same
vault, but the block is injected through `hooks.prompt_submit` (the exact function
wired into `UserPromptSubmit`) and a real model (`claude -p`, via
`MEM_AGENT_CMD`, the same subprocess pattern as the extractor) answers using
only that block. The model's free-text answer is scored for the same required
substrings, plus an abstention check (does the answer decline, not just come up
empty).

**The hypothesis is not confirmed. Reporting the honest result as instructed,
without tuning the prompt or the grader to move the number.**

| | retrieval alone (2026-07-26) | agent-in-the-loop (2026-07-28) |
|---|---|---|
| strict pass, all 60 | 70.0% | 63.3% |
| strict pass, answerable | 69.6% | 60.7% |
| evidence recall, micro | 71.2% | 63.6% |
| lexical phrasing | 92.6% | 85.2% |
| paraphrase phrasing | 48.1% | 37.0% |
| correct abstention | 75.0% (3/4) | 100% (4/4) |
| stale values leaked | 0 of 8 | 0 of 8 |

The paraphrase number went down, not up. Two different failure modes explain why,
and they point at different parts of the system.

## 1. Retrieval floor dominates, and it isn't the agent's problem to fix

Of the 27 paraphrase-phrased answerable questions, 13 got an **empty block**:
the coverage gate in `recall.py` never surfaced any evidence at all. An agent
reading nothing cannot bridge anything; this is the same 44.5-point gap
`eval/REPORT-2026-07-26.md` already measured and already attributed to the lexical
scorer, restated here from the agent's side. The architecture correction in
`PHASE3_PROMPT.md` was right that an agent can bridge a paraphrase once it *sees*
the evidence. It was wrong to expect that to move the topline number, because for
roughly half of the paraphrased questions the evidence never reaches the agent in
the first place. That is a retrieval-floor problem, unchanged by anything
downstream of `context_block()`.

## 2. Where the block did carry evidence, strict-substring grading understates the agent

Restricting to the 14 paraphrase questions where the block was non-empty: agent
strict pass was 71.4%, against 92.9% for retrieval-alone substring match on the
identical subset. Reading the individual failures (`eval/RESULTS-AGENT-2026-07-28.json`)
shows two different things bundled under one number:

- **Real answers, wrong grade.** q19-par asked for the "slow build rule about
  landing work"; the required substring was `"nothing merged"`. The agent's answer
  was *"nothing gets merged... until it's been in front of a human first"*:
  correct, just not a literal substring match because the model didn't quote the
  note verbatim. This is the honest cost of scoring free text by fixed strings
  rather than a judge; the retrieval-alone benchmark never had this problem because
  it scores the raw block, not a paraphrase of a paraphrase.
- **A genuine caution, scored as a miss.** q12-par asked what Coldwater Interactive
  "actually pays her to do"; the note in evidence names Priya Raman as the
  Coldwater contact but doesn't state a job description. The agent answered *"the
  notes don't say... I don't know."* That is the system working as designed
  (`abstention_correct` in the summary rewards exactly this behaviour for the
  dedicated abstention questions), but this particular question wasn't tagged
  `expect: abstain`, so honest caution scored as a failure under strict grading.
- **One real reasoning miss.** q26-par asked how much runway was left; the note
  set contains both a superseded value (five months) and the current one (nine
  months, per the recorded supersession). The agent answered "five months"; it
  picked the stale figure out of the block. `context_block()` only emits currently
  true facts by design (`docs/SCHEMA.md`), so if this note's history section was
  in the injected text, this is a case where showing temporal history helped the
  agent overwrite a correct present-tense answer with a superseded one. Worth
  watching if temporal-history injection is ever turned on by default; not
  reproduced widely enough here (n=1) to change a design decision on.

## What this does and does not settle

- **Confirmed:** no stale value was presented as current in any of the 8
  knowledge-update questions, matching the retrieval-alone result. Correct
  abstention improved (100% vs 75%): the model declines more reliably than a
  block-emptiness check does.
- **Not confirmed:** the paraphrase gap does not close by adding an agent on top
  of the existing lexical scorer. The dominant cause is upstream of the agent
  (retrieval never surfacing evidence), not downstream (the agent failing to
  reason over what it got).
- **The real fix, if the paraphrase gap is worth closing, is still retrieval-side.**
  `PHASE3_PROMPT.md`'s instinct that embeddings are the wrong first move stands for
  a different reason than originally argued: an agent in the loop does help with
  the subset of paraphrases that reach it (a handful of cases above show real
  bridging), but it cannot compensate for a scorer that never retrieves the note
  at all. The honest options, neither attempted this run: loosen the coverage gate
  (traded for confident noise, the thing Phase 2B explicitly declined to do), or
  improve recall on the retrieval side. Both are deferred, as before.

## Cost and reproduction

60 model calls, `claude -p` as the agent, ~1 call per question, no retries. Not
part of `mem verify` or any default path; opt-in only.

```bash
python3 eval/benchmark_agent.py --report --verbose
```

Raw per-question output: `eval/RESULTS-AGENT-2026-07-28.json`.
