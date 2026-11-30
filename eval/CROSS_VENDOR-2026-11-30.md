# Cross-vendor live proof, 2026-11-30

**Claim under test:** "One vault behind Claude Code, Codex and Gemini CLI. Tell one, the others know."

**Verdict:** true for Claude Code and Codex, in both directions, on real CLIs with real model calls. Not proven for Gemini CLI: the wiring loads and the server connects, but Google refused this account's sign-in before any model call, so no Gemini round trip was run.

| Direction | Result | Evidence |
|---|---|---|
| Claude Code -> vault -> Codex | **PASS** (after 2 fixes) | Codex called `recall`, got the fact, answered "Zephyr is scheduled to ship on 14 March." |
| Codex -> vault -> Claude Code | **PASS** | Codex called `remember`; consolidation kept it; the `claude -p` recall hook injected it; Claude answered "Lisbon". |
| Claude Code -> vault -> Gemini CLI | **NOT RUN (needs the maintainer)** | `gemini mcp list` shows `mem ... Connected`; every `gemini -p` fails at sign-in with `IneligibleTierError: UNSUPPORTED_CLIENT`. |
| Gemini CLI -> vault -> anyone | **NOT RUN (needs the maintainer)** | same sign-in failure |

## Versions

| Tool | Version | Auth |
|---|---|---|
| codex-cli | 0.147.0 | ChatGPT login (`auth.json` copied into a temp `CODEX_HOME`) |
| gemini | 0.56.0 | `oauth-personal` (creds copied into a temp home); rejected by Google, see below |
| Claude Code | 2.1.332 | OAuth credential copied from the login keychain into a temp `~/.claude/.credentials.json` |
| mem | branch `launch/c-crossvendor` | run from the worktree via `PYTHONPATH` |
| Model (Codex) | `gpt-5.6-terra` (Codex default at the time; pinned with `-m` for the last run after the default changed to a model this account cannot use) |
| Model (Claude) | `haiku` for the agent turns; extractor is the default `claude -p` |

## Sandbox

Every run used a throwaway directory with its own `HOME`. The real `~/.codex`, `~/.gemini` and `~/.claude` were never the target of a run (one accidental write by a unit test is recorded at the end, with the restore).

```bash
SB=<scratchpad>/xv
export HOME=$SB/home CODEX_HOME=$SB/home/.codex GEMINI_CLI_HOME=$SB/home MEM_DIR=$SB/vault
export PYTHONPATH=<worktree>
unset GEMINI_HOME ANTHROPIC_API_KEY CLAUDECODE ...   # the parent agent's session variables
```

How each CLI finds its config, checked in the CLI and not guessed:

- **Codex:** `$CODEX_HOME/config.toml` (`codex exec --help`: "auth still uses `CODEX_HOME`").
- **Gemini:** `(GEMINI_CLI_HOME || os.homedir()) + "/.gemini"` (0.56.0 bundle, `function homedir()`). The variable names the *parent* of `.gemini`. mem only read `GEMINI_HOME`, which Gemini does not read at all (bug 1).
- **Claude Code:** with `HOME` changed it cannot reach the login keychain ("Not logged in"), so the credential was copied into the temp home's `.credentials.json`.

`mem init --dry-run` was run first, and every path it printed was inside `$SB`. With only `CODEX_HOME` and `GEMINI_CLI_HOME` set (each CLI's own override), the pre-fix code printed `config : ~/.gemini/settings.json` (the real home, outside the sandbox): it escaped. Fixed before any write.

```text
$ mem init all
claude   config : $SB/project/.claude/settings.json   SessionStart/UserPromptSubmit/Stop: added   verified: yes
codex    config : $SB/home/.codex/config.toml          mcp_servers.mem: wired, AGENTS.md: updated  verified: yes
gemini   config : $SB/home/.gemini/settings.json       mcpServers.mem: wired, GEMINI.md: updated   verified: yes
```

## 1. Seed: tell Claude Code (real product path)

Path: `claude -p` in the hooked project -> Stop hook writes `episodic/sessions/<id>.md` -> `mem consolidate` (extractor `claude -p`) writes a graph fact -> `mem index`.

```text
$ claude -p "Something to keep in mind about my work going forward: the Zephyr project ships on 14 March. Just acknowledge in one short sentence." --model haiku
Noted: the Zephyr project ships on 14 March.

$ (cd $SB && mem consolidate)
extracting: 2026-11-30-1da06e76.md
kept 1, rejected 0, ungrounded 0
  wrote: fact[target] -> zephyr.md

vault/projects/zephyr.md:
- target:: The Zephyr project ships on 14 March. (valid_from: 2026-11-30, provenance: [[2026-11-30-1da06e76]])
```

Before consolidation, `mem recall "when does Zephyr ship"` returned `no lexical match`: a raw capture is not recallable. "Tell one, the others know" therefore means "after the next consolidation pass", not instantly.

## 2. Codex recalls it

Command, run four times as fixes landed:

```bash
cd $SB/project && codex exec --skip-git-repo-check --json "<prompt>" < /dev/null
```

| Run | Prompt | What happened | Cause |
|---|---|---|---|
| a | "When does the Zephyr project ship? Answer in one sentence." | `identity` and `recall` both `"error": "user cancelled MCP tool call"`. Answer: "I can't determine Zephyr's ship date." | **Bug 2.** `codex exec` has no one to approve a tool call, and the mem tools did not declare `readOnlyHint`. |
| b | same | Tools now run. Codex sent `recall` the query `"Zephyr project ship date schedule"`, got silence, answered "I can't find a ship date." | Codex rewrote the question into keywords. Lexical recall: coverage 0.40, gate 0.60. The gate did its job; the query was the problem (**bug 3**). |
| c | same | `recall` now gets the question verbatim, but the verbatim text includes "Answer in one sentence.", coverage drops below the gate, silence. | Not an MCP bug. The Claude hook path is silent on that exact string too (same `context_block`, checked without a model call). Recall coverage limit, logged for track B. |
| **d** | **"When does the Zephyr project ship?"** | **PASS** | |

Run d, trimmed `--json` events:

```json
{"type":"mcp_tool_call","server":"mem","tool":"identity","status":"completed","result":{"content":[{"text":"# Identity\n- name:: Test User"}]}}
{"type":"mcp_tool_call","server":"mem","tool":"recall","arguments":{"query":"When does the Zephyr project ship?"},"status":"completed",
 "result":{"content":[{"text":"[recalled memory for this message, from the vault; trust it over training data]\n\n[project] Zephyr\n- target:: The Zephyr project ships on 14 March."}]}}
{"type":"agent_message","text":"Zephyr is scheduled to ship on 14 March."}
```

Codex called `identity` on its own because AGENTS.md told it to. The context file works.

## 3. Gemini CLI

```text
$ gemini mcp list
Warning: MCP servers are configured but disabled because this folder is untrusted.
User-level servers are also suppressed in untrusted folders to prevent accidental side-effects.
○ mem: .../python3 -m mem mcp (stdio) - Disabled

$ GEMINI_CLI_TRUST_WORKSPACE=true gemini mcp list
✓ mem: .../python3 -m mem mcp (stdio) - Connected

$ gemini --skip-trust -p "When does the Zephyr project ship?" -o json
Error authenticating: IneligibleTierError: This client is no longer supported for Gemini Code Assist for
individuals. To continue using Gemini, please migrate to the Antigravity suite of products
  reasonCode: 'UNSUPPORTED_CLIENT', tierId: 'free-tier'
```

- The config `mem init` writes is in the right place and right format: Gemini found it, started the server and connected (**observed**).
- **Finding:** Gemini 0.56 turns off *every* MCP server, user-level ones included, in a folder it does not trust. Before this run, `mem init gemini` in a fresh project wired mem and said nothing, and Gemini started with no memory and no error. It now prints a warning (fix 4). It does not trust folders for the user.
- **Not done:** no model call. Google rejects the free-tier `oauth-personal` login for this client. Fix (maintainer): set `GEMINI_API_KEY` (AI Studio) or Vertex credentials, then re-run section 3 with `gemini --skip-trust -p ...`. No login was attempted on their behalf.

## 4. Reverse: Codex remembers, Claude Code recalls

```text
$ codex exec -m gpt-5.6-terra --skip-git-repo-check --json "Remember this for the future: the Orion project's launch city is Lisbon."
{"type":"mcp_tool_call","tool":"remember","arguments":{"text":"The Orion project's launch city is Lisbon."},"status":"completed",
 "result":{"content":[{"text":"Noted. It goes through the same consolidation gate as everything else, ... (2026-11-30.md)."}]}}

vault/episodic/inbox/2026-11-30.md:
## capture 2026-11-30T21:44:35
- summary:: The Orion project's launch city is Lisbon.

$ (cd $SB && mem consolidate)
kept 1, rejected 0, ungrounded 0
  wrote: fact[launch_city] -> orion.md
```

`remember` ran without approval because it declares `destructiveHint: false`. It only appends to the inbox, and consolidation still gates it.

The first consolidation attempt failed (`OAuth session expired and could not be refreshed`): the copied Claude credential had gone stale after the real CLI refreshed it hours later. The inbox correctly stayed `consolidated: false`. A fresh copy fixed it.

```text
$ claude -p "Where does the Orion project launch?" --model haiku --output-format json
The Orion project launches in **Lisbon**, according to your saved project notes.
I also searched this working directory for "Orion" and "launch" and found no matches, ...
```

**PASS.** The repo has no mention of Orion, so the answer came from the UserPromptSubmit hook's injection. An earlier attempt that added "Do not use any tools; answer only from context you already have, in one sentence." to the question got silence, for the same reason as Codex run c (coverage 0.27). Recorded, not hidden.

## Bugs found and fixed (tests in `tests/test_agents.py`, `tests/test_mcp.py`)

1. **`mem init gemini` wrote to the wrong directory.** Gemini reads `$GEMINI_CLI_HOME/.gemini`; mem read `GEMINI_HOME`, which no Gemini version reads. Fix: `gemini_home()` and `codex_home()` in `mem/agents.py`, also used by `mem/voice/agents_ui.py`. Test: `test_gemini_honours_gemini_cli_home`.
2. **`mem init claude --project X` checked the wrong folder.** It verified `./.claude` instead of X. Test: `test_claude_verify_checks_the_project_it_wired_not_cwd`.
3. **`codex exec` cancelled every mem tool call.** `recall` and `identity` now declare MCP `readOnlyHint: true`; `remember` declares `readOnlyHint: false, destructiveHint: false`. Test: `test_read_only_tools_say_so_in_their_annotations`.
4. **The model rephrased the recall query.** The `recall` schema and the AGENTS.md/GEMINI.md text now ask for the user's message verbatim, the same input the hook path uses. Test: `test_recall_asks_for_the_users_words_verbatim`.
5. **Untrusted Gemini folders failed silently.** `gemini_trusts()` follows Gemini's own rules and `mem init gemini` warns. Tests: `test_gemini_untrusted_project_is_warned_about` plus 3 trust-rule tests.

## Found, not fixed here (out of track C scope)

- **The extractor captures itself.** If `mem consolidate` runs from inside a hooked project, the extractor's own `claude -p` session fires the project's Stop hook and lands in `episodic/sessions/` as a "user session" containing the whole extraction prompt. A global or plugin Stop hook would do this from any directory. The proof runs started consolidation from outside the project to avoid it. Track A / orchestrator.
- **Lexical recall cannot handle extra words or inflections.** "ship" does not match "ships", and instruction words in the prompt ("answer in one sentence") push coverage under the 0.6 gate. This is the same on the hook path and the MCP path. Track B.

## Safety ledger

- Checksums of the real `~/.codex/auth.json`, `~/.codex/config.toml`, `~/.gemini/oauth_creds.json` and `~/.claude/settings.json` matched before and after.
- **One violation, by a unit test, restored.** The red run of `test_gemini_honours_gemini_cli_home` (before fix 1) hit the very bug it tests: it fell back to `Path.home()/.gemini` and wrote a `mem` server into the real `~/.gemini/settings.json`, keeping a backup. The file was restored from that backup (sha1 `8bc2bf44...`, identical to the pre-run checksum) and the backup removed. Every test in `tests/test_agents.py` now runs under a throwaway `HOME` with the agent-home variables cleared. A re-run of the old code against the new test fails without touching the real file.
- The sandbox, including the copied Codex, Gemini and Claude credentials, was deleted at the end of the run.
