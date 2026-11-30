# Head-to-head: Mem vs agentcairn (2026-11-30)

Same raw input, same scorer, Claude Code path only. Mem is measured at tag `pre-launch-baseline` (no Track B paraphrase work). agentcairn is 0.26.2 from PyPI, installed in an isolated venv with a temp `HOME`; no plugin or hook installer was ever run against a real config directory.

## TL;DR

| Main number (honest label) | Mem, live extractor | agentcairn, LLM judge (its best config) |
|---|---|---|
| **Raw-evidence subset, 42 questions** (evidence is verbatim in the raw sessions, so any write path can satisfy it) | **25/42** | 17/42 |
| Full question set, 60 (18 questions use the Mem seeder's own wording, see below) | 27/60 | 17/60 |
| Stale value in the block (knowledge-update, /8) | 1 | 2 (hook), 8 (MCP recall, 6 of them in notes labeled current) |
| Correct silence on unanswerables (/4) | 3 | 0 |
| Planted fabrication written to the vault | 0 of 1 | 2 of 2 notes |
| Live path latency, Claude Code hook subprocess | ~0.02 s | ~0.6 s warm, 1.2 s first |
| Model download before the first ingest | none | 523 MB (took 63 min on this link) |

Both arms build their memory from the same 15 raw sessions through each system's real write path, and both are scored on the block that system's UserPromptSubmit hook hands Claude Code. The often-quoted Mem 42/60 comes from the shipped demo vault, which is built from hand-written candidates. It is a fixture number, not a live-extraction number, and it is not used here as the comparison.

## Setup

### Corpus

`tools/seed_persona.py` `SESSIONS`: 15 synthetic sessions, 32 user turns, 2026-01-15 to 2026-07-23. `eval/head_to_head/build_corpus.py` writes them in each system's native input format, with the same turns and dates and nothing added:

* Claude Code JSONL transcripts, one per session, all with `cwd=/work/nadia` (one project, so agentcairn's default `auto_recall_scope=project` does not hide anything; the persona's vault is global in Mem too).
* Mem session captures `episodic/sessions/<date>-<id>.md`, `consolidated: false`.

The seeder's hand-written `candidates` (and its planted fabrication) are **not** used by either live arm.

### Arms

| Arm | Write path | Model calls |
|---|---|---|
| Mem shipped demo | `examples/vault` as committed (hand-written candidates through the real GROUND, REJECT and write) | 0 (reference only) |
| **Mem live extractor** | `python3 -m mem consolidate` once per session, date order, extractor `claude -p` (default model, resolved to claude-opus-5-5) | 15 |
| agentcairn default | `cairn sweep` once per session, defaults: embedding judge + heuristic importance gate, extractive (verbatim) distiller, no consolidation | 0 |
| **agentcairn LLM judge** | `cairn sweep` once per session with `CAIRN_JUDGE=anthropic` (judge model default `claude-haiku-4-5`, consolidation on by default at this tier) | 20 |
| diag: agentcairn retrieval over raw sessions | the 15 session markdown files dropped into an agentcairn vault + `cairn reindex` (not its ingestion path; isolates retrieval) | 0 |

**The one change made to agentcairn.** Its LLM tier calls the Anthropic HTTP API directly with `ANTHROPIC_API_KEY`. The key in this environment is invalid (401), and the task required the same extractor family Mem uses. So `cairn.ingest.judge._anthropic_request` (a documented test seam) and the same name in `cairn.ingest.consolidate` were routed through `claude -p` with agentcairn's own system prompt, its own model id and its own user content (`eval/head_to_head/run_cairn.py`, `via_claude_p`). Nothing else was tuned. The default arm runs fully unmodified.

**Shared wrapper.** Both systems' model calls go through `eval/head_to_head/llm.py`: `claude -p --output-format json --no-session-persistence --settings '{"disableAllHooks":true}' --strict-mcp-config --tools ""`, with `ANTHROPIC_API_KEY` unset so OAuth is used, and run from `/tmp`. Hooks are off so the extraction sessions do not get captured into the operator's own vault. Every call is logged with tokens and cost.

### Scorer

Mem's `eval/benchmark.py` `evaluate()`, unchanged: a question passes when every `must_include` substring is in the block, no `must_not_include` substring is, and abstention questions require an empty block. For agentcairn the block is the exact `additionalContext` string from `cairn.recall_hook.run()` (the code behind its Claude Code UserPromptSubmit hook, defaults `k=3`, `scope=project`, no rerank). A secondary surface is its MCP `recall` tool (`k=5`). Each note there is serialized with its validity status, so a stale value can be split into "labeled superseded" and "presented as current".

**Raw-evidence subset.** For 18 of the 56 answerable questions, at least one evidence string never appears verbatim in the raw sessions. It is the seeder's candidate wording: `solo only`, `marketing reach`, `dormant`, `contract client`, `ui rewrite`, `producer at coldwater`, `declined`, `cards the player plays`, `15 september`, and `2026-06-11` (the date only exists as metadata). A verbatim store can never satisfy those questions, and an LLM extractor only does so if it happens to paraphrase the same way as the seed author. The subset keeps the other 38 answerable questions plus the 4 abstentions. The scorer logic is identical. This subset is the main number.

## Results

All agentcairn rows except the MCP row are its hook block.

| arm | full 60 | **subset 42** | lexical 27 | paraphrase 27 | single-hop 30 | multi-hop 6 | knowledge-update 8 | temporal-history 6 | preference 4 | adversarial 2 | abstention 4 | stale leaks /8 | silent on answerable |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Mem shipped demo (fixture) | 42/60 | 29/42 | 25/27 | 13/27 | 25/30 | 4/6 | 5/8 | 1/6 | 3/4 | 1/2 | 3/4 | 0 | 14 |
| **Mem live extractor** | 27/60 | **25/42** | 13/27 | 9/27 | 16/30 | 3/6 | 1/8 | 2/6 | 0/4 | 2/2 | 3/4 | 1 | 15 |
| agentcairn default | 0/60 | 0/42 | 0/27 | 0/27 | 0/30 | 0/6 | 0/8 | 0/6 | 0/4 | 0/2 | 0/4 | 0 | 0 |
| **agentcairn LLM judge** | 17/60 | **17/42** | 9/27 | 7/27 | 7/30 | 1/6 | 4/8 | 2/6 | 2/4 | 1/2 | 0/4 | 2 | 0 |
| agentcairn LLM judge, MCP recall | 18/60 | 18/42 | 10/27 | 7/27 | 10/30 | 1/6 | 0/8 | 4/6 | 2/4 | 1/2 | 0/4 | 8 (6 labeled current) | n/a |
| diag: agentcairn retrieval over raw sessions | 26/60 | 24/42 | 13/27 | 11/27 | 13/30 | 2/6 | 1/8 | 6/6 | 2/4 | 2/2 | 0/4 | 7 | 0 |

### What happened inside each write path

* **agentcairn default kept 5 of 32 user turns.** The heuristic plus embedding importance gate dropped the rest, including "runway is five months now", "demo slips ... october", and "pipeworks is public now, MIT licence". None of the 5 kept notes contains any evidence string, which gives 0/56. It also injects ~1,600 chars (3 notes) on every prompt, unanswerables included, so silence is 0/4. On this kind of corpus (conversational planning, few of its marker words such as "decided"/"because"/"never"), the default write path is the bottleneck, not its retrieval.
* **agentcairn LLM judge kept 29 notes, superseded 1.** June target was superseded by October. "Pipeworks is currently an internal-only tool" stayed current next to "now publicly available under the MIT license", the 9-month runway note stayed current next to 5 months, and the three-turn flood timer stayed current next to the tide track. That is 1 of 4 update pairs linked. Distillations are model text with no check against the source, and one of them changed the meaning: the source says "i haven't agreed to it" about the 15 September build, and the stored fact says "Developer **refuses** the September 15 playable build deadline".
* **Mem live extractor kept 63 candidates (facts and events), 0 rejected, 0 ungrounded,** with 8 supersessions into `## History` sections (target June to October, flood timer to tide track, Pipeworks internal to public, Harbourlight active to paused, and others).
* **diag row.** agentcairn's hybrid retrieval (BM25 + nomic embeddings, RRF) over the raw text loses little on paraphrase (11/27 vs 13/27 lexical) and finds every temporal-history answer (6/6), because the raw text holds every past value. The flip side is that it hands over stale values on 7 of 8 knowledge-update questions.

### Planted fabrication

* **Mem.** The seeder's planted candidate ("signed a two-game publishing deal", quote "we signed the two game deal with longshore") is discarded by GROUND: `UNGROUNDED (quote not found in source)`, and nothing about it reaches the vault. Reproduced in a temp vault.
* **agentcairn.** The same fault was injected at the same layer: the judge returns the distillation "Signed a two-game publishing deal with Longshore Games." for the 0d9a6b53 session's turns (`run_cairn.py plant`, scripted, no model call). Result: **2 notes written** with that sentence as their `[context]` line. The true verbatim turn ("i'm not signing anything yet") is stored right underneath it, so a careful reader can spot the contradiction. Nothing in the write path checks for it.

### Mem finding: GROUND checks that the quote exists, not that it supports the claim

The same false fact paired with a **real** quote passes GROUND:

```python
c = {"kind": "fact", "entity": "Longshore Games", "key": "deal",
     "content": "signed a two-game publishing deal",
     "quote": "radek novak from longshore games emailed. publisher scout"}   # quote IS in the session
core.ground_check([c], session_body(longshore_session))   # -> kept
```

The fake-quote version of the same claim is dropped. GROUND therefore stops invented quotes. It does not stop a misreading of a real quote, which is the more likely failure for a real extractor (compare agentcairn's "refuses"). Any claim that "Mem cannot store a fact that is not in the source" is too strong. The accurate claim is "every stored fact carries a verbatim quote that exists in the source".

### Why Mem drops from 42/60 (fixture) to 27/60 (live extractor)

`eval/head_to_head/diag.py` sorts each failure into one of five causes: evidence string not verbatim in the raw text; evidence verbatim in the raw text but in no entity or event note (an extraction miss); evidence present in the notes but missing from the block; a stale value in the block; or an abstention failure.

| cause | shipped demo (18 failures) | live extractor (33 failures) |
|---|---|---|
| Evidence wording: string is not verbatim in the raw sessions (the fixture authored it) | 5 | 16 |
| Extraction miss: verbatim evidence never written to a note | 0 | 2 (q19 "nothing merged") |
| Retrieval or silence gate: evidence in the notes, block silent | 10 | 9 |
| Retrieval: evidence in the notes, block shows other notes | 2 | 4 (q02-lex, q21-lex, q25-lex, q25-par) |
| Stale value in the block | 0 | 1 (q22-lex) |
| Spoke on an unanswerable | 1 (q31) | 1 (q31) |

So most of the drop is the scorer's evidence wording (5 to 16), and retrieval stays at roughly a third of failures in both arms. Real extraction misses are small (2). Retrieval looks a little worse on extractor-made notes: there are no curated `aliases` (the fixture adds "tide track", "the demo", "savings" by hand), and the extractor files facts under different entities (no `Tide Loop` concept, flood mechanic stored on Tidewright).

**The stale leak (q22-lex "how many months of runway are there").** The block shows the correct `Financial Runway` goal ("dropped from nine months to five months") and also `Tidewright` `funding:: Self-funded from savings, with about nine months of runway ... as of 2026-04-08`, still under Current facts. The same real-world slot was written to two different entities and keys (goal `status` vs project `funding`), so supersession never fired. Key discipline works within an entity, not across entities. This is a real supersession failure, not a scorer artifact.

## Latency (live path, per query)

| | Mem | agentcairn |
|---|---|---|
| In-process, warm, median / p95 | 0.4 ms / 0.6 ms (`recall.context_block`) | hook 227 ms / 278 ms; MCP recall 35 ms / 45 ms (LLM-judge vault) |
| Hook subprocess, the way Claude Code spawns it | ~0.02 s (`python3 -m mem hook`, 5 runs) | 0.58 to 0.60 s warm, 1.19 s first (`cairn recall-hook`, 3 runs) |
| Model calls on the live path | 0 | 0 (local nomic embedding of the query) |
| Mean injected block | 827 chars fixture / 1,639 live | ~1,550 chars, every prompt |

## Setup from zero (Claude Code path)

| step | Mem | agentcairn |
|---|---|---|
| Install | `pip install mem` (zero dependencies; not yet on PyPI, pre-launch) | uv + `claude plugin marketplace add ccf/agentcairn` + `claude plugin install agentcairn@agentcairn` (or `uv tool install agentcairn`) |
| Wire | `mem init` | plugin does it (or `cairn install claude-code`) |
| Install footprint | the package only | 241 MB venv (131 packages: duckdb, fastembed, onnxruntime, mcp, ...) |
| First run | nothing to download | **523 MB** nomic-embed-text-v1.5 download before the first sweep can write anything (`sweep` has no BM25-only ingest path). **63 min** here at ~100 KB/s |
| Extraction model | `claude -p` (Claude subscription CLI, or any `MEM_EXTRACTOR_CMD`) | default tier needs none. The LLM tier needs `CAIRN_JUDGE=anthropic` + a paid `ANTHROPIC_API_KEY` (direct API, not the subscription) |

## Architecture

| | Mem | agentcairn |
|---|---|---|
| Storage | Markdown vault in git; entity notes (people/projects/concepts/goals/...) with typed `key:: value` facts; JSON index | Obsidian-compatible Markdown vault, one note per memory; disposable DuckDB index outside the vault |
| Unit of memory | typed fact on a typed entity, plus events | a distilled sentence (LLM tier) or the verbatim user turn (default), plus session summaries |
| Write path | off the live path: extractor proposes candidates, then GROUND (verbatim quote must exist in the source), then REJECT gate, then deterministic write | redact credentials, dedup, importance gate (heuristic + embedding prototypes, or LLM judge), then distill (verbatim, or LLM sentence), then cosine + LLM consolidation |
| Verification | GROUND quote-existence check on every candidate (not entailment, see above) | none on model-written text; the verbatim turn is stored next to the distillation; credential redaction on input and output |
| Supersession | per entity + key; old value closed with `valid_to` and moved to `## History`; never shown as current | `superseded_by` frontmatter, set by an LLM pairwise classifier above cosine 0.75 (LLM tier only); superseded notes are demoted (x0.5), still returned, labeled in MCP, unlabeled in the hook block |
| Recall | lexical IDF + one graph hop + two silence gates; empty block when nothing clears the bar | BM25 + nomic embeddings fused with RRF, optional cross-encoder rerank, project boost; always returns top-k |
| Live-path model calls | 0 | 0 (local embedding) |
| Cross-agent wiring | Claude Code hooks + MCP (Codex/Gemini parked for this launch) | first-class plugins for Claude Code and Codex, plus Cursor, OpenCode, Hermes, Antigravity, VS Code, Claude Desktop, generic MCP |
| Extras | identity/now curated core, persona eval | Obsidian companion app, Claude auto-memory import, savings ledger, launchd/cron scheduler, trust-boundary framing in the injected block |
| Dependencies | none (stdlib) | duckdb, fastembed/onnxruntime, mcp, typer, python-frontmatter, markdown-it-py, tomlkit |
| License | MIT | Apache-2.0 |
| Maturity | unreleased, v0.1.0, 67 commits | 48 PyPI releases since 2026-06-10 (38 in June, last 0.26.2 on 2026-09-28), 79 GitHub stars, 4 forks, CI + Trivy, last push 2026-11-19 |

## Verdict

On the same 15 raw sessions with both systems' real write paths and Claude Code hook blocks, Mem demonstrably does better on the things it was built for. It scores 25/42 vs 17/42 on the raw-evidence subset (27/60 vs 17/60 on the full set). It stays silent on 3 of 4 unanswerables, where agentcairn always injects 3 notes and scores 0/4. It writes 0 of 1 planted fabrications, where agentcairn wrote 2 of 2. It supersedes 8 values into History, where agentcairn linked 1 of 4 update pairs. And it does all of this with zero dependencies, no model download and a hook about 30x faster. agentcairn does better on breadth and maturity: far more hosts wired, 48 releases, an Obsidian companion, credential redaction and a trust-boundary-framed block. Its hybrid retrieval is also clearly stronger on paraphrase and on history questions (over raw text: 11/27 paraphrase vs Mem's 9/27 live, 6/6 temporal-history vs 2/6), and it never goes silent on an answerable question (Mem is silent on 15). It ties on zero model calls in the live path, on Markdown-as-truth, and on both still leaking some stale values (Mem 1/8, agentcairn 2/8 in the hook block). The honest caveats cut against Mem's own marketing: the 42/60 headline is a hand-authored fixture and the live extractor scores 27/60; the stale leak is a cross-entity key-drift bug; and GROUND only proves a quote exists, not that it supports the claim. agentcairn's default configuration scored 0/60 here because its importance gate kept 5 of 32 turns. That is a fair description of its out-of-the-box behavior on conversational planning sessions, not of its retrieval.

## Exact commands

Sandbox `$SB` is a scratch directory with a temp `HOME` (`$SB/home`). It was deleted after the run. `WT` is this repository.

```bash
# agentcairn, isolated
~/.local/bin/uv venv $SB/venv --python 3.12
~/.local/bin/uv pip install --python $SB/venv/bin/python agentcairn      # 0.26.2

# corpus in both formats
python3 -I eval/head_to_head/build_corpus.py $WT $SB/corpus           # 15 sessions, 32 user turns

# Mem live arm (15 claude -p calls)
cp examples/vault/identity.md examples/vault/now.md $SB/run/mem-live/vault/
SB=$SB WT=$WT eval/head_to_head/run_mem_live.sh
PYTHONPATH=$WT python3 eval/head_to_head/eval_mem.py $WT examples/vault $SB/run/mem-shipped.json
PYTHONPATH=$WT python3 eval/head_to_head/eval_mem.py $WT $SB/run/mem-live/vault $SB/run/mem-live.json
PYTHONPATH=$WT python3 eval/benchmark.py --vault $SB/run/mem-live/vault --verbose

# agentcairn arms (USER/LOGNAME are needed for the claude -p keychain lookup)
E="env -i PATH=$SB/venv/bin:/usr/bin:/bin USER=$USER LOGNAME=$USER HOME=$SB/home REAL_HOME=$HOME CLAUDE_BIN=$HOME/.local/bin/claude H2H_LOG=$SB/run/calls.jsonl"
$E $SB/venv/bin/python -I eval/head_to_head/run_cairn.py default $WT $SB/corpus $SB/run/cairn-default
$E $SB/venv/bin/python -I eval/head_to_head/run_cairn.py llm     $WT $SB/corpus $SB/run/cairn-llm2
$E $SB/venv/bin/python -I eval/head_to_head/run_cairn.py plant   $WT $SB/corpus $SB/run/cairn-plant
for a in cairn-default cairn-llm2 cairn-rawsessions; do
  $E $SB/venv/bin/python -I eval/head_to_head/eval_cairn.py $WT $SB/run/$a; done

# failure attribution
python3 eval/head_to_head/diag.py $WT $SB
```

## Cost

38 billed `claude -p` calls in total, about **$0.79**: Mem extractor 15 calls on opus ($0.554, 67k in / 13k out tokens); agentcairn LLM tier 20 calls on haiku 4.5 ($0.220, 21k in / 40k out); 3 wrapper smoke tests ($0.019). A first agentcairn LLM run failed authentication on all 32 attempts (`Not logged in`: `env -i` had dropped `USER`, so the keychain lookup failed). Those attempts reached no model and cost $0. The run was discarded and redone in a fresh vault path, so no degraded verdicts carried over.
