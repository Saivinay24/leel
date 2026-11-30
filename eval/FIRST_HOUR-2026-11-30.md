# The first hour, as a stranger (2026-11-30)

> Commit ids in this file refer to the private pre-release development history, preserved in the tag `leel-1`. The public repository starts from a single squashed commit.

Phase CC, track CC3, acceptance bar item 4: "a new user on a fresh Mac account
goes from install to 'it knew me' with no dead ends, and `mem doctor` explains
every red light."

**Verdict.** Reached "it knew me" on the real CLI: after backfill, consolidate,
the ten-question template and the plugin, a fresh `claude -p` session answered
the fictional developer's name, staging box and launch date from the vault.
Getting there hit 6 high-severity problems (one silent self-feeding loop, two
silent data-ordering/re-queue bugs, an identity file filled with boilerplate,
no path to the questions from a pip install, and a PyPI name that installs
someone else's package). Five are fixed with tests; the PyPI name needs the
rename (track G).

## Setup

- Branch `launch/cc3-firsthour` from main `28ee18a` (465 passed / 0 failed).
- Sandbox: a temp `HOME` under the session scratchpad, every command run through
  `env -i` with only `HOME`, `USER`, `PATH`, `TERM`, `LANG`, `TMPDIR`. No real
  `~/.claude`, `~/.mem`, `~/.mem-voice` was read or written. The author's
  running Mem.app was never touched.
- Claude Code 2.1.332. Auth: the login-keychain OAuth credential copied to the
  sandbox `~/.claude/.credentials.json` (mode 600), deleted at the end.
- Python: a fresh `python3 -m venv` (3.12.11). A second venv with the core
  wheel only, to test the zero-dependency install.
- History: three synthetic Claude Code transcripts for a fictional developer,
  **Marta Kovac**, solo backend dev on **Tidepool** (Go + Postgres tide forecast
  API), cofounder Jonas Berg, staging box `kelp-02`, "no ORMs, sqlc only",
  launch March 14 later moved to April 2. The record structure (session-owner,
  queue-operation, user/assistant with content blocks, tool_use/tool_result,
  attachment, system, last-prompt, per-record timestamps and cwd) was copied
  from a real transcript read-only; every word of content is invented.
- Real extractor (`claude -p`) throughout, no fixtures: 7 consolidation calls,
  2 onboarding calls, 2 `check-extractor` probes, 4 sessions.

## Timeline

| # | Step (as the README orders it) | Time | Result |
|---|---|---|---|
| 1 | `python3 -m venv venv` | 1s | ok |
| 1 | `python -m build --wheel` | 4s | ok, but three setuptools deprecation banners (F13) |
| 1 | `pip install "<wheel>[window]"` | 458s | ok. First attempt stalled 10+ min and was killed. PyPI was at about 17 KB/s from this machine, so this is network, not Mem |
| 1 | `pip install <wheel>` (core, `--no-index`) | 2.3s | ok, zero dependencies as promised |
| 1 | `pip install "<wheel>[voice]"` | skipped | onnxruntime, faster-whisper (ctranslate2), numpy, scipy, numba, mlx, aiortc wheels plus 365 MB of weights; not feasible at 17 KB/s |
| 1 | `mem --version` | 0.7s | rc 2, no such flag (F15) |
| 2 | `mem backfill` | 0.04s | found the 3 sessions, dry run |
| 2 | `mem backfill --apply` | 0.04s | captured, but every session dated today (F3) |
| 2 | `mem check-extractor` | 13.9s | OK |
| 2 | `mem consolidate` | 56.1s | 3 calls, 18 facts kept, 0 rejected, 0 ungrounded |
| 2 | `mem recall "what is our staging server called"` | 0.04s | kelp-02, correct |
| 2 | `mem verify` (backfill's suggested next step) | 0.04s | rc 2: only runs from a clone (F12) |
| 2 | `mem backfill --apply` again | 0.04s | re-captured 8: reset 3 consolidated sessions to unconsolidated (F4) and picked up 4 of Mem's own extractor calls (F2) |
| 3 | `claude plugin marketplace add <clone>` | 1s | ok |
| 3 | `claude plugin install mem@mem` | <1s | ok, user scope |
| 3 | first session, empty vault | 23s | "unknown", no error, session captured on Stop. Model said it was not granted the memory MCP tools (F17) |
| 3 | `mem init` | 0.05s | wired Claude (project), Codex and Gemini (binaries on PATH); no warning that the plugin already wires Claude (F8) |
| 4 | `claude -p` "my name, first deploy box, launch date?" | 10s | kelp-02 and April 2 correct; **name unknown** (F5) |
| 5 | `mem voice --browser --no-voice --port 47999` | up in ~2s | see below |
| 6 | `mem doctor` | 0.36s | 2 FAIL, 5 "?"; no row says whether memory is wired (F8, F9, F10) |
| 6 | follow each fix | | `mem index` fixes the graph row; `claude plugin disable mem@mem` or removing the project hooks clears the wired-twice row (after fixes) |
| + | `mem onboard --template my-answers.md` (new) | 0.05s | the ten questions as a file |
| + | `mem onboard my-answers.md --apply` | 36.1s | 2 sections answered, 6 facts, drafts in proposals/ |
| + | `mem onboard --approve-identity` | 0.05s | installed an identity.md that was only drafting instructions (F6) |
| 4 | `claude -p`, same question, after fixes | 10s | **"Marta Kovac"**, kelp-02, April 2 (moved from March 14). It knew her. |

Step 5 detail (headless, python urllib plus a hand-rolled RFC 6455 handshake):
`GET /` 32,777 bytes (title `mem`), `/ui/app.js` 200 (116 KB), `/ui/style.css`
200 (75 KB), `/ws` 101 Switching Protocols, snapshot of 10 message types
(`panes usage memory health interview hands muted feel.palette git roster`),
`pane.open` (plain, cwd tidepool) produced a second listed pane running a real
`claude --session-id ...` child within 8.4s, `pane.close` removed a pane.
SIGTERM: server exited at once and the pane's `claude` child was gone a moment
later; no stray processes. (SIGINT did nothing only because a backgrounded
non-interactive shell job ignores SIGINT; not a Mem bug.)

## Frictions

Severity: **blocker** stops the journey; **high** silently wrong or a dead end;
**medium** confusing or a red light without a working fix; **low** polish.

| ID | Sev | Friction | Status |
|---|---|---|---|
| F1 | blocker | README's first line `pip install "mem[voice]"`: the name `mem` on PyPI (1.0.1) is an unrelated package. A stranger installs somebody else's code | Docs fixed (`3ad9e14`, `396ebc2`): "Not on PyPI yet", install from a clone. Real fix is the rename (track G) |
| F2 | high | `mem backfill` captured Mem's own `claude -p` extractor and probe transcripts from `~/.claude/projects` (4 of 8 "new" sessions after one consolidate), each embedding an earlier session: the self-feeding loop that `28ee18a` closed on the hook path, reopened through backfill | **Fixed** `4b18337`: skip transcripts whose first user message is `EXTRACT_PROMPT` or the check-extractor probe. Test |
| F3 | high | Backfill dated every historical session today. Consolidation reads sources in filename order, so "launch March 14" vs "moved to April 2" was ordered by two random session ids, and facts/events got today as `valid_from` | **Fixed** `6b5ebc3`: capture dates a session by its first transcript timestamp (local day), mtime fallback. Re-run: files 2026-11-27/28/29, `valid_from` and events carry the real days, March 14 correctly superseded by April 2. 3 tests |
| F4 | high | A second `mem backfill --apply` rewrote already-consolidated captures as `consolidated: false`, queueing every one for another model call | **Fixed** `6b5ebc3`: backfill skips session ids already in the vault and says so. Test |
| F5 | high | Backfill plus consolidate alone does not know who you are: no `identity.md`, "my name" cannot lexically match `people/marta-kovac.md`, and style preferences land on an entity called `user` | **Partly fixed**: backfill output and README now say transcripts teach projects, not who you are, and point at the ten questions. Not fixed: drafting an identity proposal from transcripts (see proposals) |
| F6 | high | `--approve-identity` installed the draft's own instructions ("Edit this down... Until you do, identity.md is untouched.") into the file every session loads, and installed an identity draft with zero answered sections | **Fixed** `5eb2ad9`: draft note marked and stripped on install; empty drafts refused with a reason. 2 tests |
| F7 | medium | No terminal path to the ten questions from a pip install: README said `cp docs/QUICKSTART.md`, and `docs/` is not in the wheel | **Fixed** `3baf6d4`: `mem onboard --template [path]`, rendered from the window's own question list (one renderer, cannot drift), never overwrites. 2 tests |
| F8 | medium | `mem doctor` never said whether memory is wired into Claude Code; plugin plus `mem init` (both in the README) went unflagged by init and doctor | **Fixed** `b9afa37`: new "Claude memory" row (plugin / hooks here / not wired / wired twice, each with a fix that was run and works); `mem init` warns when the plugin is enabled. 4 tests |
| F9 | medium | On a `[window]` install doctor showed red "Speech models: 4 missing" whose fix downloads weights that install cannot run, and "Microphone: unavailable (ModuleNotFoundError)" | **Fixed** `b9afa37`: both informational with `pip install "mem[voice]"` as the fix; with the voice extra, missing weights stay red and point at `mem models`. Em dashes out of doctor text. 2 tests |
| F10 | medium | Doctor "Extractor: no pass has run yet" right after a successful `mem consolidate` (it reads only the window's `~/.mem-voice/consolidate.log`), and "Memory schedule: ok, every 2h while this window is open" with no window open: nothing is scheduled for plugin or CLI users | Not fixed: CC1 owns consolidation visibility and auto-consolidation. Recorded for CC1 |
| F11 | medium | `mem init` from a pip install writes `PYTHONPATH=<venv site-packages> python3 -m mem hook`: whatever `python3` is first on Claude Code's PATH runs the venv's package. Worked here on 3.9, 3.12 and 3.14, so not reproduced as a failure; the MCP launcher already uses `sys.executable` for exactly this reason | Not fixed (Law 1: no reproduction). Proposed: `sys.executable` for installed copies, keep the portable form for clones |
| F12 | low | Next-step hints said `python3 -m mem ...` (wrong interpreter in a venv) and suggested `mem verify`, which refuses outside a clone; backfill did not print the vault path | **Fixed** `6b5ebc3`, `5eb2ad9`: hints use the command the user has; vault path printed. Test |
| F13 | low | Building the wheel printed three setuptools deprecation banners (license table and classifier) | **Fixed** `396ebc2`: SPDX `license = "MIT"`, setuptools>=77; build is clean |
| F14 | low | README said `MEM_DIR` defaults to `vault/` beside the library (true only in a clone; a pip install uses `~/.mem/vault`) and that doctor checks "nine things" (it checks 15) | **Fixed** `396ebc2` |
| F15 | low | `mem --version` is rc 2 | Not fixed. Proposed: print `mem.__version__` |
| F16 | low | `mem consolidate` does not rebuild `index.json`, so doctor shows "? Memory graph: index.json not readable" until `mem index` (recall works without it) | Not fixed (CC1's auto pass runs consolidate + index). Proposed: index at the end of every consolidate |
| F17 | low | Plugin MCP tools need a permission grant; under `claude -p` the model said it was not granted the memory tools. Hooks are unaffected, which is why recall still worked | Not fixed. Proposed: document an allow rule for `mcp__plugin_mem_mem__*`, or ship one if the plugin format allows |
| F18 | low | Bare `mem init` also wires Codex and Gemini whenever their binaries exist (writes `~/.codex/config.toml`, `AGENTS.md`, `GEMINI.md`) | Docs fixed `3ad9e14`: `mem init claude` for Claude-only users. Behaviour unchanged (Codex/Gemini parked) |
| F19 | low | No un-wire command: doctor's wired-twice fix for project hooks means hand-editing JSON | Not fixed. Proposed: `mem init --undo [claude]` |
| F20 | low | Doctor counts the missing `[gui]` extra as failing, so a correct `[window]` install always ends "1 failing", exit 1. Its fix works | Left as is: the row exists because a Dock launch without pywebview looks like a crash (existing test). Worth a "warn, not counted" level later |
| F21 | info | Extraction fragments one thing across entities: the launch date lives on `forecast-service`, `launch`, `public-launch`, `harbour-pilot-launch`; preferences on `user` and `response-style` | Not fixed (extraction quality; recall relevance is CC2). Proposed below |
| F22 | info | `mem voice --browser` prints its URL without flushing, so it is missing when stdout goes to a log | Not fixed (terminal users see it) |

## What was fixed (commits on `launch/cc3-firsthour`)

| Commit | What |
|---|---|
| `6b5ebc3` | capture dates by transcript; backfill skips already-captured ids; next-step hints (F3, F4, F12) |
| `3baf6d4` | `mem onboard --template` (F7) |
| `b9afa37` | doctor wiring row, voice-extra awareness, init warns on plugin (F8, F9) |
| `396ebc2` | README / QUICKSTART first-hour fixes, pyproject license (F1, F13, F14) |
| `4b18337` | backfill skips Mem's own extractor transcripts (F2) |
| `5eb2ad9` | approve-identity strips the draft note, refuses empty drafts (F6) |
| `3ad9e14` | README: `mem init claude`, init is per-project, plugin replaces it (F18) |

`tests/test_first_hour.py`: 16 tests. All 16 fail on the pre-fix code of the
module each one covers (checked by stashing the source changes and re-running).

## Bigger ones, with a proposed fix

1. **Identity from transcripts (F5).** Backfill is the README's "start here", and
   it never produces `identity.md`. Proposal: when a pass writes facts onto a
   self-entity (`user`, or the person the transcript's author names as "I am
   X"), draft `proposals/identity-<date>.md` from those quotes, verbatim, the
   same way onboarding drafts it; `--approve-identity` installs it. Keeps the
   rule that no script writes identity.md.
2. **Consolidation status outside the window (F10, F16).** CC1's background pass
   should write the same `consolidate.log` start marker and `wrote:` lines doctor
   reads, from the CLI and plugin paths too, and run `index` at the end.
3. **Hook interpreter (F11).** Use `sys.executable` when the package is
   installed, matching `agents.mcp_command`; add a doctor check that runs the
   configured hook command once with an empty payload and reports a non-zero exit.
4. **Self-entity mapping in extraction (F21).** Add to the extractor prompt: facts
   about the person writing the log go on their named person entity, never on
   "user". Measure on CC2's set before shipping.
5. **PyPI name (F1).** Only the rename fixes it; until then the clone install is
   the only honest instruction.

## Checks at the end

```
python3 -m pytest -q          481 passed, 3 skipped
python3 verify.py             RESULT: 16/16 checks passed
python3 -m mem verify         RESULT: 37/37 checks passed
claude plugin validate .      Validation passed
```

## Cleanup

The sandbox (temp HOME with the copied `.credentials.json`, both venvs, the
plugin cache, the synthetic transcripts, all vault copies) was deleted with
`shutil.rmtree`. No process from the sandbox was left running.
