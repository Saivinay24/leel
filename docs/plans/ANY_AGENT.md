# Plan: Leel works with any coding agent, free ones included

Decided 2026-12-15. Leel launches open source with this promise:

> The same things the paid assistants do (talk to your coding agent, every
> project and session in one place, your phone) for no extra cost, with the
> agent you already use, including free ones.

Every claim in that sentence has to be true in the shipped code before the
launch video says it. This file is the plan; state lives in the checkboxes.

## Where Claude is hard-wired today

| Piece | Claude-only because |
|---|---|
| Voice assistant | runs as an interactive `claude` session (supervisor.py), replies read from Claude's JSONL (transcript.py) |
| Projects and sessions list | reads `~/.claude/projects` (projects.py) |
| Memory import | parses Claude JSONL only (backfill.py) |
| Memory extraction | `claude -p` (consolidate.py) |
| Terminal | already any of claude / codex / gemini (agents_ui.py) |
| Memory read by agents | already claude / codex / gemini via MCP + rules files (agents.py) |

## The shape of the fix: one adapter per agent

`leel/adapters/<agent>.py`, each answering the same five questions:

1. **is it here**: binary on PATH, version
2. **start / resume** a terminal session: argv
3. **ask headless**: one turn, streaming JSON, mapped to Leel's existing event
   kinds (`user`, `assistant`, `tool`, `turn_end`) so voice_loop.py does not change
4. **list sessions** for a folder: id, title, last active
5. **read a session** for the memory import

Agents in scope for launch: Claude Code, Codex, Gemini CLI, OpenCode (free
models), Cursor CLI. Anything else: a terminal running any command, reading the
memory through `AGENTS.md` and MCP.

## Phases

### Phase 1: adapters + the voice assistant on any agent
- [ ] `leel/adapters/` with the five-question interface; Claude adapter wraps what exists
- [ ] headless brain in voice_loop: when the voice agent is not Claude, each turn is a headless call with the session id carried forward
- [ ] Codex, Gemini, OpenCode, Cursor adapters, each verified against the real CLI's output (no format from docs alone)
- [x] settings: "voice runs on" picker, default = first installed agent
- Done when: on this Mac, hold space and talk works end to end with Claude AND with OpenCode on a free model, recorded in `eval/ANY_AGENT-<date>.md`
- NOT this phase: phone, video, memory import changes

### Phase 2: every project and session from every agent
- [x] projects.py and the chooser list sessions from all installed agents, labelled by agent; resume opens the right CLI (OpenCode verified live)
- [x] memory import reads other agents' sessions through their adapter (OpenCode verified live; Codex reader built, unverified live)
- [x] memory extraction runs on whichever agent is installed (free model OK): Claude Code, else OpenCode on a free model
- Done when: a machine with only OpenCode installed (no Claude) can import, extract and recall

### Phase 3: phone without Tailscale
- [x] default: Cloudflare quick tunnel (`cloudflared`, no account), HTTPS so the phone mic works
- [x] security: the link alone is not enough; a new phone must be approved on the Mac ("Allow this phone?") and gets its own device key; tokens are long random; failed attempts rate-limited; tunnel lives only while Leel is open
- [x] pairing by QR in the window
- [x] Tailscale stays as the optional "permanent private link"
- Done when: phone pairs by QR on cellular data, an unapproved device with the URL gets nothing

### Phase 4: launch surface
- [x] README / site / install.sh say exactly what is true after phases 1-3
- [ ] launch video v2 on the new pitch
- [x] full tests + fresh-install walk (701 pass, verify.py 16/16; install.sh into a fake HOME with --no-claude: exit 0, segno present, only expected doctor failures: no models, no vault yet)

## Pre-registered launch bar (decides whether phase 2 of the product continues)
300 GitHub stars or 50 weekly active installs within 30 days of the public post.
