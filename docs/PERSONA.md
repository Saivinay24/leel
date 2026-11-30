# The demonstration persona

Everything in `examples/vault/` is fictional. Nadia Fenwick does not exist, and neither do
Tidewright, Longshore Games, Coldwater Interactive, or any person named in the
corpus. The persona exists so the architecture can be evaluated on a realistic
graph instead of a toy one, and so retrieval benchmarks have something with
genuine structure to run against.

## Who she is

**Nadia Fenwick**, 31, freelance game developer in Wellington. Solo on
*Tidewright*, a tide-themed roguelike deckbuilder in Godot 4. Contract work funds
it. Three part-time collaborators, one open-source side tool, one shelved art
project, and five months of runway.

## The graph

| Type | Count | Nodes |
|---|---|---|
| project | 4 | tidewright, harbourlight, pipeworks, kelp-atlas |
| person | 5 | ines-barros, mo-adeyemi, radek-novak, priya-raman, june-okafor |
| concept | 3 | tide-loop, playtest-ladder, slow-build |
| goal | 3 | ship-the-tidewright-demo, go-full-time-indie, runway |
| skill | 3 | godot, rust, procedural-generation |
| organization | 2 | longshore-games, coldwater-interactive |
| session | 15 | 2026-01-15 through 2026-07-23 |
| event | 15 | decisions, milestones, notes |
| inbox | 2 | deliberately left unconsolidated |

39 assertions, all provenanced, zero dangling links: 32 currently true and 7 closed by a supersession.

## The timeline

The corpus is built as a story so that state genuinely changes over time, which
is what makes it useful for testing temporal reasoning.

| Date | Session | What moved |
|---|---|---|
| 2026-01-15 | 3f2a91c4 | Tidewright starts. Tide loop is a three-turn timer. |
| 2026-02-03 | 7d51e0ab | Coldwater contract signed to fund the game. |
| 2026-02-20 | 5c8e77d2 | Kelp Atlas shelved. |
| 2026-04-08 | 9b0d34fe | Demo aimed at the June window. Runway: nine months. |
| 2026-05-02 | a1b2c3d4 | Ines Barros joins on audio. |
| 2026-05-20 | 6e4f8a09 | Pipeworks extracted, internal only. |
| 2026-05-30 | b7c2d5e1 | Playtest ladder formalised. |
| 2026-06-02 | 0d9a6b53 | Longshore Games makes contact. |
| 2026-06-11 | 4a7e2f60 | Pipeworks open-sourced under MIT. |
| 2026-06-18 | 7f0e1d2c | Co-op cut from the demo. |
| 2026-06-25 | 2c6b9d84 | Tide loop redesigned into a player-driven tide track. |
| 2026-07-05 | e3d1c8b7 | Demo slips from June to October. |
| 2026-07-14 | 8a5f3b20 | Harbourlight paused. Runway drops to five months. |
| 2026-07-21 | c9e04d17 | Longshore asks for a build by 15 September. |
| 2026-07-23 | f10b7c65 | Key art commissioned. Full-time-indie goal restated. |

## What the corpus is designed to test

**Supersession.** Four facts change value during the timeline and each leaves a
closed window in History: the demo target (June to October), the runway (nine
months to five), the tide loop definition (timer to track), and the Pipeworks
status (internal to public), plus the Harbourlight status (active to paused).
A system that stores only the latest value cannot answer "when did the demo
slip, and what was the target before".

**Multi-hop retrieval.** "What does the publisher want" requires reaching
longshore-games and then hopping to tidewright for the date. "Why is money
tight" requires connecting harbourlight's pause to the runway goal through an
event neither node names.

**Temporal reasoning.** Several questions have different correct answers
depending on the date they are asked about, which is exactly the shape
LongMemEval's temporal category tests.

**Junk rejection.** Two candidates in the seeder are planted failures: a mundane
one that the REJECT gate drops, and a fabricated publishing deal whose quote does
not appear in the transcript, which the GROUND check discards. Both are reported
on every seed run.

**Entity resolution.** People are referred to by first name, full name, and
lowercase variants across sessions, and all of them must resolve to one node.

## Regenerating

```bash
python3 tools/seed_persona.py --reset
```

The seeder deletes generated content and rebuilds it by running the synthetic
candidates through the real pipeline. `identity.md` and `now.md` are
human-curated and are never touched by it.
