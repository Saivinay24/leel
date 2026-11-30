#!/usr/bin/env python3
"""Seed the demonstration vault for the fictional persona Nadia Fenwick.

Everything here is invented. No real person, studio, game, or event appears in
this file.

The corpus is not hand-placed into entity files. It is a set of synthetic session
transcripts plus the candidate facts an extractor would produce from them, and
the seeder runs those candidates through the *real* pipeline: ground check, then
reject gate, then deterministic bi-temporal write. Two consequences worth having:

  * the demo vault is proof the pipeline works, not a mock of its output,
  * facts that arrive later in the timeline supersede earlier ones for free, so
    the vault ships with real history instead of a flat snapshot.

    python3 tools/seed_persona.py           # seed into ./vault
    python3 tools/seed_persona.py --reset   # wipe generated content first

identity.md and now.md are human-curated and are never written here.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leel import core  # noqa: E402
from leel.config import ENTITY_FOLDERS, REPO_ROOT  # noqa: E402
from leel.indexer import write_index  # noqa: E402

# The fixture lives at examples/vault/, not the ambient default vault_path(): a
# fresh clone's default vault is deliberately empty, for a real user's own
# onboarding to write into without colliding with the fictional persona.
EXAMPLE_VAULT = REPO_ROOT / "examples" / "vault"

# --------------------------------------------------------------------------- #
# the synthetic corpus
# --------------------------------------------------------------------------- #

SESSIONS = [
    {
        "id": "3f2a91c4", "date": "2026-01-15", "project": "tidewright",
        "turns": [
            ("user", "okay i'm starting the new thing properly, no more prototypes in a drawer. "
                     "working title Tidewright. it's a roguelike deckbuilder where the board floods "
                     "and recedes every turn, that's the whole hook."),
            ("assistant", "What decides the flooding, the player or the clock?"),
            ("user", "clock for now. every three turns the water comes up a row and drowns whatever "
                     "you left standing there. engine is godot 4, gdscript for gameplay, i'll drop "
                     "to rust only if the sim gets slow."),
            ("assistant", "Understood. Scope for the first milestone?"),
            ("user", "one biome, twelve cards, and a loss state. made coffee first, obviously."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "genre",
             "content": "roguelike deckbuilder built in Godot 4", "salience": 9, "category": "fact",
             "quote": "roguelike deckbuilder where the board floods and recedes every turn"},
            {"kind": "fact", "entity": "Tide Loop", "entity_type": "concept", "key": "definition",
             "content": "the water rises a row every three turns and drowns anything left standing",
             "salience": 8, "category": "fact",
             "quote": "every three turns the water comes up a row and drowns whatever you left standing there"},
            {"kind": "fact", "entity": "Godot", "entity_type": "skill", "key": "usage",
             "content": "primary stack: Godot 4 with GDScript for gameplay", "salience": 8,
             "category": "preference", "quote": "engine is godot 4, gdscript for gameplay"},
            {"kind": "fact", "entity": "Rust", "entity_type": "skill", "key": "usage",
             "content": "held in reserve for the simulation hot path if GDScript gets slow",
             "salience": 5, "category": "preference",
             "quote": "i'll drop to rust only if the sim gets slow"},
            {"kind": "event", "subtype": "milestone", "title": "Started Tidewright",
             "entities": ["Tidewright"], "salience": 8, "category": "milestone",
             "rationale": "First milestone scoped at one biome, twelve cards, and a loss state.",
             "quote": "i'm starting the new thing properly"},
            # junk: the gate must drop this
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "mood",
             "content": "made coffee before starting", "salience": 2, "category": "mundane",
             "quote": "made coffee first, obviously"},
        ],
    },
    {
        "id": "7d51e0ab", "date": "2026-02-03", "project": "harbourlight",
        "turns": [
            ("user", "signed the Coldwater contract today. Harbourlight, their UI systems rewrite, "
                     "three days a week until august. it pays for Tidewright, that's the only reason "
                     "i took it."),
            ("assistant", "Who is your contact there?"),
            ("user", "priya raman is the producer on their side, she's the one i report to. she's "
                     "good, she protects the schedule instead of pushing it."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Harbourlight", "entity_type": "project", "key": "status",
             "content": "active contract, three days a week until August", "salience": 6,
             "category": "state", "quote": "three days a week until august"},
            {"kind": "fact", "entity": "Harbourlight", "entity_type": "project", "key": "purpose",
             "content": "contract work whose only job is funding Tidewright", "salience": 6,
             "category": "fact", "quote": "it pays for Tidewright, that's the only reason i took it"},
            {"kind": "fact", "entity": "Priya Raman", "entity_type": "person", "key": "role",
             "content": "producer at Coldwater Interactive, the contact on Harbourlight",
             "salience": 5, "category": "relationship",
             "quote": "priya raman is the producer on their side, she's the one i report to"},
            {"kind": "fact", "entity": "Coldwater Interactive", "entity_type": "organization",
             "key": "relationship", "content": "contract client for the Harbourlight UI rewrite",
             "salience": 5, "category": "relationship", "quote": "signed the Coldwater contract today"},
            {"kind": "event", "subtype": "decision", "title": "Took the Coldwater contract to fund Tidewright",
             "entities": ["Harbourlight", "Coldwater Interactive", "Tidewright"], "salience": 7,
             "category": "decision",
             "rationale": "Three days a week is the largest slice she can sell without the game stalling.",
             "quote": "it pays for Tidewright, that's the only reason i took it"},
        ],
    },
    {
        "id": "5c8e77d2", "date": "2026-02-20", "project": "kelp-atlas",
        "turns": [
            ("user", "i'm shelving Kelp Atlas. the procedural coral generator was the prettiest thing "
                     "i've ever written and it went nowhere, and i can't run two art projects and a "
                     "contract at the same time."),
            ("assistant", "Shelved or finished?"),
            ("user", "shelved. the noise work is worth keeping, i'll steal it for the tide rendering "
                     "eventually."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Kelp Atlas", "entity_type": "project", "key": "status",
             "content": "dormant, shelved: two art projects and a contract at once was too many", "salience": 3,
             "category": "state", "quote": "i'm shelving Kelp Atlas"},
            {"kind": "fact", "entity": "Procedural Generation", "entity_type": "skill", "key": "usage",
             "content": "noise and coral generation work from Kelp Atlas, to be reused for tide rendering",
             "salience": 6, "category": "fact",
             "quote": "the noise work is worth keeping, i'll steal it for the tide rendering"},
            {"kind": "event", "subtype": "decision", "title": "Shelved Kelp Atlas",
             "entities": ["Kelp Atlas"], "salience": 5, "category": "decision",
             "rationale": "Two art projects plus a contract does not fit in one week.",
             "outcome": "Still dormant as of July.",
             "quote": "i can't run two art projects and a contract at the same time"},
        ],
    },
    {
        "id": "9b0d34fe", "date": "2026-04-08", "project": "tidewright",
        "turns": [
            ("user", "target is a demo build for the june next fest window. that's twelve weeks from "
                     "monday and i want to say it out loud so it's real."),
            ("assistant", "What is in the demo?"),
            ("user", "first biome, twenty cards, co-op if it's cheap. and a runway check while i'm "
                     "being honest: nine months of savings at the current burn."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "target",
             "content": "demo build for the June Next Fest window", "salience": 9, "category": "state",
             "quote": "target is a demo build for the june next fest window"},
            {"kind": "fact", "entity": "Runway", "entity_type": "goal", "key": "state",
             "content": "nine months of savings at the current burn rate", "salience": 8,
             "category": "state", "quote": "nine months of savings at the current burn"},
            {"kind": "fact", "entity": "Ship the Tidewright Demo", "entity_type": "goal", "key": "state",
             "content": "aiming at the June Next Fest window, twelve weeks out", "salience": 9,
             "category": "state", "quote": "that's twelve weeks from monday"},
            {"kind": "event", "subtype": "decision", "title": "Committed to the June demo window",
             "entities": ["Tidewright", "Ship the Tidewright Demo"], "salience": 7, "category": "decision",
             "rationale": "Saying the date out loud is how she makes a deadline real.",
             "quote": "i want to say it out loud so it's real"},
        ],
    },
    {
        "id": "a1b2c3d4", "date": "2026-05-02", "project": "tidewright",
        "turns": [
            ("user", "ines barros is doing audio for tidewright. she did the underwater work on that "
                     "submarine game, which is exactly the texture i want for the tide."),
            ("assistant", "Scope of her involvement?"),
            ("user", "part time, paid per delivery, she owns the whole soundscape. i am not going to "
                     "art direct someone who is better at this than me."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Ines Barros", "entity_type": "person", "key": "role",
             "content": "audio designer on Tidewright, owns the whole soundscape", "salience": 7,
             "category": "relationship", "quote": "ines barros is doing audio for tidewright"},
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "team",
             "content": "Ines Barros on audio, part time and paid per delivery", "salience": 7,
             "category": "fact", "quote": "part time, paid per delivery, she owns the whole soundscape"},
            {"kind": "event", "subtype": "note", "title": "Ines Barros joined Tidewright for audio",
             "entities": ["Ines Barros", "Tidewright"], "salience": 6, "category": "milestone",
             "rationale": "Hired for the underwater texture already proven on another game.",
             "quote": "she did the underwater work on that submarine game"},
        ],
    },
    {
        "id": "6e4f8a09", "date": "2026-05-20", "project": "pipeworks",
        "turns": [
            ("user", "pulled the build scripts out of tidewright into their own repo. calling it "
                     "Pipeworks. godot export automation, changelog generation, nothing clever."),
            ("assistant", "Public?"),
            ("user", "not yet, it's an internal tool. maybe later if it stops embarrassing me."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Pipeworks", "entity_type": "project", "key": "origin",
             "content": "extracted from the Tidewright build scripts", "salience": 5, "category": "fact",
             "quote": "pulled the build scripts out of tidewright into their own repo"},
            {"kind": "fact", "entity": "Pipeworks", "entity_type": "project", "key": "status",
             "content": "internal tool, not public", "salience": 5, "category": "state",
             "quote": "not yet, it's an internal tool"},
            {"kind": "event", "subtype": "milestone", "title": "Extracted Pipeworks from Tidewright",
             "entities": ["Pipeworks", "Tidewright"], "salience": 5, "category": "milestone",
             "rationale": "Godot export automation and changelog generation, reusable across projects.",
             "quote": "godot export automation, changelog generation, nothing clever"},
        ],
    },
    {
        "id": "b7c2d5e1", "date": "2026-05-30", "project": "tidewright",
        "turns": [
            ("user", "the playtest thing is a system now, not a vibe. three rungs: mo's tuesday group "
                     "first, then the discord, then strangers at arcade night. a change has to survive "
                     "all three before it's real."),
            ("assistant", "Why that order?"),
            ("user", "cheapest feedback first. mo's group will tell me it's broken in an hour, the "
                     "strangers tell me whether it's boring, and boring is the expensive problem."),
            ("user", "and it fits how i work generally. slow build, small steps, nothing merged that "
                     "hasn't been in front of a human."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Playtest Ladder", "entity_type": "concept", "key": "definition",
             "content": "three rungs: Mo's Tuesday group, then the Discord, then strangers at arcade night",
             "salience": 7, "category": "fact",
             "quote": "three rungs: mo's tuesday group first, then the discord, then strangers at arcade night"},
            {"kind": "fact", "entity": "Playtest Ladder", "entity_type": "concept", "key": "rule",
             "content": "a change has to survive all three rungs before it counts as real",
             "salience": 7, "category": "preference",
             "quote": "a change has to survive all three before it's real"},
            {"kind": "fact", "entity": "Mo Adeyemi", "entity_type": "person", "key": "role",
             "content": "runs the Tuesday playtest group, the first rung of the playtest ladder",
             "salience": 6, "category": "relationship",
             "quote": "mo's group will tell me it's broken in an hour"},
            {"kind": "fact", "entity": "Slow Build", "entity_type": "concept", "key": "definition",
             "content": "small steps, nothing merged that has not been in front of a human",
             "salience": 6, "category": "preference",
             "quote": "slow build, small steps, nothing merged that hasn't been in front of a human"},
            {"kind": "event", "subtype": "note", "title": "Formalised the playtest ladder",
             "entities": ["Playtest Ladder", "Mo Adeyemi", "Tidewright"], "salience": 6,
             "category": "milestone",
             "rationale": "Cheapest feedback first; boring is the expensive problem to discover late.",
             "quote": "cheapest feedback first"},
        ],
    },
    {
        "id": "0d9a6b53", "date": "2026-06-02", "project": "tidewright",
        "turns": [
            ("user", "radek novak from longshore games emailed. publisher scout. wants to see a build "
                     "when there is one. i'm not signing anything yet, i just want to know what they "
                     "think it's worth."),
            ("assistant", "Do you want a publisher at all?"),
            ("user", "i want the marketing, i don't want the milestone calendar. those usually come "
                     "in the same envelope."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Radek Novak", "entity_type": "person", "key": "role",
             "content": "publisher scout at Longshore Games", "salience": 6, "category": "relationship",
             "quote": "radek novak from longshore games emailed. publisher scout"},
            {"kind": "fact", "entity": "Longshore Games", "entity_type": "organization",
             "key": "relationship", "content": "interested publisher, nothing signed", "salience": 6,
             "category": "state", "quote": "i'm not signing anything yet"},
            {"kind": "fact", "entity": "Longshore Games", "entity_type": "organization", "key": "stance",
             "content": "wanted for marketing reach, not for a milestone calendar", "salience": 6,
             "category": "preference",
             "quote": "i want the marketing, i don't want the milestone calendar"},
            {"kind": "event", "subtype": "note", "title": "Longshore Games made contact",
             "entities": ["Longshore Games", "Radek Novak", "Tidewright"], "salience": 6,
             "category": "milestone", "rationale": "Inbound from a scout, no agreement discussed.",
             "quote": "wants to see a build when there is one"},
            # fabricated: the ground check must discard this, the quote is not in the log
            {"kind": "fact", "entity": "Longshore Games", "entity_type": "organization", "key": "deal",
             "content": "signed a two-game publishing deal", "salience": 9, "category": "decision",
             "quote": "we signed the two game deal with longshore"},
        ],
    },
    {
        "id": "4a7e2f60", "date": "2026-06-11", "project": "pipeworks",
        "turns": [
            ("user", "pipeworks is public now, MIT licence, twenty six stars in a day which is twenty "
                     "six more than i expected."),
            ("assistant", "Are you going to maintain it?"),
            ("user", "it's finished. i'll take bug reports, i'm not taking feature requests. the tool "
                     "does one thing and the one thing works."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Pipeworks", "entity_type": "project", "key": "status",
             "content": "public under the MIT licence", "salience": 5, "category": "state",
             "quote": "pipeworks is public now, MIT licence"},
            {"kind": "fact", "entity": "Pipeworks", "entity_type": "project", "key": "maintenance",
             "content": "finished: bug reports accepted, feature requests declined", "salience": 5,
             "category": "preference", "quote": "i'll take bug reports, i'm not taking feature requests"},
            {"kind": "event", "subtype": "milestone", "title": "Open-sourced Pipeworks under MIT",
             "entities": ["Pipeworks"], "salience": 5, "category": "milestone",
             "rationale": "Open-source the tools, never the game.",
             "quote": "twenty six stars in a day"},
        ],
    },
    {
        "id": "7f0e1d2c", "date": "2026-06-18", "project": "tidewright",
        "turns": [
            ("user", "cutting co-op from the demo. the netcode was eating every hour that should have "
                     "gone into art, and the demo is a solo pitch anyway."),
            ("assistant", "Cut or deferred?"),
            ("user", "deferred, honestly probably cut. i'm not going to pretend it's coming back just "
                     "to feel better about deleting it."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "scope",
             "content": "solo only for the demo, co-op deferred and probably cut", "salience": 8,
             "category": "decision", "quote": "cutting co-op from the demo"},
            {"kind": "event", "subtype": "decision", "title": "Cut co-op from the Tidewright demo",
             "entities": ["Tidewright"], "salience": 8, "category": "decision",
             "rationale": "Netcode was consuming the art budget and the demo is a solo pitch.",
             "outcome": "Scope held through July.",
             "quote": "the netcode was eating every hour that should have gone into art"},
        ],
    },
    {
        "id": "2c6b9d84", "date": "2026-06-25", "project": "tidewright",
        "turns": [
            ("user", "the tide loop is wrong. flooding every three turns is a metronome, players "
                     "stopped reading it after the second round. moving to a tide track that fills "
                     "based on the cards you play."),
            ("assistant", "So the player causes the flood?"),
            ("user", "yes, and that's the entire fix. now the water is a consequence instead of a "
                     "timer, and mo's group got it without me explaining anything."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Tide Loop", "entity_type": "concept", "key": "definition",
             "content": "a tide track that fills based on the cards the player plays, so the flood is "
                        "a consequence rather than a timer",
             "salience": 9, "category": "decision",
             "quote": "moving to a tide track that fills based on the cards you play"},
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "mechanic",
             "content": "flood is player-driven via the tide track", "salience": 8, "category": "fact",
             "quote": "now the water is a consequence instead of a timer"},
            {"kind": "event", "subtype": "decision", "title": "Replaced the flood timer with a tide track",
             "entities": ["Tide Loop", "Tidewright", "Playtest Ladder"], "salience": 9,
             "category": "decision",
             "rationale": "A fixed three-turn timer read as a metronome and players stopped tracking it.",
             "outcome": "Mo's Tuesday group understood it without explanation.",
             "quote": "flooding every three turns is a metronome"},
        ],
    },
    {
        "id": "e3d1c8b7", "date": "2026-07-05", "project": "tidewright",
        "turns": [
            ("user", "demo slips. we're not making the june window, we're aiming at the october next "
                     "fest instead."),
            ("assistant", "What drove it?"),
            ("user", "the tide track rewrite ate three weeks and audio is half done. i'd rather be "
                     "late than ship a tutorial with no sound."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "target",
             "content": "demo build for the October Next Fest window", "salience": 9, "category": "state",
             "quote": "we're aiming at the october next fest instead"},
            {"kind": "fact", "entity": "Ship the Tidewright Demo", "entity_type": "goal", "key": "state",
             "content": "October Next Fest window after the June slip", "salience": 9, "category": "state",
             "quote": "we're not making the june window"},
            {"kind": "event", "subtype": "decision", "title": "Slipped the demo to the October window",
             "entities": ["Tidewright", "Ship the Tidewright Demo", "Ines Barros"], "salience": 8,
             "category": "decision",
             "rationale": "The tide track rewrite cost three weeks and the soundscape is half finished.",
             "quote": "i'd rather be late than ship a tutorial with no sound"},
        ],
    },
    {
        "id": "8a5f3b20", "date": "2026-07-14", "project": "harbourlight",
        "turns": [
            ("user", "coldwater paused harbourlight. their own milestone slipped so my invoice slipped "
                     "with it. priya was straight about it, which does not help the bank."),
            ("assistant", "What does that do to the runway?"),
            ("user", "runway is five months now, not nine. that number is the thing that decides "
                     "everything else this year."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Harbourlight", "entity_type": "project", "key": "status",
             "content": "paused by Coldwater Interactive after their milestone slipped", "salience": 7,
             "category": "state", "quote": "coldwater paused harbourlight"},
            {"kind": "fact", "entity": "Runway", "entity_type": "goal", "key": "state",
             "content": "five months of savings after the Harbourlight invoice stalled", "salience": 9,
             "category": "state", "quote": "runway is five months now, not nine"},
            {"kind": "fact", "entity": "Priya Raman", "entity_type": "person", "key": "conduct",
             "content": "gave straight early warning about the pause", "salience": 5,
             "category": "relationship", "quote": "priya was straight about it"},
            {"kind": "event", "subtype": "note", "title": "Coldwater paused Harbourlight",
             "entities": ["Harbourlight", "Coldwater Interactive", "Priya Raman", "Runway"],
             "salience": 8, "category": "milestone",
             "rationale": "Client milestone slipped, so the invoice slipped with it.",
             "outcome": "Runway fell from nine months to five.",
             "quote": "their own milestone slipped so my invoice slipped with it"},
        ],
    },
    {
        "id": "c9e04d17", "date": "2026-07-21", "project": "tidewright",
        "turns": [
            ("user", "did the longshore call. radek liked the tide track, asked for a playable build "
                     "by september 15. no offer, no numbers, just a date."),
            ("assistant", "Is that date compatible with October?"),
            ("user", "it's six weeks early, which is exactly the milestone calendar problem i said i "
                     "didn't want. i haven't agreed to it."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "Radek Novak", "entity_type": "person", "key": "ask",
             "content": "wants a playable build by 15 September", "salience": 7, "category": "state",
             "quote": "asked for a playable build by september 15"},
            {"kind": "fact", "entity": "Longshore Games", "entity_type": "organization",
             "key": "relationship", "content": "asked for a September build; no offer and no numbers yet",
             "salience": 7, "category": "state", "quote": "no offer, no numbers, just a date"},
            {"kind": "event", "subtype": "milestone", "title": "Pitched Tidewright to Longshore Games",
             "entities": ["Longshore Games", "Radek Novak", "Tidewright", "Tide Loop"], "salience": 8,
             "category": "milestone",
             "rationale": "Radek responded to the tide track specifically.",
             "outcome": "A 15 September build request, unagreed, six weeks ahead of the October plan.",
             "quote": "radek liked the tide track"},
        ],
    },
    {
        "id": "f10b7c65", "date": "2026-07-23", "project": "tidewright",
        "turns": [
            ("user", "june okafor is doing the key art. one illustration, capsule and steam page, "
                     "that's the whole brief."),
            ("assistant", "Anything else moving?"),
            ("user", "the plan underneath all of this hasn't changed: drop contract work entirely by "
                     "mid 2027 and live off the game. everything i decide this year is either "
                     "protecting that or spending it."),
        ],
        "candidates": [
            {"kind": "fact", "entity": "June Okafor", "entity_type": "person", "key": "role",
             "content": "illustrator producing the Tidewright key art, capsule and Steam page",
             "salience": 5, "category": "relationship", "quote": "june okafor is doing the key art"},
            {"kind": "fact", "entity": "Go Full-Time Indie", "entity_type": "goal", "key": "state",
             "content": "drop contract work entirely by mid 2027 and live off the game", "salience": 9,
             "category": "fact", "quote": "drop contract work entirely by mid 2027 and live off the game"},
            {"kind": "fact", "entity": "Tidewright", "entity_type": "project", "key": "art",
             "content": "key art commissioned from June Okafor", "salience": 6, "category": "fact",
             "quote": "one illustration, capsule and steam page"},
            {"kind": "event", "subtype": "note", "title": "Commissioned key art from June Okafor",
             "entities": ["June Okafor", "Tidewright"], "salience": 5, "category": "milestone",
             "rationale": "Single illustration brief covering capsule and store page.",
             "quote": "that's the whole brief"},
        ],
    },
]

# Raw captures deliberately left unconsolidated, so a fresh clone has something
# for `python3 -m leel consolidate` to actually do.
INBOX = [
    ("2026-07-24", "arcade night went badly. the tide track reads fine but the card costs are "
                   "unreadable at a distance and two people quit at the tutorial. fix is probably "
                   "typography, not design, which is the good kind of problem."),
    ("2026-07-25", "thinking about taking a small contract to buy two months of runway. it would "
                   "cost about three weeks of demo time. no decision yet, writing it down so i "
                   "stop turning it over at 2am."),
]

# Per-entity metadata the pipeline cannot infer: real creation dates, curated
# salience, aliases, project status.
META = {
    "projects/tidewright.md": {"created": "2026-01-15", "salience": 9, "status": "active",
                               "aliases": ["Tidewright", "the game"]},
    "projects/harbourlight.md": {"created": "2026-02-03", "salience": 6, "status": "paused",
                                 "aliases": ["Harbourlight", "the Coldwater contract"]},
    "projects/pipeworks.md": {"created": "2026-05-20", "salience": 5, "status": "shipped",
                              "aliases": ["Pipeworks"]},
    "projects/kelp-atlas.md": {"created": "2025-09-04", "salience": 3, "status": "dormant",
                               "aliases": ["Kelp Atlas"]},
    "people/ines-barros.md": {"created": "2026-05-02", "salience": 7, "aliases": ["Ines", "Ines Barros"]},
    "people/mo-adeyemi.md": {"created": "2026-05-30", "salience": 6, "aliases": ["Mo", "Mo Adeyemi"]},
    "people/radek-novak.md": {"created": "2026-06-02", "salience": 6, "aliases": ["Radek", "Radek Novak"]},
    "people/priya-raman.md": {"created": "2026-02-03", "salience": 5, "aliases": ["Priya", "Priya Raman"]},
    "people/june-okafor.md": {"created": "2026-07-23", "salience": 5, "aliases": ["June", "June Okafor"]},
    "concepts/tide-loop.md": {"created": "2026-01-15", "salience": 9, "aliases": ["Tide Loop", "tide track"]},
    "concepts/playtest-ladder.md": {"created": "2026-05-30", "salience": 7, "aliases": ["Playtest Ladder"]},
    "concepts/slow-build.md": {"created": "2026-05-30", "salience": 6, "aliases": ["Slow Build"]},
    "goals/ship-the-tidewright-demo.md": {"created": "2026-04-08", "salience": 9,
                                          "aliases": ["Ship the Tidewright Demo", "the demo"]},
    "goals/go-full-time-indie.md": {"created": "2026-07-23", "salience": 9,
                                    "aliases": ["Go Full-Time Indie"]},
    "goals/runway.md": {"created": "2026-04-08", "salience": 9, "aliases": ["Runway", "savings"]},
    "skills/godot.md": {"created": "2026-01-15", "salience": 8, "aliases": ["Godot", "GDScript"]},
    "skills/rust.md": {"created": "2026-01-15", "salience": 5, "aliases": ["Rust"]},
    "skills/procedural-generation.md": {"created": "2025-09-04", "salience": 6,
                                        "aliases": ["Procedural Generation", "procgen"]},
    "organizations/longshore-games.md": {"created": "2026-06-02", "salience": 7,
                                         "aliases": ["Longshore Games", "Longshore"]},
    "organizations/coldwater-interactive.md": {"created": "2026-02-03", "salience": 5,
                                               "aliases": ["Coldwater Interactive", "Coldwater"]},
}

GENERATED = ENTITY_FOLDERS + ["episodic", "proposals", "archive"]


# --------------------------------------------------------------------------- #

def session_body(session: dict) -> str:
    return "".join(f"\n### {role}\n\n{text}\n" for role, text in session["turns"])


def write_session(vault: Path, session: dict) -> Path:
    path = vault / "episodic" / "sessions" / f"{session['date']}-{session['id']}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    frontmatter = [
        "---", "type: session", f"date: {session['date']}", f"session_id: {session['id']}",
        "source: synthetic (tools/seed_persona.py)", f"project: {session['project']}",
        f"turns: {len(session['turns'])}", "consolidated: true", "---", "",
    ]
    path.write_text("\n".join(frontmatter) + session_body(session), encoding="utf-8")
    return path


def apply_meta(vault: Path) -> None:
    for rel, meta in META.items():
        path = vault / rel
        if not path.exists():
            print(f"  ! META references a note that was never created: {rel}")
            continue
        frontmatter, body = core.read_note(path)
        frontmatter.update(meta)
        # `updated` is what recency scoring reads, so anchor it to the newest fact
        # rather than to whenever the seeder happened to run.
        newest = ""
        for line in core.section(body, "## Current facts")[0]:
            import re
            match = re.search(r"valid_from: ([\d-]+)", line)
            if match and match.group(1) > newest:
                newest = match.group(1)
        frontmatter["updated"] = newest or meta["created"]
        # keep frontmatter key order stable and readable
        ordered = {k: frontmatter[k] for k in
                   ["id", "type", "aliases", "status", "salience", "created", "updated"]
                   if k in frontmatter}
        ordered.update({k: v for k, v in frontmatter.items() if k not in ordered})
        core.write_note(path, ordered, body)


def reset(vault: Path) -> None:
    for folder in GENERATED:
        shutil.rmtree(vault / folder, ignore_errors=True)
    for name in ("index.json", "access.jsonl"):
        (vault / name).unlink(missing_ok=True)


def seed(vault: Path) -> dict:
    vault.mkdir(parents=True, exist_ok=True)
    totals = {"sessions": 0, "events": 0, "facts": 0, "rejected": 0, "ungrounded": 0}

    for session in SESSIONS:
        write_session(vault, session)
        totals["sessions"] += 1
        body = session_body(session)

        candidates = []
        for candidate in session["candidates"]:
            candidate = dict(candidate)
            candidate.setdefault("kind", "fact")
            candidate["provenance"] = f"{session['date']}-{session['id']}"
            candidate.setdefault("valid_from", session["date"])
            if candidate["kind"] == "event":
                candidate.setdefault("date", session["date"])
            candidates.append(candidate)

        grounded, dropped = core.ground_check(candidates, body)
        for item in dropped:
            print(f"  UNGROUNDED ({item['_reason']}): "
                  f"{str(item.get('content') or item.get('title'))[:64]!r}")
        totals["ungrounded"] += len(dropped)

        report = core.apply_candidates(vault, grounded)
        for item in report["rejected"]:
            print(f"  REJECT {item['content']!r}: {item['reason']}")
        totals["rejected"] += len(report["rejected"])
        totals["facts"] += sum(1 for line in report["log"] if line.startswith("fact"))
        totals["events"] += sum(1 for line in report["log"] if line.startswith("event"))

    for date, text in INBOX:
        path = vault / "episodic" / "inbox" / f"{date}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\ntype: session\ndate: {date}\nsource: synthetic (tools/seed_persona.py)\n"
            f"consolidated: false\n---\n\n## capture {date}\n\n{text}\n", encoding="utf-8")

    apply_meta(vault)
    return totals


def main() -> int:
    parser = argparse.ArgumentParser(description="seed the fictional demonstration vault")
    parser.add_argument("--reset", action="store_true", help="delete generated content first")
    parser.add_argument("--vault", default=str(EXAMPLE_VAULT), help="defaults to examples/vault/")
    args = parser.parse_args()

    vault = Path(args.vault).expanduser().resolve()
    if not (vault / "identity.md").exists():
        print(f"! {vault}/identity.md is missing. It is human-curated and never generated.",
              file=sys.stderr)
        return 1
    if args.reset:
        reset(vault)

    print(f"seeding {vault}\n")
    totals = seed(vault)
    index = write_index(vault)

    print(f"\nsessions {totals['sessions']}, events {totals['events']}, facts {totals['facts']}")
    print(f"rejected by the gate {totals['rejected']}, discarded as ungrounded {totals['ungrounded']}")
    counts = index["counts"]
    print(f"index: {counts['nodes']} nodes, {counts['edges']} edges, "
          f"{counts['dangling_edges']} dangling")
    for ntype, n in counts["by_type"].items():
        print(f"  {ntype:<14} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
