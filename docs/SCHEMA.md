# Leel schema

The vault is a typed markdown knowledge graph. One entity, event, or capture per
file: YAML-ish frontmatter, `[[wikilinks]]` for edges, git for versioning. This
document is the contract. Every module in `leel/` and every agent session
that touches the vault obeys it, and `leel/verify.py` enforces the parts that
can be checked mechanically.

Two properties are load-bearing, and everything else follows from them:

1. **Facts are bi-temporal.** A fact is never overwritten. A contradiction closes
   the old fact's validity window and appends a new one.
2. **Every generator gets a checker.** The only component allowed to be a language
   model is the extractor that proposes candidate facts. It cannot write. All
   writes go through deterministic code that re-runs the gate itself.

## Layout

```
vault/
  identity.md            identity-core, always loaded, human-curated, never script-written
  now.md                 identity-core, current state, human-curated
  people/<slug>.md       entity: person
  projects/<slug>.md     entity: project
  concepts/<slug>.md     entity: concept
  skills/<slug>.md       entity: skill
  goals/<slug>.md        entity: goal
  artifacts/<slug>.md    entity: artifact
  organizations/<slug>.md
  procedures/<slug>.md   procedural memory (reusable workflows)
  episodic/inbox/<date>.md         raw capture, consolidated: false
  episodic/sessions/<date>-<id>.md cleaned transcript, written by the capture hook
  episodic/<YYYY>/<date>-<slug>.md immutable events and decisions
  proposals/now-<date>.md          machine-proposed edits to human-curated files
  archive/cold/                    decayed notes (moved, never deleted)
  archive/merged/                  duplicate entities after a merge
  index.json                       DERIVED. Safe to delete and rebuild.
  access.jsonl                     recall access log, consumed by the maintenance pass
```

## Memory types (functional layers)

| Layer | Where | Mutability |
|---|---|---|
| Identity-core | `identity.md`, `now.md` | human only; scripts raise on write |
| Semantic | `## Current facts` in entity files | superseded, never overwritten |
| Episodic | `episodic/` | immutable once written |
| Procedural | `procedures/` | versioned like entities |
| Salience | `salience:` on any node | 1-10, decays with disuse, strengthens with use |

Salience is the affective signal, and it is deliberately not a separate store. A
memory that matters is a memory with a high number on it, and that number moves
over time in both directions.

## Entity node types

`person`, `project`, `concept`, `artifact`, `skill`, `goal`, `organization`,
`procedure`. Events are episodic notes, not entities: an event happened once and
never changes, an entity accumulates facts.

## Bi-temporal rule

Every mutable fact carries `valid_from`, an optional `valid_to` (absent means
still true), and `provenance` (a wikilink to the capture or event that produced
it). When a new fact arrives for a key that already exists on that entity:

1. the old bullet gets `valid_to: <new fact's valid_from>` and a `[superseded]` tag,
2. it moves from `## Current facts` to `## History`,
3. the new bullet becomes the only current value of that key.

Nothing is deleted. "What did I believe in June, and when did that change?" is a
question the vault can answer, which is the whole point of storing time twice.

## Templates

### Entity: person (`people/<slug>.md`)

```markdown
---
id: person-ines-barros
type: person
aliases: [Ines, I. Barros]
salience: 7
created: 2026-05-02
updated: 2026-07-11
---
# Ines Barros

## Current facts
- role:: audio designer on [[tidewright]] (valid_from: 2026-05-02, provenance: [[2026-05-02-a1b2c3d4]])

## History

## Links
- collaborates_with:: [[mo-adeyemi]]
```

### Entity: project (`projects/<slug>.md`)

```markdown
---
id: project-tidewright
type: project
aliases: [Tidewright]
status: active
salience: 9
created: 2026-03-14
updated: 2026-07-20
---
# Tidewright

## Current facts
- target:: demo build ships to Next Fest, October window (valid_from: 2026-07-05, provenance: [[...]])

## History
- target:: demo ships in the June window (valid_to: 2026-07-05, valid_from: 2026-04-01, provenance: [[...]]) [superseded]

## Links
```

### Episodic: event or decision (`episodic/<YYYY>/<date>-<slug>.md`)

```markdown
---
id: 2026-06-18-drop-multiplayer
type: event
subtype: decision
date: 2026-06-18
entities: [[[tidewright]], [[ines-barros]]]
salience: 8
provenance: [[2026-06-18-7f0e1d2c]]
---
# Cut co-op from the Tidewright demo

Rationale: netcode was eating the art budget and the demo is a solo pitch.

Outcome: scope held through July.
```

### Capture (`episodic/inbox/<date>.md` and `episodic/sessions/<date>-<id>.md`)

```markdown
---
type: session
date: 2026-06-18
session_id: 7f0e1d2c
source: /path/to/transcript.jsonl
turns: 12
consolidated: false
---

### user
...
```

Captures are raw. They carry no facts of their own, they are excluded from
relevance scoring (a raw transcript would swamp it), and they exist so that every
derived fact has something real to point at.

## Edge types (typed wikilinks)

`works_on, leads, relates_to, depends_on, decided, supersedes, part_of, values,
dislikes, learned_from, collaborates_with, blocked_by`.

A wikilink target is the **file stem**, never the frontmatter id. Obsidian and
every other markdown graph tool resolves links by filename, so `[[tidewright]]`
is a live link and `[[project-tidewright]]` is a dead one. The maintenance pass
rewrites id-style links to stem-style automatically.

## The REJECT gate

The extractor is a generator, so it gets a checker. A candidate fact is rejected
if any of these hold:

- `salience < 3`
- category in {mundane, trivia, smalltalk, transient, greeting}
- it matches a junk pattern (meals, weather, greetings, "as an AI")
- it has no durable subject: a fact with no entity, an event with no linked entity
- it is empty

The gate runs inside the write path, not just in the prompt. An extractor that
ignores its instructions still cannot write junk. This is the difference between
a memory store that stays useful at 500 notes and one that becomes a landfill.

## The GROUND check

Separate from the gate and stricter. Every candidate must carry `quote`: a
verbatim span copied out of the source capture. Before anything is written, the
quote is normalized and searched for in the source text. If it is not there, the
candidate is discarded.

Then the quote must support the claim (`leel/support.py`, stdlib only, no model).
The claim is a fact's `content` or an event's `title`; an event's `rationale`
and `outcome` are narrative and not checked. Against the quote plus 400
characters of source on each side:

- **value**: every date or month, weekday, number (digits or words, ordinals)
  and capitalized name in the claim must appear there. Values are normalized
  first: "April 2", "2 April", "Apr 2nd" and "2026-04-02" are one date, "ten"
  and "10" are one number. When the quote itself states a date (or a number)
  and so does the claim, at least one must agree, so a false value sitting
  elsewhere in the window still fails. A name is also accepted when it is
  another of a known entity's names ("Coldwater Interactive" for "coldwater")
  or an entity the same extraction names (a fact's subject, an event's linked
  entities). Names only the vault catalog knows get no pass.
- **entity**: if the quote names a different known entity of the same type
  and not the candidate's own, it is about someone else and rejected, unless
  that other entity is plainly the claim's object (the claim mentions it and
  the candidate's entity is named nearby).

A failure is reported, never silently dropped: the candidate lands in the
consolidation report's `ungrounded` list with `_reason` set to
`quote does not support value` or `quote does not support entity` and a
`_detail` naming what was missing. Known entities come from the vault
(`core.known_entities`) plus the batch itself.

Not caught, by design of a lexical check: a false value that also appears in
the quote's own sentence, a negation flip, a wrong ordinary word ("chose"
for "rejected").

The gate blocks junk. The ground check blocks fiction. A confidently wrong
memory carrying a provenance link is worse than no memory at all, because the
provenance makes it look verified.

## Write permissions

| Path | Who writes |
|---|---|
| `identity.md`, `now.md` | human only. `write_note` raises `PermissionError`. |
| entity files | consolidation and maintenance passes |
| `episodic/**` | capture hook (sessions, inbox), consolidation (events) |
| `proposals/**` | maintenance pass, applied by a human |
| `index.json` | indexer only, always regenerable |

Machine-proposed changes to human-curated files land in `proposals/` and stay
there until a human applies them. The system is allowed to notice that `now.md`
is stale. It is not allowed to fix it.

## Ambiguity rule

No destructive operation runs on an ambiguous signal.

Two entity files merge automatically only when they share an identical
name or alias, which is exactly what extractor fragmentation produces. A token
subset is not evidence of sameness: `tidewright` is a strict token subset of
`tidewright-artbook`, and those are two different things. Subset overlaps are
reported for a human and never merged. The same rule governs fact-key drift:
`target` and `launch_target` are probably the same slot, but `education` and
`education_correction` are not, so collapsing keys requires an explicit opt-in
flag.
