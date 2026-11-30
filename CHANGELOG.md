# Changelog

> Commit ids in this file refer to the private pre-release development history, preserved in the tag `leel-1`. The public repository starts from a single squashed commit.

Entries are grouped by the phases documented in `PROGRESS.md`, oldest first.
This project has not tagged a release yet; all of it predates `v0.1.0`.

## Unreleased

### Renamed to Leel

- **The product is now Leel** (formerly Mem). Package `leel`, command `leel`,
  `python3 -m leel`, Claude Code plugin `leel@leel` (slash commands
  `/leel:status` and so on, MCP server `leel`), app bundle `Leel.app`, repo
  `Saivinay24/leel`. Entries below this one use the old name, as written then.
- **Old installs keep working, nothing is moved.** `mem` stays as a console
  script and a thin `mem` package that forwards to `leel` (one note on stderr),
  so hooks wired as `python3 -m mem hook`, an MCP server launched as
  `-m mem mcp`, an older app bundle and `python -m mem.voice.hands gate` all
  still run. Every `MEM_*` variable is honoured when its `LEEL_*` name is not
  set; child processes get both `LEEL_SKIP_HOOKS` and `MEM_SKIP_HOOKS`.
  `~/.leel` and `~/.leel-voice` are the new state folders, but an existing
  `~/.mem` / `~/.mem-voice` keeps being used while the new one does not exist.
- **Re-wiring migrates in place.** `leel init` / `init-hooks` recognise the old
  `mem hook` command, `mem:start` context blocks, the `# >>> mem start` Codex
  block and Leel's own `mem` Gemini server entry, and replace them with the new
  names instead of adding a second copy. `doctor` recognises both, and the
  plugin under either name. The window accepts `X-Mem-Token` as well as
  `X-Leel-Token`.
- Install is from the repository for now
  (`pip install "git+https://github.com/Saivinay24/leel"`); nothing is on PyPI.

### End-to-end benchmark and cross-entity supersession

- **`python3 eval/benchmark_e2e.py`** builds a fresh temp vault from the 15 raw
  demo sessions through the real write path (capture, `mem consolidate` with
  the real `claude -p` extractor, index) and scores it with the same
  `evaluate()` as `eval/benchmark.py`. Extractor outputs are cached by
  `sha256(model, prompt)` under the gitignored `eval/e2e_cache/`, so re-runs
  cost zero model calls; `--fresh` re-extracts, `--offline` never calls the
  model, `--max-calls` caps spend. It reports the full set and the
  raw-evidence subset, computed by rule (evidence verbatim in the raw text).
  Two fresh runs on current code: 27/60 and 25/60, 24/42 and 23/42, below the
  25/42 bar set in advance (`eval/BAR-e2e.md`).
- **An explicit update now closes a stale value filed on another entity.**
  "runway is five months now, not nine" went onto a goal while "nine months of
  runway" stayed current on a project, because supersession only compared keys
  inside one entity. Now, when the grounded quote names the replaced value
  (`not`, `no longer`, `from X to`, `down from`, ...), the old fact states that
  value in the same unit, and the two entities are linked by name or alias,
  the old fact is closed into `## History` with `valid_to`, `superseded_by`
  and `superseded_in`. Unrelated entities holding the same number are never
  touched. The demo vault reseeds byte for byte.

### GROUND checks that the quote supports the claim

- **A real quote with a false value is no longer kept.** The GROUND check used
  to keep any candidate whose quote existed in the source, so "we moved the
  launch to April 2" filed as "launch is March 14" went in with a provenance
  link. Now the claim's dates, numbers and names must appear in the quote or
  its 400-character context (dates and number words normalized), the quote's
  own date or number must agree with the claim's when both state one, and a
  quote naming a different known entity of the same type is rejected.
- Failures land in the same `ungrounded` report with new reasons,
  `quote does not support value` and `quote does not support entity`, plus a
  detail of what was missing. Nothing that was discarded before is kept now.
- Measured against a bar written before the fix (`eval/BAR-ground-support.md`,
  `eval/ground_support/measure.py`): planted false values rejected 76/76,
  real extractor output kept 27/27, demo benchmark unchanged. One hand-written
  seeding candidate names a project its session never mentions and is now
  rejected on re-seed; the committed demo vault is unchanged.
### Window: end to end on main (CC4)

- **The Memory card now shows background passes.** It read only the window's
  own `consolidate.log`, so after the SessionStart pass had written facts it
  still said "Last folded in never" while `mem doctor` was right. It now reads
  the shared pass status (`~/.mem/passes/<vault>/status.json`), the same file
  `mem status` and `mem doctor` read, words problems the same way, and names
  who ran the pass. With the window's cadence off it no longer claims nothing
  will fold sessions in when the session-start pass is on.
- **A quick push-to-talk tap is no longer a turn.** The 0.5s floor counted
  samples, and with 4096-sample capture blocks a 0.25s tap was over it;
  whisper heard room noise as "Thank you." and sent it to the clone. The key
  now has to be held 0.5s as well.
- Proof: `eval/WINDOW_E2E-2026-11-30.md`.

### Window: per-launch secret on the local endpoints

- **Other local users and programs can no longer drive the window.** Every
  `mem voice` makes a fresh random token and every local request (all HTTP
  paths, the static files, and the `/ws` and `/pty` websocket upgrades) must
  carry it, or gets 403. Before this, any process that could reach
  127.0.0.1, including other user accounts on the same Mac, could type into
  a session running with `bypassPermissions`; the Origin check only stopped
  web pages.
- The window gets the token in its first URL (`?t=`), which the server swaps
  for an `HttpOnly`, `SameSite=Strict` session cookie and then drops from the
  address. `mem voice --browser` prints that URL. Local tools read
  `~/.mem-voice/local-token` (mode 0600, written at launch, removed at exit)
  and send it as `X-Mem-Token`; the hands gate does this.
- Phone access is unchanged: tunnel requests still need the phone login and
  never the launch token, and neither token opens the other path. The Origin
  check stays.
- A same-user process can still read the token file; see SECURITY.md,
  section 3, for the limits.
### It runs itself (Claude Code)

- **Consolidation no longer needs the window or cron.** On `SessionStart`, if
  captures are pending, no pass is running and one is due (default every 2h,
  or 10+ pending and 15+ minutes since the last), the hook starts
  `mem autopass run` fully detached (own session, stdin `/dev/null`, output to
  `~/.mem/passes/<vault>/pass.log`, `MEM_SKIP_HOOKS=1`) and returns. The pass
  runs consolidate, `maintain --apply` and index under a vault lockfile with
  stale-lock recovery. Interval: `mem autopass every 30m|2h|off` or
  `MEM_CONSOLIDATE_EVERY`. The memory switch `off` starts nothing;
  `capture-only` still learns. Hook median 22.1ms before, 22.6ms when not
  due, 25.5ms on the run that spawns.
- **Every consolidation records its outcome** in one status file and takes the
  same lock, whoever runs it (background pass, window, `mem consolidate`), so
  two passes never write the vault at once.
- **A remember is recallable from the next prompt.** Unconsolidated
  `- summary::` inbox entries (MCP `remember`, `mem remember`,
  `/mem:remember`) are read on every prompt and injected under a
  `PROVISIONAL` header (not yet grounded). Same coverage gate as the graph;
  the graph side of the block is scored without them, and the demo benchmark
  is unchanged (92.6% lexical, 70.4% paraphrase). They disappear when a pass
  consolidates the inbox. The GROUND and REJECT gates are untouched.
- **New commands:** `mem status`, `mem remember`, `mem why`, `mem autopass`,
  and the plugin slash commands `/mem:status`, `/mem:remember`, `/mem:why`,
  `/mem:off`, `/mem:on` (thin wrappers via `plugin/run.py cli`).
- **`mem doctor` and the Health panel** flag a stalled loop (captures pending,
  no good pass in twice the interval), a last pass with failed sources, and a
  broken extractor, each with its fix command, read from the shared status.
- Fixed: a remember made after that day's inbox file was consolidated was
  appended under `consolidated: true` and never read again; it now goes to
  `<date>-2.md`. Fixed: a source that changed while a pass was reading it (a
  new remember, a Stop rewrite with more turns) was marked consolidated with
  the new text unread; it is now left for the next pass.
- Tests and `mem verify` no longer write pass state or per-session dedup
  files into the real `~/.mem`.

### Consolidation robustness

- Mem's own model calls no longer feed back into the vault. Every extractor
  subprocess runs with `MEM_SKIP_HOOKS=1`, and the hook dispatcher stays silent
  when it sees it. Without this, a user-level hook (the plugin) captured each
  consolidation `claude -p` call as a session, which the next pass consolidated
  with another model call: a loop that spent usage on Mem talking to itself.

- **Extractor contract change: the prompt now goes on stdin.** It used to be
  the final command-line argument, and a multi-MB session overflowed the OS
  argument limit (`OSError: [Errno 7] Argument list too long: 'claude'`),
  which killed the whole consolidation run and stalled every queued session
  behind it. The default `claude -p` reads stdin. A custom
  `MEM_EXTRACTOR_CMD` that only accepts the prompt as an argument keeps
  working with `MEM_EXTRACTOR_INPUT=argv`. `check-extractor` probes through
  the same path as a real run.
- Large captures are split into ordered chunks on line boundaries
  (`MEM_EXTRACTOR_CHUNK_CHARS`, default 150000) with a cap per source
  (`MEM_EXTRACTOR_MAX_CHUNKS`, default 12; when capped, chunks are picked
  evenly first to last and the skip is logged). The GROUND check still
  verifies every quote against the full original capture. The extraction
  prompt, the REJECT gate and the GROUND check are unchanged.
- One failing source no longer stops the run. Any per-source failure stays
  unconsolidated for the next pass, is listed in the summary and in the
  report's `failed_sources`, and the other sources still consolidate. The exit
  code is non-zero only when sources failed and nothing was extracted at all,
  as before. Onboarding uses the same path.

### Claude Code plugin

- Mem now installs as a Claude Code plugin: `/plugin marketplace add
  Saivinay24/mem` then `/plugin install mem@mem`. The repository root is both
  the marketplace (`.claude-plugin/marketplace.json`) and the plugin
  (`.claude-plugin/plugin.json`), so the stdlib-only `mem` package ships inside
  the plugin and nothing is pip-installed.
- Hooks and the MCP server run `python3 plugin/run.py hook|mcp`, which puts the
  plugin root first on `sys.path` and dispatches through `mem/plugin.py` to the
  existing handlers. The hook path always exits 0 and prints nothing on failure.
- The plugin resolves the vault as `MEM_DIR`, then the saved `mem vault`
  choice, then `~/.mem/vault`. Without this the vault would have landed inside
  the plugin cache, because that copy looks like a source checkout to
  `config.py`, and the next plugin update would have deleted it.
- `claude plugin validate --strict .` passes. Proved end to end in a sandboxed
  HOME with the real CLI: install, then one `claude -p` session in which
  SessionStart loaded identity, UserPromptSubmit injected a seeded fact the
  model then quoted, and Stop wrote the capture; MCP `recall` and `remember`
  also worked through the plugin.
- The product name appears in the plugin as `name` in `.claude-plugin/plugin.json`
  (canonical) and is repeated in `.claude-plugin/marketplace.json`, which Claude
  Code requires to match; `tests/test_plugin.py` fails if they drift.

### Open-source readiness pass

- Added `SECURITY.md`, stating plainly that `onboard --apply` sends interview
  answers to the configured extractor (a hosted model by default), and listing
  the known weaknesses rather than carrying them quietly. `docs/INTERVIEW.md`
  now carries the same disclosure above the questions, where the decision is
  actually made.
- Added CI (`.github/workflows/verify.yml`): the verifier on Python 3.10-3.13
  across Linux and macOS, a stdlib-only import check, a determinism gate that
  fails if `seed_persona.py --reset` no longer reproduces the checked-in demo
  corpus, the retrieval benchmark, and a wheel-contents check.
- Fixed three packaging defects, each confirmed by installing into a clean
  venv: `gui/wizard.html` was not included in the wheel, so `setup-gui` raised
  `FileNotFoundError` on an installed copy; the default vault resolved to a
  path inside `site-packages`, where the next upgrade would delete it (it now
  falls back to `~/.mem/vault` when not running from a checkout); and
  there was no console script, so `mem` was `mem` only.
- Corrected stale claims in `README.md`: the verifier runs 37 checks, not 36;
  the provenance assertion is check 35, not 31; measured context reduction is
  97.0%.
- Removed dangling references to an unrelated private project from
  `gui/wizard.py` and `gui/wizard.html`, keeping the threading rationale.
- Added `CODE_OF_CONDUCT.md`, a bug-report template, and a PR template, all of
  which tell reporters not to paste a real vault into a public issue.
- Anonymized private local-path references in `PROGRESS.md` ahead of public
  release. (`bd91c78`)

## Phase 3C: one-command setup, tested end to end

- Fixed a real defect: the default vault path collided with the shipped demo
  persona, so onboarding with no `MEM_DIR` set a new user's facts into
  the fixture. Demo fixture moved to `examples/vault/`; `vault/` is now the
  real, empty-by-default, gitignored vault. (`a1367d3`)

## Phase 3B: agent-in-the-loop benchmark

- Added `eval/benchmark_agent.py`, re-running the question set through a real
  model reading the injected block instead of scoring the raw block. Honest
  negative: paraphrase accuracy did not improve over retrieval alone. (`db6ee0a`)

## Phase 3A: hooks, the live path

- Added `mem/hooks.py`: `SessionStart`, `UserPromptSubmit`, and `Stop`
  handlers, plus `init-hooks` to merge them into a project's
  `.claude/settings.json`. Verifier grew from 32 to 36 checks (37 today).
  README rewritten
  around the hook loop as the primary usage path. (`2c4d611`)

## Phase 2C: history hygiene

- Fixed a leaked private path baked into a committed benchmark artifact;
  `benchmark.py` now writes repository-relative paths. Swept commit history
  with `git filter-repo` to remove a private repo path and internal brief that
  had been committed early on, keeping authorship and commit narrative intact.
  (`dae1da2`, `b33bcd6`)

## Phase 2B: LongMemEval/LoCoMo-style benchmark

- Added `eval/benchmark.py`: 60 questions over the demo corpus, lexical vs.
  paraphrased phrasing, single-hop/multi-hop/temporal/abstention/adversarial
  categories. Found and fixed two real defects in the injection gates
  (relevance floor read off the wrong hit, coverage gate penalized on function
  words). 69.6% strict evidence pass on answerable questions. (`36d855f`)

## Phase 2A / docs: interview onboarding, docs pass

- Added `mem/onboard.py`: interview-based setup that files captures,
  runs them through the ordinary consolidation pipeline, and drafts
  `identity.md`/`now.md` for human approval rather than writing them directly.
  (`c962ce0`)
- README, hooks and persona docs, and `PROGRESS.md` written up; the internal
  planning brief untracked. (`2a02f97`)

## Phase 1: core library, verifier, demo vault

- Vault schema, deterministic core (REJECT gate, GROUND check, bi-temporal
  `apply_fact`/`apply_event`), markdown indexer, and the recall/retrieval
  scorer. (`d6c7fbe`)
- Stop-hook capture, consolidation pipeline, maintenance pass, and the first
  26-check verifier. (`844dec3`)
- Fictional persona (Nadia Fenwick) and 15-session synthetic corpus as the
  test fixture, 26/26 verifier green. (`49f44c8`)
