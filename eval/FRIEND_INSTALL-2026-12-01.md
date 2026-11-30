# Friend install: dry run, 2026-12-01

The question: can someone on a Mac, added as a collaborator to the private
repository, go from nothing to a working Leel with one command, the same way a
customer will once the repository is public?

Answer: yes, with the exceptions listed under "Still manual". Every step below
ran in a sandbox `HOME` (a temp directory), never the real home, app or Claude
config. The sandboxes were deleted with `shutil.rmtree` at the end.

## Setup

- macOS on Apple Silicon, Claude Code 2.1.332, Homebrew Python 3.14.8 first on
  `PATH` (what `brew install python` gives today).
- Each run used `env -i` with only `HOME=<sandbox>`, `USER`, `TMPDIR`, `LANG`,
  and `PATH=<sandbox>/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin`.
  The sandbox `~/.local/bin` held only a symlink to the `claude` binary, the way
  Claude Code's native installer lays it out on a friend's Mac.
- "The private repo" was simulated by `git clone <worktree> leel`.
- Network during the run was slow (about 9 KB/s measured against GitHub), so
  the cold dependency download was timed once, in full, and the other runs used
  a venv pre-seeded with the same third-party packages from an existing local
  environment (marked "seeded" below). Seeding skips only the download; every
  installer step still ran.

## Results

| # | Step | Sandbox | Result | Time |
|---|---|---|---|---|
| 1 | `git clone` | cold | ok | 1.0 s |
| 2 | `./install.sh --no-voice-models`, empty venv, Python 3.14 | cold | rc 0, all steps green | 1052.5 s (download-bound at ~9 KB/s) |
| 2' | same, venv pre-seeded | seeded | rc 0 | 54.3 s |
| 3a | venv exists, `leel --help`, `leel` on PATH | both | ok: `~/.local/bin/leel -> ~/Library/Application Support/Leel/venv/bin/leel` | 0.1 s |
| 3b | `~/Applications/Leel.app` | both | `CFBundleName` = Leel, `CFBundleIconFile` = icon, `Contents/Resources/icon.icns` 398,239 bytes, 0 quarantine attributes | 0.0 s |
| 3c | `claude plugin list` (sandbox HOME) | both | `leel@leel`, enabled, read from the clone | 0.8 s |
| 4 | real `claude -p` in a sandbox project | seeded | hooks fired, see below | 8 s |
| 5 | `leel doctor` | seeded | only voice rows red (see below) | 0.4 s |
| 6 | re-run `./install.sh` | seeded | rc 0, "environment reused", same app path, one plugin, one marketplace | 6.4 s |
| 7 | curl mode: script on stdin, `LEEL_SRC=<worktree>` | seeded, fresh | rc 0, `mode=curl`, package and marketplace both from the local path, nothing fetched from GitHub | 7.9 s |
| 8 | printed uninstall, run verbatim | all three | plugin and marketplace removed, venv, app, symlink, log, `~/.leel`, `~/.leel-voice` gone | 4 s |

Cold-run evidence (step 2): `python 3.14 (/opt/homebrew/bin/python3.14)`,
`environment created`, `leel 0.1.0`, `speech on the GPU`, `~/Applications/Leel.app`,
`leel command: ~/.local/bin/leel`, `Claude Code plugin leel@leel`, then doctor
with `1 failing` (speech models, skipped on purpose). In that venv
`import webview, onnxruntime, faster_whisper` succeeded on 3.14.8.

### Step 4: the hooks, in a real session

Three model calls were budgeted; one succeeded (`claude -p 'Reply with exactly
the word ok.'` printed `ok`).

- **UserPromptSubmit** fired: `~/.leel/last-prompt.json` recorded the prompt with
  the session id, `"decision": "retrieval", "injected": 0` (empty vault, so
  silence is correct).
- **Stop** fired: `~/.leel/vault/episodic/sessions/2026-12-01-<id>.md` written,
  `consolidated: false`, 2 turns.
- **SessionStart** fired on the next session: with one capture pending it
  launched the background pass (`~/.leel/passes/vault-<id>/status.json`,
  `"trigger": "session-start"`) without waiting for it.
- That second session and the pass's extractor calls failed authentication
  ("OAuth token revoked"): the OAuth credential copied into the sandbox was
  invalidated mid-run. Cause not established. No further model calls were made.
  `leel doctor` reported the failed pass loudly, with the fix command.
- Same-session recall was then checked without a model, by sending the
  installed plugin the exact hook JSON Claude Code sends. After
  `leel remember "My favourite text editor is Helix."`, the prompt
  "What is my favourite text editor?" got the `[PROVISIONAL ...]` block with the
  fact. The phrasing "What is my favourite text editor? Answer with one word."
  got nothing: the instruction words drop query coverage to 0.5, under the 0.6
  gate. That is a recall-gate issue, logged separately, not changed here.

### Step 5: doctor on a fresh install

Green: Leel, Claude Code, Claude memory (`plugin leel@leel, every project`),
schedule, consolidation, last pass, backlog, MCP, microphone, desktop window,
app control, cursor (hands off), phone (off). Neutral `?`: session daemon (starts
with the first background session), extractor (no pass yet), memory graph (no
index until the first pass). Red: speech models only, because they were skipped.

### Step 8: what is left after uninstall

Nothing Leel installed. What remains is not Leel's: the clone folder itself
(delete it to finish), Claude Code's own `~/.claude` and `~/.claude.json`, empty
`~/Applications` and `~/.local/bin`, and pip's download cache in
`~/Library/Caches/pip`. Claude Code records the uninstalled plugin under
`declinedPlugins`; installing again was tested and works (and clears it).

## Installer design

- **One script, two modes.** Run as `./install.sh` inside a checkout it installs
  that checkout and adds the checkout as the Claude Code marketplace (a folder
  marketplace loads in place, so `git pull` alone updates the plugin). Piped
  from curl it installs `git+https://github.com/Saivinay24/leel` and adds
  `Saivinay24/leel` as the marketplace. `LEEL_SRC` and `LEEL_PLUGIN_SRC` override
  both for forks and tests.
- **Python** 3.10 or newer, found on `PATH` or in the Homebrew and python.org
  locations; otherwise it stops before creating anything and prints
  `brew install python@3.12` or the python.org link.
- **Its own venv** in `~/Library/Application Support/Leel`, rebuilt if the Python
  it was made from has gone. `leel[voice,gui]` is installed, imports are
  verified, and leel's own files are force-reinstalled every run because the
  version string does not change between commits.
- **Leel.app** built locally into `~/Applications` (no quarantine flag, no admin
  rights). `LEEL_APP_TO=/Applications` puts it in the system folder instead.
- **`leel` on PATH** by symlink into `~/.local/bin`; shell profiles are never
  edited, the one line to add is printed if needed.
- **Claude Code** wired only through `claude plugin marketplace add` and
  `claude plugin install` (both idempotent); `~/.claude/settings.json` is never
  edited by the script.
- **Opt-in:** speech models (365 MB; asked on a terminal, `--voice-models` /
  `--no-voice-models`, default no when there is no terminal) and Cua Driver
  (`--with-hands`, since hands are off by default).
- **Ends with** `leel doctor`, three next steps, the update command for the mode
  it ran in, and the exact uninstall with real paths.
- Only a running window from this install's own venv is stopped before
  upgrading; another install's window is never touched.
- A receipt (`install-receipt`: source, mode, commit, plugin source, app path)
  is written for `site/doctor.sh`.

## Still manual for the friend

- Being added as a collaborator, and `git` (Command Line Tools) to clone.
- A Python 3.10+ if the Mac has only Apple's 3.9.
- Restarting any `claude` session that was open during the install.
- macOS permission prompts on first use: Microphone (first held space bar);
  Screen Recording, Accessibility and Automation only for the features that need
  them (screen view, hands, app control).
- Speech models, if they said no during the install: `leel models --fetch`.
- `leel backfill --apply && leel consolidate` and the ten questions, which the
  installer prints as the next steps.
- Finder's sidebar "Applications" is `/Applications`, not `~/Applications`:
  the installer says to use Spotlight (Cmd Space, Leel), which indexes both.

## Not tested here

- The real GitHub fetch (`git+https`, GitHub marketplace): the repository does
  not exist yet. The curl branch was proven with the source override.
- A second successful model call (see step 4) and a full consolidation pass in
  the sandbox.
- Speech model download (skipped by design; 365 MB at the measured speed).
