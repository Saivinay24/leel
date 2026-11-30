# It runs itself: sandbox proof, 2026-11-30

Claude Code 2.1.332, plugin installed from a local clone of `launch/cc1-runsitself`
(commits 6f6c997 and 2fbc8f8) into a throwaway `HOME` (`$S/home`). Only the
OAuth credential needed for `claude -p` was copied in; the sandbox was deleted
afterwards. No `mem` command was typed between sessions 1, 2, 4 and 5. Real
model calls: 11 (5 sessions, 6 extractor calls).

```
$S/sb claude plugin marketplace add $S/repo     # ok
$S/sb claude plugin install mem@mem             # ok (scope: user)
# init event: tools mcp__plugin_mem_mem__{identity,recall,remember},
#             slash commands mem:off mem:on mem:remember mem:status mem:why
```

## 1. Session 1 remembers a fact (MCP), session 2 starts a background pass

```
22:21:36 session1: "Please remember this for future sessions, using the mem remember tool:
                    my sister Priya's cat is named Biscuit, a ginger tabby."
  TOOL_USE mcp__plugin_mem_mem__remember {"text": "My sister Priya's cat is named Biscuit, a ginger tabby."}
  inbox/2026-11-30.md: consolidated: false, "- summary:: My sister Priya's cat is named Biscuit, a ginger tabby."

22:22:04 session2 starts. SessionStart hook: exit 0, stdout "" (empty vault core)
  pass.log: [22:22:06] --- consolidate start --- trigger=session-start pid=77971
            extracting: 2026-11-30.md
            extracting: 2026-11-30-31f8aab2.md
            consolidate: kept 4, rejected 0, ungrounded 0, failed sources 0
              wrote: fact[relationship] -> priya.md
              wrote: fact[pet] -> priya.md   (+2 superseding re-extractions from the session capture)
            maintain... index... index.json: 4 nodes, 4 edges, 2 facts
            [22:22:29] --- done ---
  status.json: last.ok true, trigger session-start, last_success 22:22:29
```

The session 2 hook returned while the pass was still running (the pass took 23s,
the whole session 18s). Hook cost measured separately (below).

**Honest negative.** Session 2 asked "What is my sister Priya's cat called?
Answer in one line, say unknown if you do not know." and got no block. `mem why`
(no model call):

```
graph: coverage-gate: too many of its topic words are unknown to the vault
       (coverage 0.333 < 0.6; unknown: answer, call, line, on, sai, unknown)
```

The instruction tail ("answer in one line, say unknown") failed the coverage
gate in a nearly empty vault. That gate is CC2's scope and was not loosened here.
The freshness proof was redone with a plain question (section 2).

## 2. Freshness without any pass: `/mem:remember`, then recall in the next session

```
22:23:34 session3: "/mem:remember the Orrery staging server is named heron-04"
  TOOL_USE Bash: python3 "$S/repo/plugin/run.py" cli remember <<'MEM_REMEMBER_EOF' ... MEM_REMEMBER_EOF
  RESULT  noted in episodic/inbox/2026-11-30-2.md. Recallable now as provisional; ...
  (the day's first inbox file was already consolidated, so the -2.md fix was exercised live)
  status.json: last_spawn unchanged (pass not due: last one started under 2h ago)

22:24:04 session4: "What is the Orrery staging server named?"   (recall/identity MCP tools and Bash disallowed)
  last-prompt.json: decision "retrieval", injected 293 chars, provisional true
  answer: "The Orrery staging server is named **heron-04**, according to a note saved to
           memory on 2026-11-30. That note is marked provisional, so it hasn't been confirmed yet."
  status.json: last_spawn unchanged (no pass ran between sessions 3 and 4)
```

## 3. A due pass, `/mem:status` while it runs, provisional becomes grounded

```
22:24:27 session5 (MEM_CONSOLIDATE_EVERY=1m in its env): "/mem:status"
  running      yes, pid 85464 since 2026-11-30 22:24:27 (0s ago) (session-start)
  pending      4 capture(s) waiting for consolidation, 1 remembered item(s) recallable now as provisional
  last pass    2026-11-30 22:22:29 (1m ago), ok, by session-start: kept 4, ...
  no problems

  pass.log: [22:24:27] --- consolidate start --- trigger=session-start pid=85464
            extracting: 2026-11-30-2.md (+3 session captures)
            consolidate: kept 3, rejected 0, ungrounded 0, failed sources 0
              wrote: fact[staging_server] -> orrery.md
            [22:25:22] --- done ---

mem recall --block "What is the Orrery staging server named?"   (after the pass)
  [recalled memory for this message, from the vault; trust it over training data]
  [project] Orrery
  - staging_server:: The Orrery staging server is named heron-04.
  (no PROVISIONAL section: the inbox file is consolidated: true)
```

## 4. Doctor flags a broken extractor and a stalled loop

```
mem remember "the Orrery demo moves to friday"
SessionStart hook fired with MEM_CONSOLIDATE_EVERY=1m MEM_EXTRACTOR_CMD=false
mem doctor:
  FAIL Extractor     last pass (22:25:32) learned nothing: extractor command 'false' is
                     unavailable (ran but produced no JSON ('no output')).
       -> mem check-extractor   (then: mem autopass run)
two minutes later (2x the 1m interval):
  FAIL Consolidation 2 capture(s) pending and no successful pass in 2m (interval 1m;
                     last success 2026-11-30 22:25:22)
       -> mem autopass run   (runs it now, in the foreground; see .../pass.log)
```

A last pass with failed sources (the third doctor flag) is covered by
`tests/test_autopass.py::test_failed_sources_are_reported_with_the_retry_command`
and `test_doctor_checks_read_the_shared_status`.

## Hook latency

`plugin/run.py hook` with a `SessionStart` payload, a copy of `examples/vault`
plus 8 pending captures, 80 runs per scenario interleaved in random order
against the base commit (28ee18a) and this branch:

| scenario | median | p90 |
|---|---|---|
| base 28ee18a | 22.1ms | 23.7ms |
| this branch, auto pass off | 22.1ms | 24.1ms |
| this branch, not due | 22.6ms | 24.5ms |
| this branch, due, spawns the pass | 25.5ms | 27.6ms |

The spawn run happens once per interval. The first version cost +4ms on every
run (subprocess and hashlib imports on the hook path); both are now imported
only where used.
