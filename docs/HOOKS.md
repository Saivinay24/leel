# Wiring Leel into an agent harness

## The one command

```bash
python3 -m leel init-hooks            # wires the project you are standing in
```

That merges three hooks into `.claude/settings.json` and you are done. From then
on, in that project:

| Event | What happens | Cost |
|---|---|---|
| `SessionStart` | `identity.md` + `now.md` + any pending proposals are printed into the agent's context | one file read |
| `UserPromptSubmit` | your message is scored against the vault; a capped, relevance-gated block is injected, or nothing is | lexical, no model |
| `Stop` | the transcript is written to `episodic/sessions/`, unconsolidated | one file write |

`SessionStart` has one more job: it is the scheduler. See
[The background pass](#the-background-pass) below.

All three are the same entry point, `python3 -m leel hook`, dispatching on
`hook_event_name` from the JSON on stdin. The consolidation pass (below) turns
those captured sessions into graph facts later, off the live path.

It merges rather than clobbers: existing permissions and existing hooks are left
alone, re-running replaces Leel's own entries instead of stacking a second
copy, and the previous file is backed up next to itself first. Check 33 pins all
of that. `--dry-run` prints the command and changes nothing.

```bash
python3 -m leel init-hooks ~/code/my-app --vault ~/memory   # any project, any vault
```

The vault and the library are passed as `LEEL_DIR` and `PYTHONPATH` inside
the hook command, expressed relative to `$CLAUDE_PROJECT_DIR` whenever they live
inside the project, so the settings file survives being moved to another machine.

**Installs from before the rename to Leel.** Hooks written as
`MEM_DIR=... python3 -m mem hook` keep working: the `mem` package is a thin
alias for `leel`, every `MEM_*` variable is read when its `LEEL_*` name is not
set, and every model call Leel makes sets both `LEEL_SKIP_HOOKS=1` and
`MEM_SKIP_HOOKS=1`. Re-running `init-hooks` recognises the old command and
replaces it in place instead of adding a second set.

### Or as a Claude Code plugin

`/plugin marketplace add Saivinay24/leel` then `/plugin install leel@leel` gives
every project the same three hooks, the MCP server and five slash commands
(`/leel:status`, `/leel:remember`, `/leel:why`, `/leel:off`, `/leel:on`, from
`commands/*.md`, each a one-line `run.py cli <leel subcommand>`), with no pip
install and no per-project settings. The plugin's `plugin/hooks.json` runs
`python3 "${CLAUDE_PLUGIN_ROOT}/plugin/run.py" hook`, which puts the plugin root
first on `sys.path` and calls the same `leel.hooks.main` as above, through
`leel/plugin.py`. Two differences from `init-hooks`: the vault is resolved as
`LEEL_DIR`, then the saved `leel vault` choice, then `~/.leel/vault` (never the
plugin's own folder, which Claude Code replaces on update), and any failure on
the hook path exits 0 with nothing printed. Use one mechanism per project, not
both, or every event fires twice.

### Why the retrieval stays lexical

The measured score of `context_block()` by itself is 92.6% on questions phrased
in the vault's vocabulary and 70.4% on the same questions paraphrased (48.1%
before stem matching, `eval/RESULTS-2026-11-30.json`). That is an
honest number and it is not the number that matters here, because nothing uses
`context_block()` by itself. Downstream of the block is a language model reading
it. Paraphrase bridging, synonym matching, multi-hop synthesis: that is what the
model in the loop is for, and you are already paying for it. Sub-phase B of
`PROGRESS.md` measures both, side by side, so the difference is a number rather
than an argument.

So Leel's job stays narrow: ground, gate, store, retrieve, inject, fast
enough to sit in a keystroke path. No embedding model, no index to keep warm, no
second thing that can go stale.

### Other harnesses

Codex and most other agent runners have the same three moments under different
names, and the hook contract here is deliberately thin: JSON on stdin with a
`hook_event_name`, text on stdout gets added to context. Anything that can run a
shell command at conversation start, at message submit, and at conversation end
can drive `python3 -m leel hook` with those three event names, or call the
handlers below directly. Only the Claude Code installer ships today.

## Integration points, individually

If you want to wire pieces by hand instead of running `init-hooks`, they are
below, in increasing order of intrusiveness. Capture alone already gives you a
durable memory of every conversation.

## 1. Capture (required)

Run `python3 -m leel capture` when a session ends. It reads JSON on stdin and
accepts, in order of preference:

```jsonc
{"transcript_path": "/path/to/session.jsonl",   // JSONL of {"type","message"} records
 "session_id": "abcd1234",                      // optional, used in the filename
 "cwd": "/path/to/project"}                     // optional, tags the project
```

```jsonc
{"summary": "decided to cut co-op from the demo"}   // fallback, appended to the inbox
```

Plain text on stdin or argv is treated as a summary, so this works too:

```bash
echo "publisher wants a build by 15 September" | python3 -m leel capture
```

The transcript reader expects one JSON object per line with a `type` of `user` or
`assistant` and a `message.content` that is either a string or a list of blocks
with `{"type": "text"}`. Anything else is skipped, including tool calls and tool
results. Malformed lines are skipped rather than fatal: a capture hook that
crashes on one bad line loses the whole session, which is the worst possible
trade.

### Claude Code

`init-hooks` writes this for you. By hand it is a Stop hook in `settings.json`:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "LEEL_DIR=\"$CLAUDE_PROJECT_DIR\"/vault python3 -m leel hook"
          }
        ]
      }
    ]
  }
}
```

### Any other harness

Call the same command from whatever "conversation ended" callback you have, or
pipe the summary in from a shell script. There is no SDK to install and nothing
to import.

## 2. Recall injection (optional)

To give the agent memory at prompt time, call the injection block on each user
message and prepend the result if it is non-empty:

```python
from leel.recall import context_block

block = context_block(query=user_message)
if block:
    prompt = block + "\n\n" + prompt
```

Or from a shell hook:

```bash
python3 -m leel recall "$USER_MESSAGE" --block
```

It prints nothing when nothing clears the relevance bar, which is the intended
behaviour most of the time. Do not lower the bar to make it feel more alive: an
irrelevant memory block misleads the model that reads it.

Recall appends to `vault/access.jsonl`. That log is what the maintenance pass
turns into salience reinforcement, so retrieval quality improves for the notes
you actually use. It is never written mid-conversation beyond this append.

## The background pass

Nobody has to schedule consolidation. On every `SessionStart` the hook asks one
cheap question (count pending captures, read a small status file, check a lock)
and, when a pass is due, starts `leel autopass run` as a fully detached process
and returns:

| | |
|---|---|
| due when | captures are pending, no pass is running, and either the interval has passed since the last pass started (default `2h`) or 10+ captures are pending and the last pass was 15+ minutes ago (not while the extractor is known broken) |
| configure | `leel autopass every 30m` (saved in `~/.leel/settings.json`), `off` to disable, or `LEEL_CONSOLIDATE_EVERY=1h` for one shell; `LEEL_CONSOLIDATE_PENDING` changes the pile-up threshold |
| detached | new session and process group, stdin `/dev/null`, stdout and stderr to `~/.leel/passes/<vault>/pass.log`, so the harness never waits on it and cannot kill it with the hook |
| runs | `consolidate`, then `maintain --apply`, then `index`, in one process, under the vault lock |
| lock | `~/.leel/passes/<vault>/lock`, taken atomically; a lock whose pid is gone (or older than 6h) is stale, removed, and the dead pass is reported |
| never runs | when the memory switch is `off` (`capture-only` still learns), or under `LEEL_SKIP_HOOKS=1`, which every Leel model call sets |
| cost to the hook | measured on this Mac, median of 80 interleaved runs: 22.1ms before, 22.6ms when not due, 25.5ms on the run that spawns (once per interval) |

Every consolidation of a vault takes that same lock and writes the same
`status.json`, whoever started it: the background pass, the window,
`leel consolidate` by hand or from cron. That file is what `leel status`,
`/leel:status`, `leel doctor` and the window's Health panel read, so they cannot
disagree. `LEEL_STATE_DIR` moves `~/.leel` (tests use it).

`leel status` and `leel doctor` flag, each with its fix command: no successful
pass in more than twice the interval while captures are pending (stalled), a
last pass with failed sources (retried automatically), and a broken extractor
(the last pass learned nothing).

### Freshness: what you just said

An explicit remember (MCP `remember`, `/leel:remember`, `leel remember`, a Stop
payload with only a `summary`) appends a `- summary::` entry to today's inbox
file. Until a pass consolidates that file, recall reads those entries straight
from the inbox on every prompt and injects matches in their own section:

```
[PROVISIONAL: said recently and written down, but not yet consolidated, so not
yet checked by the grounding and reject gates. ...]

[provisional] remembered 2026-11-30T22:23:43
- remembered:: the Orrery staging server is named heron-04
```

Provisional items face the same coverage gate as the graph, and either the same
IDF floor or a corpus-size-independent one (two shared content words, one of
them rare), because in a nearly empty vault the IDF floor can never be cleared.
The graph side of the block is scored without them, so a pending remember can
never change which consolidated facts are injected. Session transcripts are
never read this way. When the pass marks the inbox file consolidated, the
provisional copy is gone and the GROUND/REJECT-checked fact, if it survived, is
in the graph. A remember made after that goes to a new file (`<date>-2.md`), and
a source that changed while a pass was reading it is left for the next pass
rather than marked done unseen.

## 3. Your own schedule (optional)

The background pass above covers this for Claude Code. For other harnesses, or
to run it on a fixed timer anyway:

```bash
#!/bin/bash
# leel-sleep.sh
cd /path/to/leel
python3 -m leel consolidate --commit
python3 -m leel maintain --apply
python3 -m leel index
python3 -m leel verify
```

Every two hours is a reasonable default. Run it under `cron`, `launchd`, or a
systemd timer. Two properties make this safe to leave unattended:

- consolidation is idempotent. Sources are marked `consolidated: true` when they
  are processed, and events are write-once, so a re-run over the same inbox
  changes nothing.
- `maintain --apply` will not merge anything on an ambiguous signal. Duplicate
  merging additionally requires `--merge-dupes`, and key collapsing requires
  `--merge-keys`. Left off, the pass reports and changes nothing.

Keep `verify` last. If a scheduled run breaks an invariant you want a non-zero
exit code in the log, not a silently corrupted vault.

## Extractor configuration

`consolidate` shells out to whatever `LEEL_EXTRACTOR_CMD` names, writes the
prompt to its **stdin**, and reads JSON with a `"candidates"` key from its
stdout. The default is `claude -p`, which reads its prompt from stdin when no
prompt argument is given. Anything with that shape works:

```bash
export LEEL_EXTRACTOR_CMD="my-llm-cli --json"
```

The prompt used to be passed as the final command-line argument. That broke
on large sessions: argv is capped by the OS (`ARG_MAX`, about 1MB on macOS,
environment included), so a multi-MB capture failed with
`OSError: [Errno 7] Argument list too long` before the extractor even
started. If your extractor can only take the prompt as an argument, keep the
old behaviour explicitly:

```bash
export LEEL_EXTRACTOR_INPUT=argv   # default: stdin
```

`leel check-extractor` probes through exactly the same path as a real run, so
if it passes, consolidation can reach your extractor.

**Large captures are chunked.** A capture longer than
`LEEL_EXTRACTOR_CHUNK_CHARS` (default 150000 characters, roughly 40k tokens)
is split on line boundaries into ordered pieces, and each piece gets the same
extraction prompt. At most `LEEL_EXTRACTOR_MAX_CHUNKS` (default 12) calls are
spent on one source; past that, pieces are picked evenly from first to last
and a `note:` line in the log says how many characters were not sent. The
GROUND check always verifies each quote against the full original capture,
not the piece it came from. A source is all or nothing: if any piece fails,
none of its candidates are written and it is retried next pass.

**One bad source never stops the run.** If the command is missing, times
out, returns no JSON, or anything else goes wrong on a source, consolidation
prints a warning for that source, leaves it unconsolidated for the next run,
lists it under `failed N (left unconsolidated, retried next pass)` in the
summary, and carries on with the rest. The exit code is non-zero only when
sources failed and nothing at all was extracted from the pass; a partial
failure exits 0 with the failed sources listed. You can also
skip the model entirely and feed candidates from a JSON file, which is how the
test suite drives the pipeline:

```bash
python3 -m leel consolidate --fixture candidates.json
```

The fixture format is `{"source": "<raw text>", "candidates": [...]}`. When
`source` is present the ground check runs against it, exactly as it would on a
real transcript, including the support half (the quote must back the claim's
dates, numbers, names and entity; see docs/SCHEMA.md, "The GROUND check").
