# What this costs you

Every number here was measured against a real vault (380 notes, 643 graph
nodes, 712 links) by running the actual hook code over realistic sessions.
Nothing is estimated except the chars-to-tokens divisor, which is stated where
it is used (3.7 chars/token, calibrated on the shape of the injected block).

Reproduce it yourself:

```bash
python3 -m leel tokens          # measures against your own vault
```

## The short version

**Roughly 2.5 to 4 cents per session on Sonnet, 4 to 6 on Opus.** Most of that
is a fixed floor you pay once per session and would pay for any project-level
`CLAUDE.md`. The memory system's own marginal cost is under two cents.

If you are on a Claude Code subscription rather than API billing, the same
figures are what the meter reads against: not dollars, but the tokens that
consume your 5-hour and weekly limits. A typical working day of 20 sessions
adds around 300k–500k cached-read tokens, which is a small fraction of a weekly
allowance.

## Where the tokens go

Three separate things, with very different profiles.

| | when | size | billed as |
|---|---|---|---|
| `CLAUDE.md` | once per session | 3,181 tokens | cache write, then reads |
| identity + now (SessionStart) | once per session | 1,017 tokens | cache write, then reads |
| recall (UserPromptSubmit) | per message, when relevant | 0–1,600 tokens | cache write, then reads |

**The fixed 4,198 tokens are not really the memory system.** Any project with a
`CLAUDE.md` pays that, and the identity core is what makes the agent behave like
you at all. It is the price of the product working.

**Recall is the part that scales**, and it is the part worth engineering.

## Why per-message recall costs more than it looks

An injected block is not a transient. It is appended to the conversation and it
stays there. A block written on turn 3 is re-read as cached input on turns 4
through 40.

So the honest number is not "how much text was injected" but "how many tokens
were read, counting re-reads":

| session shape | turns | injected | actually read |
|---|---|---|---|
| one project, deep | 8 | 6,617 | 27,355 |
| coding, one repo | 6 | 2,979 | 14,030 |
| mixed subjects | 6 | 5,799 | 21,273 |

The gap is the whole reason the next section exists.

## Deduplication: the one real optimisation

Retrieval is per-message and stateless, so a conversation that stays on one
subject retrieves **the same notes on every single turn**. The model already
read those facts. They are still in the conversation. Sending them again buys
nothing.

`injected.py` records what each session has been told and filters it out of
later blocks. A note with nothing new to say is not sent at all.

Measured on the same three sessions:

| session shape | injected | with dedup | saved |
|---|---|---|---|
| one project, deep | 6,617 | 1,713 | **74%** |
| coding, one repo | 2,979 | 2,140 | 28% |
| mixed subjects | 5,799 | 4,118 | 29% |
| **total** | **15,395** | **7,971** | **48%** |

The deep single-project session (the most common real shape, and the one where
the clone is most useful) saves three quarters of its recall cost. The turn
sequence tells the story:

```
without dedup   1042, 786, 0, 789, 786, 1214, 786, 1214
with dedup      1042,  82, 0,  85,   0,  504,   0,    0
```

Turn one pays. After that you only pay when something genuinely new is
retrieved.

**A fact whose value changed is always re-sent.** The dedup key hashes the
value, not just the note and key name. Suppressing a superseded fact would be
the one failure worse than repetition: the model confidently acting on
something you have since changed.

## Cost per session

At list pricing (cache writes 1.25×, cache reads 0.1× of input):

| session shape | Sonnet 5 | Opus 5 |
|---|---|---|
| one project, deep (8 turns) | $0.025 | $0.042 |
| coding, one repo (6 turns) | $0.027 | $0.045 |
| mixed subjects (6 turns) | $0.037 | $0.061 |

Broken out:

| | Sonnet 5 | Opus 5 |
|---|---|---|
| fixed floor (CLAUDE.md + identity) | $0.016 | $0.026 |
| one recall block, written once, re-read 10× | $0.008 | $0.014 |

## What costs nothing

Worth stating plainly, because these are the parts people assume are expensive:

- **Progress narration**: "reading transcript", "running the tests". Template
  lookups over the typed event stream. No model call, no token, no latency.
- **Speech recognition and synthesis**: whisper and Kokoro run locally.
- **The usage meters**: `/usage` is a slash command. It drives a terminal, not
  the model.
- **Retrieval scoring**: IDF over a local index. No embeddings, no API, no
  service to keep warm.
- **Consolidation**: this one *does* call a model, but off the clock, on your
  schedule, and it is the only place the memory system spends tokens on its own
  behalf. One pass over a day of sessions is comparable to a single medium
  conversation.

## Turning it off

`leel memory off` costs exactly zero: no injection, no capture, no
retrieval. The session behaves as though nothing were installed. Voice,
terminals, and every other feature keep working.

`leel memory capture-only` costs zero on the live path and keeps recording,
so the vault learns while you are not paying to read from it. Useful for the
first week, when there is not yet much worth recalling.

## Making it cheaper

If the numbers above still matter for your workload:

1. **Lower the budget.** `context_block(budget=...)` defaults to 6,000
   characters. Halving it roughly halves recall cost, at some loss of recall
   depth.
2. **Raise the relevance floor.** `MIN_RAW_RELEVANCE` (default 1.5) in
   `recall.py`. Higher means fewer, more certain injections.
3. **Drop graph expansion.** `expand()` pulls one hop of linked neighbours,
   which is what answers multi-hop questions and is also the largest single
   contributor to block size. Remove it and you lose those answers.
4. **Shrink `CLAUDE.md`.** The largest fixed cost, and entirely yours to edit.

The defaults are tuned for a clone that is worth having. Every knob above trades
accuracy for tokens, in that direction.
