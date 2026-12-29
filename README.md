# Leel

**Say or type what you want Leel to do in a Mac app.**

Leel is free and open source. Free uses hosted OpenCode models with usage
limits. Claude and Codex may cost money. Your provider can receive your
request and app text, even with read-only access. Importing memory can send
session transcripts to a separate extractor.

Try “What apps are open?” Then ask Leel to find a button in Calculator,
choose an option or move through a page. Claude, Codex or Free (OpenCode)
can plan the steps. Leel checks each action and uses [Cua Driver](https://github.com/trycua/cua)
to carry it out. Approve requests on your Mac or paired phone. Your coding
sessions, projects, voice and personal memory vault share the same window.

[Install](#install) · [Drive guide and comparison](docs/HANDS.md) · [Pair a phone](docs/PHONE.md) · [What leaves your Mac](SECURITY.md)

## Three steps

1. Paste this into Terminal. It installs everything, including Mac control.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Saivinay24/leel/main/install.sh | sh
   ```

2. Open Leel and pick **Claude**, **Codex** or **Free**. Follow the sign-in
   prompt if there is one. Before choosing Claude, see
   [session permissions](SECURITY.md). The Claude voice session defaults to
   `bypassPermissions`. Mac access controls do not limit shell commands.
3. Under **Mac access** choose **Ask first** and allow the two macOS switches
   it shows. Then type **Open Calculator and work out 12 times 7**.

## Try Drive

1. Open Leel. Click the provider name any time to change it.
2. Start with the list of open apps. Under **Mac access**, choose **Ask first** to review actions or
   **Look only** for read-only access. Access starts off on a new install.
3. Open Calculator. In Drive Mac, type **Find the 7 button in Calculator**.
   For a voice command, say “Drive, find the 7 button in Calculator.”
   Use a control you can see. To try a click in Ask first, clear the display first.

From Terminal, after choosing a provider, you can also run

```bash
leel hands watch
leel drive "Find the 7 button in Calculator"
```

Drive can send app names, window titles and app text to your provider,
even in Look only (Watch in the CLI). Window screenshots are optional for Claude and Codex.
Close sensitive documents first. The [test results](docs/HANDS.md#evidence-and-alternatives)
use a fake Mac with real models. On a real Mac, clicking and typing were
checked with Claude in two apps, Calculator and TextEdit.

Web chat is a separate opt-in under Free. It uses the chat sites you are
signed in to in Chrome (ChatGPT, Gemini and four more), and Leel shows which
ones are signed in. **Those sites' terms forbid automating them and your
account could be suspended.**

## Choose your agent

In **Defaults**, choose the installed CLI you want to talk to. Leel is MIT
licensed. Your account, provider limits and model costs still apply.

| Agent | What to expect |
|---|---|
| Claude Code | Voice, session history, recall and optional desktop actions with Cua Driver. Choose Mac access → Ask first to approve individual desktop actions from your Mac or phone. |
| Codex | Use your CLI login. If the default fails, select an available ID from Codex `/model` and enter it in **Codex voice model**. A text turn and resume were verified on CLI 0.178.0. |
| OpenCode | Leave **OpenCode voice model** blank for the bundled free model choice, subject to availability. Or paste a provider/model ID from `opencode models`. A free model completed both turns. |
| Local models | Run an OpenCode-compatible server such as Ollama, then choose the exact listed ID, e.g. `ollama/llama3.2:3b` if installed. This route needs live hardware verification. Model tool support varies. |
| Gemini CLI and Cursor CLI | Experimental adapters. Full live runs pending. |

Model choices apply to voice and phone prompts. Changing the CLI, model or
focused folder separates conversations for non-Claude agents. Existing CLI
history is retained. Memory import uses a separate extractor and can send
transcripts to a provider even if your voice model is local.

## Control a Mac app from your phone

Install Leel, run `leel hands grant`, and choose **Ask first**.
In **Defaults**, set **Mac app** to the exact name of an app with one window.
Use **Find available models** to see cached Codex IDs and the models listed by
OpenCode. Availability depends on each provider.

- **“Mac, show grid.”** Find a control by position, then say “Mac, click Search at C1.”
- **“Mac, list controls.”** Read named buttons and fields through macOS accessibility.
- **“Mac, search for Jev.”** Review the text and the Search click separately.
- **“Mac, scroll down.”** Direct commands skip the model, even when you are out of credits.
- **“Mac, plan…”** Ask Codex or OpenCode to translate an instruction into a supported command.

Direct commands work alongside any agent. Claude Code also retains its broader
native Hands tools, including drag and menu actions. See
[scope and limitations](docs/HANDS.md).

## No subscription? Use relay

`leel relay "what you want built"` asks a chat model for code, runs it in a
sandbox, and sends the errors back until it works. The default is a free
OpenCode model, within its usage limit. See [docs/RELAY.md](docs/RELAY.md).

## Install

On a Mac, one command installs everything: the memory, the Leel window
(`~/Applications/Leel.app`), the `leel` command, and the Claude Code plugin if available.
Cua Driver, which
controls Mac apps, comes with it. Mac access still starts off, and macOS asks
before anything can see or click. Use `--no-claude` to skip plugin setup and
`--no-hands` to skip Cua Driver.

```bash
curl -fsSL https://raw.githubusercontent.com/Saivinay24/leel/main/install.sh | sh
```

**From a clone**

```bash
git clone https://github.com/Saivinay24/leel && cd leel && ./install.sh
```

It needs Python 3.10 or newer (it says exactly how to get one if you do not have
it), never asks for sudo, writes nothing outside your home directory, and ends by
running `leel doctor` and printing the exact uninstall. Re-running it is the
upgrade (`git pull && ./install.sh`). The installer asks before downloading
optional voice files (365 MB). Pass `--voice-models` or `--no-voice-models` to
choose in advance. Speech recognition adds about 480 MB on first use. The first ten minutes,
step by step: [docs/FRIEND.md](docs/FRIEND.md).

Then open Leel from Applications (Cmd Space, type Leel). The first time, its
setup asks what should power Leel. You can also get speech models, pick
a voice, and tick the coding sessions (Claude Code, OpenCode, Codex) you want it to learn from. One
button does the import. The same steps from a terminal:

```bash
leel backfill --apply    # learn from sessions you have already had
leel consolidate         # distil them into facts
```

Without the app, the memory alone is a standard-library Python package: see
[Installing without the app](#installing-without-the-app).

## What you actually get

**For coding**, keep using your agent and its own tools. For Drive, the
model proposes a limited set of actions and Leel handles execution.

You get both halves, and they are genuinely different things:

- **Its own intelligence.** It still reasons about problems it has never seen,
  writes code you never taught it, and tells you when you are wrong. None of
  that is traded away for the memory.
- **Your judgement.** It knows what you are building and why, who your people
  are, what you decided last month and what has changed since, how you write,
  and what you would never ship. So on the close calls it makes *your* call
  instead of the median one.

The practical difference is that you stop re-explaining your life at the start
of every session. Point it at a project and the context you would have spent ten
minutes pasting in is already there.

**It is a file, not a product.** The model of you is markdown in a git
repository you own, and every fact in it can show you the sentence you actually
said that made it believe that. Swap Claude for something else later and the
model of you stays put. No database, no vector store, no service, no
dependencies outside the Python standard library.

**And there is a window.** `leel voice` opens one dark window: the folder you
are in at the top, one terminal running your agent, and beside it an orb you hold space
to talk to. Change the folder and it offers that folder's earlier sessions to
pick up again, from every agent. The terminal is the genuine agent process on a real PTY (actual
permission prompts, actual slash commands), rendered with xterm.js, not a chat
client pretending to be one. When Claude Code asks a numbered question, the
answers also appear as buttons under the terminal. Everything else is in the
menu.
Spoken progress comes from the agent's own typed transcript, so "running the
tests" is said because a `Bash` call really started, not because a regex matched
a repainting terminal.

**It has feelings, and they mean something.** The orb takes the colour of what
the work is like: teal while it reads, steel blue while it edits, violet when a
command fails, ember when a session is waiting on you, green when the tests
pass, and white when a turn finishes clean. Two feelings at once mix into a
third colour, and a soft dot field behind the orb carries its light. Every
feeling is caused by a real event in the session, never by the model
describing itself, so the colour is a reading you can trust. `FEEL` turns it
off for a calm, single-colour window.

**Hands are an optional extra.** Nothing above needs them, and they are off
until you ask. Ask the voice to open an app, play something, turn it down, or
draft an email, and it uses `leel do`: fixed commands that check their own
result and say honestly what happened ("it is not in your library, so I
opened the search"). It can look at your screen and fly a ring to the thing
you are asking about. `leel do mail` opens a draft and you press send. A cursor
of its own that clicks in real apps is a separate opt-in
(install, then `leel hands ask`): see
[docs/HANDS.md](docs/HANDS.md).

```bash
leel do open Safari
leel do music play teardrop
leel do volume 30
leel do look
leel do point 640 400 --label "this one"
leel do check                # which macOS permissions it has, and how to fix the rest
```

The window is optional. The bare `leel` package gets you the memory, which
works in the agents you already use, with no window at all.

**And "off" means off.** Not every task wants an agent that knows you: a work
repo, a screen share, somebody else's problem:

```bash
leel memory off      # a plain agent: nothing injected, nothing recorded
leel memory on       # your clone again
```

Requires Python 3.10 or later. For details on providers, memory extraction,
phone access and what leaves your Mac, read [SECURITY.md](SECURITY.md).

### Installing without the app

`install.sh` above is the recommended path on a Mac. To install only the parts
you want, with pip: nothing is on PyPI yet, so every line below installs from
the repository. From a clone, `pip install ".[window]"` and so on does the same
thing.

| Command | What you get |
|---|---|
| `pip install "git+https://github.com/Saivinay24/leel"` | the memory. Zero dependencies. Works in the agents you already use |
| `pip install "leel[window] @ git+https://github.com/Saivinay24/leel"` | the dashboard, driven by typing |
| `pip install "leel[voice] @ git+https://github.com/Saivinay24/leel"` | the dashboard, driven by voice |
| `pip install "leel[all] @ git+https://github.com/Saivinay24/leel"` | the above plus a native desktop window |

Each extra degrades rather than breaks: without `[gui]` the window opens in your
browser, without `[voice]` you type into the same sessions, and if the speech
weights are missing it falls back to your system voice. Nobody who wants a
session manager should have to download model weights to get one.

## Setting it up

**Start with the part that asks you nothing.** If you have used Claude Code
before, months of your own real decisions are already sitting on disk:

```bash
leel backfill              # what's there; writes nothing
leel backfill --apply      # capture it
leel consolidate           # distil it into facts
```

That is a better source than any interview, because it is what you actually did
rather than what you say you do when someone asks.

**Then answer ten questions**, for the things transcripts cannot show you: who
you are (backfill alone will not even know your name), who your people are, what it must never do, how you want to be written as. About
twenty minutes, every question is optional, and the first three sections are
enough on their own.

Easiest in the window: `leel voice`, then **Setup → Answer ten questions**. It
asks them one at a time, out loud, and you answer by holding space or by
typing. Every answer is saved as you give it, so it survives closing the
window, and the last step runs exactly the command below on your behalf.

The same thing from a terminal, if you would rather write it in your own
editor: [`docs/QUICKSTART.md`](docs/QUICKSTART.md) is the same ten questions:

```bash
leel onboard --template my-answers.md  # the ten questions, to answer in your editor
leel check-extractor                  # confirm setup before you spend time
leel onboard my-answers.md            # dry run, writes nothing
leel onboard my-answers.md --apply    # file, extract, gate, seed
leel onboard --approve-identity       # after you read the drafts
```

**If you want the deep version**, `docs/INTERVIEW.md` is 137 questions across 15
sections and produces a noticeably better clone. It is there when you want it.
Almost nobody finishes it in one sitting, and nothing here requires you to.

**Then wire it into whichever agents you use.** One command, and it only touches
the ones you actually have:

```bash
leel init --dry-run    # show exactly what would change
leel init              # wire them
leel init claude       # only Claude Code, even if codex or gemini is installed
```

`leel init` wires Claude Code for the project you run it in. If you installed the
Claude Code plugin, skip this for Claude: the plugin already covers every
project, and both together run every event twice (`leel init` and `leel doctor`
both warn about it).

### Which agent gets which version

They do not offer the same hooks, so they do not all get the same thing. Rather
than average that away, here is the difference:

| | identity at start | recall per message | capture at end |
|---|---|---|---|
| **Claude Code** | SessionStart hook | UserPromptSubmit hook | Stop hook |
| **Codex** | `AGENTS.md` | `recall` tool | `remember` tool |
| **Gemini CLI** | `GEMINI.md` | `recall` tool | `remember` tool |

Leel uses Claude Code hooks to load identity, score prompts and capture
sessions automatically. For Codex and Gemini, the project file asks the
agent to call `identity`, `recall` and `remember`. The agent can skip a call,
and the tools need a working MCP connection. All three use the same vault.

**What was observed on real CLIs** (2026-11-30, codex-cli 0.147.0, gemini
0.56.0, Claude Code 2.1.332; transcripts in
[eval/CROSS_VENDOR-2026-11-30.md](eval/CROSS_VENDOR-2026-11-30.md)):

- **Claude Code to Codex and back: observed working.** A fact told to Claude
  Code was answered by `codex exec` through the `recall` tool, and a fact Codex
  saved with `remember` was answered by `claude -p` through the recall hook.
  Both go through consolidation first: a fact becomes recallable after the next
  `leel consolidate`, not the instant it is said.
- **Gemini CLI: wiring observed, round trip not.** Gemini finds the config,
  starts the server and reports it connected. No model call has been made yet,
  because the test account's Gemini sign-in was refused by Google. Treat Gemini
  as *wired, unproven* until that run exists.
- **Gemini only starts MCP servers in folders you have trusted**, user-level
  ones included. `leel init gemini` warns when the project is not trusted;
  trust it once in interactive `gemini`, or use `--skip-trust` headless.
- **Recall on Codex and Gemini depends on the model passing your words
  through.** Recall is lexical, so the tool asks for your message verbatim.
  A model that rewrites "when does Zephyr ship?" into its own keywords gets
  nothing back.

### What it costs

Measured on a real vault, not estimated: roughly **2.5–4¢ per session on
Sonnet**, most of which is the fixed `CLAUDE.md` floor you would pay anyway.
Recall deduplicates per session, so a conversation that stays on one subject
pays for a fact once rather than on every turn, 74% cheaper on the shape where
the clone is most useful. Narration, retrieval, speech, and the usage meters
cost zero tokens.

```bash
leel tokens    # measures against your own vault, not mine
```

Full breakdown: [`docs/TOKENS.md`](docs/TOKENS.md).

**Before you answer 137 questions, make sure extraction can actually run.**
`--apply` turns your answers into facts by shelling out to an extractor command
(default `claude -p`, i.e. the Claude Code CLI, installed and authenticated).
If that command is missing, `--apply` used to complete with exit code 0 having
written zero facts, no error, no hint anything was wrong. It no longer does:
a run that processes real sources and extracts nothing at all now exits
non-zero with the exact fix. Check it first with
`leel check-extractor`, and if you'd rather use something else,
point `LEEL_EXTRACTOR_CMD` at any command that reads a prompt on stdin and
prints JSON with a `"candidates"` key on stdout (set
`LEEL_EXTRACTOR_INPUT=argv` if yours takes the prompt as its final argument
instead):

```bash
export LEEL_EXTRACTOR_CMD="my-llm-cli --json"
```

See `docs/HOOKS.md#extractor-configuration` for the full contract.

What `--apply` does:

| Step | Result |
|---|---|
| splits your answers by section | one capture per section in `episodic/inbox/`, unconsolidated |
| runs the ordinary consolidation pipeline | every candidate must quote your own words verbatim and clear the REJECT gate |
| writes what survives | entity nodes in `people/`, `projects/`, `goals/`, `concepts/`, each fact provenanced back to the answer that produced it |
| assembles `identity.md` and `now.md` | as **drafts** in `proposals/`, verbatim from your text, never installed |
| converts the decision-calibration section | one eval golden case per scenario, in `eval/cases/` |

Onboarding gets no privileges. It does not have its own extractor, its own gate,
or its own writer: it files captures and calls the same pipeline every later
session goes through, so a fact learned at setup is checked exactly as hard as a
fact learned in month six. And it cannot write `identity.md` or `now.md`, because
nothing scripted can. It drafts them and stops. Installing a draft is a separate
command that backs the old file up first, and the file stays locked against
scripts afterwards. Checks 24 to 29 exist to prove all of that.

Try the whole path with no model configured and no interview answered:

```bash
leel onboard tools/example_answers.md \
  --apply --fixture tools/example_onboard_fixture.json
```

### GUI setup (optional)

Everything above also runs as a small pywebview wizard, if you would rather click
through it than type commands:

```bash
pip install pywebview        # or the [gui] extra
leel setup-gui
```

It is the same four steps as the terminal path, as screens in one window:
prereq check, pick your answered interview file (native file picker) or the
bundled example, run `onboard --apply` with the real output streamed into an
action-feed panel, review the `identity.md`/`now.md` drafts with
Approve/Edit/Reject per file, then run `init-hooks`. It calls the exact same
`onboard.py`/`hooks.py` functions the terminal commands call; it is not a second
implementation of onboarding, and the terminal path above is equally supported
and requires none of this dependency.

## Then wire it in, and forget about it

The interview is how you seed the vault once. Hooks are how it stays alive after
that.

```bash
leel init                  # every agent this machine has
```

From then on, in that project, on Claude Code:

| Event | What the agent gets | Cost |
|---|---|---|
| session starts | `identity.md` + `now.md` + pending proposals, loaded involuntarily | one file read |
| you send a message | a capped, relevance-gated block of whatever the vault knows about it, or nothing | lexical, no model call |
| session ends | the transcript written to `episodic/sessions/`, unconsolidated | one file write |

On Codex and Gemini the same three things happen, by a weaker mechanism; see
[Which agent gets which version](#which-agent-gets-which-version) above.

Then something runs `consolidate` and `maintain` off the live path, and today's
conversation becomes graph facts with your own words as provenance. That loop is
the product: it is how a vault seeded in one sitting keeps up with you for a year
without you ever curating it. You do not have to schedule it. When a session
starts and a pass is due (every 2h by default, sooner if 10 or more captures
pile up), the SessionStart hook starts one in the background and returns without
waiting for it. `leel voice` can also run it on its own interval, and
`leel consolidate` still works by hand or from cron. All of them share one lock,
so two passes never write the vault at once.

Something you tell the agent to remember (the MCP `remember` tool,
`/leel:remember`, `leel remember`) does not wait for that pass. It is recallable
from the very next prompt, under a `PROVISIONAL` label that says it has not been
through the grounding and reject gates yet. When the pass runs, the provisional
copy disappears and whatever survived the gates is in the graph instead.

### Install as a Claude Code plugin

If Claude Code is the only agent you use, you can skip pip and `leel init`
entirely. Inside Claude Code:

```
/plugin marketplace add Saivinay24/leel
/plugin install leel@leel
```

or, on Claude Code 2.1.275 or later, in one step:

```
/plugin install leel --marketplace Saivinay24/leel
```

Restart the session and the same three hooks from the table above run in every
project, plus the `recall`, `identity` and `remember` MCP tools. Nothing is
pip-installed: the plugin carries the memory engine, which is pure standard
library, and runs it with the `python3` on your PATH (3.10 or newer).

- **Where the vault lives.** `LEEL_DIR` if you set it, else whatever
  `leel vault <path>` saved for this machine, else `~/.leel/vault`. Never inside
  the plugin's own folder, which Claude Code replaces on every update.
- **First run.** With an empty vault nothing is injected and nothing errors.
  Sessions are still captured on stop, so the vault starts filling from day one.
  Seed it properly with `leel backfill` or `leel onboard` (those need the pip
  install, or `python3 -m leel` from a clone).
- **It runs itself.** Captures happen on stop. Consolidation, maintenance and
  the index rebuild happen in a detached background process that a session
  start launches when a pass is due (default every 2h; `leel autopass every 30m`
  or `off`, or `LEEL_CONSOLIDATE_EVERY` for one shell). The hook does not wait
  for it. Its log and status live in `~/.leel/passes/`, never in the vault. The
  memory switch applies: `off` starts nothing, `capture-only` still learns.
- **Slash commands.** `/leel:status` (last pass, pending captures, failures,
  switch, vault), `/leel:remember <text>`, `/leel:why` (why the last prompt did
  or did not get a recall block), `/leel:off`, `/leel:on`. Each is a thin wrapper
  over the same `leel` command in a terminal.
- **When it breaks, it says so.** A stalled loop (captures pending and no good
  pass in twice the interval), a pass with failed sources, and a broken
  extractor all show up in `/leel:status` and `leel doctor`, each with the
  command that fixes it.
- **Do not wire both.** If you already ran `leel init` or `leel init-hooks` in a
  project, remove those hooks from its `.claude/settings.json` before enabling
  the plugin, or every event runs twice.
- **Turning it off.** `/plugin disable leel@leel`, or `leel memory off` to keep the
  plugin installed while nothing is injected or recorded.

## The window

```bash
leel voice                 # a real desktop window
leel voice --browser       # serve only; open the printed URL (it carries this launch's secret)
leel voice --no-voice      # no microphone; type into the same sessions
leel doctor                # what is wired, what is broken, how to fix it
```

**Push to talk, and only that.** Hold space, the mic button, or the orb. There
is no always-listening mode, deliberately: voice activity detection could not
reliably tell the clone's own reply from yours (text-to-speech output *is*
speech), so it interrupted itself. Holding a key silences the speaker before a
frame is captured, which deletes the problem rather than managing it.

**Speech comes from typed events, not from the screen.** Progress narration is
driven by `tool_use` / `tool_result` / `assistant` entries in the agent's own
transcript. It is structurally incapable of reading your prompt back to you or
narrating a file's contents, because those are different event types and it
never speaks them. `verify.py` fails the build if anything reintroduces
terminal scraping.

**An orb that tells the truth.** One function computes the state from recorded
facts in one ordered pass (`hearing > thinking > speaking > working > blocked >
listening`), and nothing else may assign it. That is a checked invariant, not a
convention: when four threads each set it directly, the last writer won and the
orb lied.

Speech recognition and the default voice run on your Mac. Your CLI uses
its own login. Selected providers can receive prompts, code, screenshots and
recalled notes. Optional online voices receive text. See [data flows](SECURITY.md).

Machine-local state (window preferences, chosen voice, model sizes, the
consolidation log) lives in `~/.leel-voice`, deliberately **not** in the vault:
the vault is a git repository you may sync between machines, and a chosen
whisper size should not follow you across them or turn up in a diff.

`leel doctor` is worth running first. It checks the things that fail
silently (missing binary, expired extractor, unsound graph, unauthenticated MCP
server, no input device), and every failure comes with the command that fixes
it. A red dot that does not tell you what to do is just anxiety.

## Your phone

Choose **Approvals only** for single Hands decisions. **Full access** also grants chat, screen and terminal access. Only pair devices you trust.
For the temporary link, install cloudflared first (`brew install cloudflared`).
Open the menu, go to **Phone**, press **Show the phone code**, scan it with your
phone's camera, match the four characters on both screens and select access on the Mac.

How it stays yours, since the link goes over the internet:

- The link is a free Cloudflare quick tunnel (`brew install cloudflared`; no
  account). It is HTTPS, so the phone's microphone works, and it exists only
  while Leel is open. Close Leel or press **Turn off** and the address is dead.
- The address alone gets nothing. Each code works once, for ten minutes. The
  phone that opens it waits on a "waiting for your Mac" page until you choose access on the Mac. Grants last up to 12 hours from scanning.
  Stopping the link removes QR grants. Cloudflare Quick Tunnels are for testing.
- An allowed phone carries its own key. Only a hash of it is stored on the Mac.
  Remove any phone from the same tab; `leel phone off` removes them all.
- Repeated failed attempts from one address are turned away.

Want a permanent private link instead? Tailscale still works:
`leel phone tunnel` publishes the same app only to devices on your own tailnet.

## Honest gaps

- **The microphone path is the least tested thing here.** Everything downstream
  of it is verified through typed input; live speech through whisper has no
  automated test, because a test that needs somebody to talk into it does not
  run in CI.
- **Not every agent is verified live for every feature.** Verified on this
  Mac: voice, session list, resume, memory import, extraction and recall on
  Claude Code and on OpenCode with a free model; OpenCode reading the memory
  over MCP. Codex completed a synthetic CLI turn and resume with a selected
  model. Full microphone tests are still pending. Also pending are Gemini CLI (its free tier no longer accepts
  this client) and Cursor CLI (not signed in). Their adapters are written
  against each CLI's documented stream format and will be checked before they
  are claimed.
- **The phone link has been verified end to end with a scripted phone, not yet
  with a real phone on cellular data.** Pairing, waiting, allow, the app, a call
  with every direct path blocked, a
  refused stranger and turning it off all ran through a real Cloudflare tunnel.
- **Gemini CLI has not completed a live round trip.** Codex and Claude Code
  were observed passing facts both ways through one vault. Gemini 0.56.0 loads
  and connects the server, but the test account's sign-in was refused before
  any model call, so a Gemini answer from the vault is still unobserved.
- **Cross-agent memory is only partly instant.** An explicit remember is
  recallable by any agent on the vault from the next prompt, as provisional
  (observed live on Claude Code; Codex and Gemini read it through the same
  `recall` code, not yet observed live). Everything else said in a session
  reaches the others after the next consolidation pass, which is a model call.
- **Recall is lexical, on every agent.** Extra words in a question ("answer in
  one sentence") or a different inflection ("ship" vs "ships") can drop it
  below the relevance bar and return nothing. That happens on the hook path
  and the MCP path alike.
- **Linux is unverified.** The PTY and websocket layers are POSIX and should be
  fine; the system-voice fallback and the Spotlight helpers in the voice prompt
  are macOS-specific.

**Why there are still no embeddings in here, measured rather than argued.**
Leel's retrieval is lexical, and measured alone it drops from 92.6% to 70.4%
when questions are paraphrased away from the vault's vocabulary (48.1% before
retrieval started matching Porter stems instead of exact tokens, see
[`eval/REPORT-2026-11-30-PARAPHRASE.md`](eval/REPORT-2026-11-30-PARAPHRASE.md)). The instinct was
that a language model sitting downstream of the injected block would bridge most
of that gap, since bridging paraphrase is a thing models are good at. Measured
directly (`eval/benchmark_agent.py`, a real model reading the real injected
block), that instinct is only partly right: the model does bridge individual
paraphrases when it sees the evidence, but at the time, for about half the
paraphrased questions the lexical gate never retrieved anything to bridge (now 6
of 27, after stem matching), and that failure sits upstream of any agent. The honest number is under
[Measured performance](#measured-performance). Adding an embedding index is still
not this repo's answer to that gap. It would fix retrieval, which is where the
gap actually lives, but it is a dependency, an index to keep warm, and a second
thing that can go stale, and it hasn't been built or measured here. The gap is
reported plainly instead of closed by claim.

`init-hooks` merges: your existing permissions and hooks survive it, re-running
is a no-op, and the old settings file is backed up first. `--dry-run` shows you
the command it would add.

## The demo vault is a test fixture, not a persona to adopt

```bash
python3 tools/seed_persona.py --reset                          # rebuild examples/vault/
LEEL_DIR=examples/vault leel recall "why did the demo slip"
```

`examples/vault/` ships holding a fictional freelance game developer, fifteen synthetic
sessions across seven months, and the graph those sessions produce. It is there
so you can evaluate the architecture in two minutes without answering 137
questions first, and so the verifier has a corpus with real temporal structure to
assert against. It is **not** the intended way to use this. Nobody should ship an
agent that believes it is a fictional game developer. Real setup is the interview
above; the persona is a fixture, and `docs/PERSONA.md` documents what each part
of it was built to test.

## The idea in one paragraph

Most agent memory systems treat remembering as a retrieval problem: embed
everything the user says, search it later. That works until the user changes
their mind. An embedding store asked "what is the ship date" cheerfully returns
April's answer and July's answer with no way to tell which one is true, because
"true" is not a property it stores. Leel treats remembering as a
**bookkeeping** problem instead. Facts are typed, attached to entities, stamped
with the window in which they were true, and linked to the conversation that
produced them. New information does not overwrite old information, it closes it.

## Architecture

```
  live session                      off the live path
 +------------+                   +--------------------+
 |  capture   | -- raw markdown-> |    consolidate     |
 | (stop hook)|                   |  extract           |
 +------------+                   |  GROUND check      |
        ^                         |  REJECT gate       |
        |                         |  write + supersede |
 +------------+                   +---------+----------+
 |   recall   | <-- index.json -------+     |
 | (injection)|                       |     v
 +------------+                   +---------------------+
        |   access.jsonl          |   markdown vault    |
        +-----------------------> |  (source of truth)  |
                   reinforcement  +---------+-----------+
                                            |
                                  +---------v-----------+
                                  |      maintain       |
                                  | links, dedup,       |
                                  | decay, proposals    |
                                  +---------------------+
```

Four processes, and only one of them runs while the user is waiting.

**capture** and **recall** are the entire live-path cost, and `hooks.py` is what
puts them there. Capture takes the transcript your agent harness already has,
strips tool noise, and writes a markdown file: no model call, no extraction, no
latency, and if everything downstream is broken the conversation is still saved.
Recall reads an index and scores strings. Neither calls a model, because the
model is the thing on the other side of them.

**consolidate** is the sleep pass. It runs on a timer or by hand, asks a model to
propose candidate facts from unconsolidated captures, and then refuses most of
them. Survivors are written by deterministic code.

**recall** scores the index and returns either a small block of relevant facts or
nothing at all.

**maintain** is the janitor: repair links, find duplicates, decay unused notes,
strengthen used ones, and draft proposals for the files it is not allowed to
edit.

## The five design decisions

### 1. Facts are bi-temporal, and contradictions close windows

Every fact carries `valid_from`, optionally `valid_to`, and a `provenance` link.
When a contradicting fact arrives, the old one is stamped, tagged `[superseded]`,
and moved to a `## History` section. It is never edited in place and never
deleted.

```markdown
## Current facts
- target:: demo build for the October Next Fest window (valid_from: 2026-07-05, provenance: [[2026-07-05-e3d1c8b7]])

## History
- target:: demo build for the June Next Fest window (valid_to: 2026-07-05, valid_from: 2026-04-08, provenance: [[2026-04-08-9b0d34fe]]) [superseded]
```

That is four questions answered from one entity file: what is true now, what was
true before, when it changed, and which conversation changed it. A store that
keeps only the latest value answers one of the four. A store that keeps both
values without windows answers none of them reliably, because it cannot tell you
which is current.

### 2. Every generator gets a checker

Exactly one component is allowed to be a language model: the extractor that reads
a transcript and proposes candidate facts. It has no write access. Two
independent checkers sit between it and the vault, and both run inside the write
path rather than in the prompt.

**The REJECT gate** drops candidates that are junk: salience below 3, a junk
category, a junk pattern (meals, weather, greetings, "as an AI"), a fact with no
entity, an event with no linked entity. This is what keeps a memory store from
degenerating into a landfill of "the user said hello" after a few hundred
sessions. Precision matters more than recall here, because a false memory is
retrieved with exactly the same confidence as a true one.

**The GROUND check** is stricter and catches the more dangerous failure. Every
candidate must carry a `quote`: a verbatim span from the source. Before anything
is written, that quote is searched for in the actual transcript. If it is not
there, the candidate is discarded, no matter how plausible it sounds.

A quote that exists is not enough on its own, because a real quote can carry a
false value: "we moved the launch to April 2" filed as "launch is March 14". So
the check also asks whether the quote supports the claim. The claim's dates,
numbers and names must appear in the quote or the few hundred characters around
it (normalized, so "April 2", "2 April" and "2026-04-02" are one date and "ten"
and "10" are one number), and a quote that names a different known person or
project than the candidate's entity is rejected. These show up as
`UNGROUNDED (quote does not support value)` or `(quote does not support entity)`.
This is lexical, not semantic: it does not catch a flipped negation or a wrong
ordinary word. Measured in `eval/BAR-ground-support.md`.

The demo corpus exercises both. Two of its candidates are planted failures, one
mundane and one fabricated, and the seeder reports them being caught:

```
REJECT 'made coffee before starting': salience 2 < 3
UNGROUNDED (quote not found in source): 'signed a two-game publishing deal'
```

An invented fact carrying a provenance link is worse than no memory at all,
because the provenance makes it look verified.

### 3. A typed graph, not a vector store

Facts hang off typed entities (`person`, `project`, `concept`, `skill`, `goal`,
`artifact`, `organization`) connected by typed wikilinks. Retrieval scores nodes,
then walks one hop out from the top hits.

That hop is the point. Ask "what does the publisher want" and lexical scoring
finds the publisher's node; expansion pulls in the project it links to, where the
answer about the ship date actually lives. Chunk similarity does not do this,
because the chunk that mentions the publisher and the chunk that holds the date
are not similar to each other. They are *connected*, which is a different
relation, and only a graph stores it.

Retrieval itself is IDF-weighted lexical overlap with three components (recency,
importance, relevance) in the Generative Agents shape, plus field weighting so
that matching a note's name beats matching its prose. No embeddings. At the scale
a personal vault reaches, lexical retrieval over a curated vocabulary is accurate,
instant, free, and auditable: you can see exactly why a note ranked, which you
cannot do with a cosine distance. Swapping in embeddings is a contained change to
one function when a vault outgrows this, and not before.

### 4. Silence beats noise

`recall.context_block()` returns an empty string when nothing clears the bar, and
the bar is two independent gates on raw (not normalized) signals: the top hit
needs enough IDF mass, and the query needs to be mostly made of words the vault
knows.

The second gate exists because of a real bug. Min-max normalizing an all-zero
relevance vector produces all ones, so a query that matched nothing looked
maximally relevant and floated junk into the context window. Normalized scores
are relative, and the top hit is always 1.0 no matter how bad it is. Gate on the
raw signal.

An irrelevant memory block does not merely waste tokens. It actively misleads the
model reading it, which has no way to know the memory was a bad match.

### 5. No destructive operation on an ambiguous signal

The maintenance pass can merge duplicate entities, and merging is effectively
irreversible even though the file is archived, because every inbound link has
already been rewritten. So it merges automatically only on an **exact shared name
or alias**, which is the precise fingerprint of extractor fragmentation.

Everything weaker is reported and left alone. A token subset is not evidence of
sameness: `tidewright` is a strict subset of `tidewright-artbook`, and those are
two different things. The same rule gates fact-key collapsing behind an explicit
flag, because `degree` and `degree_correction` look like the same slot and are
not. When the signal is ambiguous, the system reports and a human decides.

The corollary: `identity.md` and `now.md` are human-curated and the write
function raises `PermissionError` on them, by filename and by frontmatter type.
The system is allowed to notice that `now.md` has gone stale and to draft the
update into `proposals/`. It is not allowed to apply it.

## How it compares

This is an architectural comparison, not a benchmark. Leel has **not** been
run on LongMemEval or LoCoMo proper, so nothing in this table is a performance
claim. Its own measured numbers, on its own corpus, are in
[`eval/REPORT-2026-07-26.md`](eval/REPORT-2026-07-26.md).

| | Leel | Mem0 | Zep / Graphiti | Letta (MemGPT) |
|---|---|---|---|---|
| Store | markdown files in git | vector plus optional graph store | temporal knowledge graph in a database | database-backed memory blocks |
| Unit | typed fact on a typed entity | extracted memory string | episode plus extracted entities and edges | text block plus archival passages |
| Contradictions | window closed, old fact kept in History | newer memory updates or replaces | edges invalidated over time | agent rewrites its own blocks |
| Anti-junk | REJECT gate plus GROUND check, both outside the model | extraction prompt | extraction pipeline | agent judgement |
| Retrieval | lexical IDF plus salience plus recency, one graph hop | vector similarity | graph plus semantic search | paging blocks in and out of context |
| Runs | local, no service, no dependencies | service or SDK | service | service |
| Inspect a memory | open the file | query the API | query the API | query the API |

Where the ideas come from: bi-temporal edge invalidation is the property Zep's
Graphiti gets right and is the direct ancestor of the supersession rule here. The
recency plus importance plus relevance score is from the Generative Agents paper.
The self-editing memory idea is MemGPT's.

Where Leel deliberately differs:

- **The checkers live outside the model.** Systems that rely on the extraction
  prompt for quality inherit every bad day the model has. A gate in code does not
  have bad days. Nothing here trusts a model's own claim about the importance or
  the truth of what it just extracted.
- **Files, not a service.** The vault is greppable, diffable, reviewable in a pull
  request, and openable in any markdown editor. When a memory is wrong you fix it
  with a text editor and the fix is a commit with an author and a timestamp. Git
  gives you a second, coarser temporal axis for free.
- **Provenance is mandatory, not decorative.** Verifier check 35 fails the build
  if any assertion in the vault lacks a link to its source.
- **The system knows what it may not touch.** Human-curated files are enforced in
  code, and machine suggestions for them land in a proposals folder.

What Leel does not do, honestly: no embeddings, so a query phrased entirely
in synonyms will miss. That is measured, not hedged: 92.6% strict pass when a
question uses the vault's vocabulary, 70.4% when it is paraphrased away from it. No multi-user or multi-tenant story. No server, no API, no
concurrency control beyond what a filesystem gives you. It is built for one
person's agent, running on one machine, remembering one life.

## Measured performance

```bash
python3 eval/benchmark.py --verbose
```

60 questions over the demo corpus, following the LongMemEval and LoCoMo task
taxonomies, scoring the exact string `context_block()` hands an agent. Full
writeup, including the two defects the benchmark found in the injection gates and
the honest comparison against Mem0's and Zep's published figures, is in
[`eval/REPORT-2026-07-26.md`](eval/REPORT-2026-07-26.md). Per-question results
for the current column are in [`eval/RESULTS-2026-11-30.json`](eval/RESULTS-2026-11-30.json),
and the write-up with every rejected variant is in [`eval/REPORT-2026-11-30-PARAPHRASE.md`](eval/REPORT-2026-11-30-PARAPHRASE.md);
`leel recall --explain "<question>"` shows which gate, if any, silenced a query.

| | 2026-07-26 | now |
|---|---|---|
| strict evidence pass, 56 answerable questions | 69.6% | 82.1% |
| lexical phrasing / paraphrased phrasing | 92.6% / 48.1% | 92.6% / 70.4% |
| superseded values leaked as current | 0 of 8 | 0 of 8 |
| correct silence on unanswerable questions | 75% | 75% |
| context size against pasting the whole corpus | 97.0% smaller | 96.9% smaller |

The change between the columns: retrieval matches Porter stems on both sides
("released" meets "release"), and possessives and determiners from the NLTK
stopword list no longer count as topic words the vault has never heard of. The
gate thresholds did not move. The paraphrase gap is still the headline
limitation: 70.4% is below the 75% bar set before the work started
([`eval/BAR-paraphrase.md`](eval/BAR-paraphrase.md)). The six paraphrased
questions still missing are real synonym gaps ("financial cushion" for runway,
"terms" for licence) that no word-form rule can bridge, and loosening the gates
to let them through would trade correct silences for confident noise.

**These numbers are on the demo vault, which was seeded by hand.** They
measure retrieval, not the whole pipeline. Built end to end instead, from the
same 15 raw sessions through the real `claude -p` extractor, Leel scores 25/60
to 27/60, and 23/42 to 25/42 on the questions whose evidence actually appears
in the raw text (three extractor samples, the 25/42 one on older code; two
samples on the same code differ by 2, so the spread is mostly the extractor). Reproduce it with `python3 eval/benchmark_e2e.py` (about 15 model calls
on a fresh run, zero on a cached re-run). The strict scorer counts 1 or 2 of 8
superseded values leaked per run; in the two latest runs every one of those is
the current fact naming the value it replaced ("dropped from nine months to
five"), not a stale value shown as current. Of the failures, about 16 are
benchmark wording the raw sessions never use, 12 to 13 are retrieval or the
silence gate, and 2 to 5 are facts the extractor missed or the GROUND support
check dropped. On the same sessions and the same Claude Code hook path,
agentcairn 0.26.2 scores 17/42 at its best setting.
Write-up: [`eval/HEAD_TO_HEAD-agentcairn-2026-11-30.md`](eval/HEAD_TO_HEAD-agentcairn-2026-11-30.md).

**On a real user's prompts** (instructions, corrections, pastes, not clean
questions), the share of prompts that got an irrelevant block fell from 50.5%
to 35.2% on a held-out split. That misses the 25.2% bar set in advance:
[`eval/REPORT-2026-11-30-REAL-PROMPTS.md`](eval/REPORT-2026-11-30-REAL-PROMPTS.md).

**Does putting a real agent on top of the block close that gap?** Tested directly,
not assumed: `eval/benchmark_agent.py` injects through the real hook path
(`hooks.prompt_submit`, the exact `UserPromptSubmit` handler) and has a model
answer using only what it received, opt-in because it costs one model call per
question. It does not. Full writeup, including why, is in
[`eval/REPORT-2026-07-28-AGENT.md`](eval/REPORT-2026-07-28-AGENT.md).

Measured 2026-07-28, before stemming; not re-run since.

| | retrieval alone | agent-in-the-loop |
|---|---|---|
| strict pass, answerable | 69.6% | 60.7% |
| paraphrase phrasing | 48.1% | 37.0% |
| correct abstention | 75.0% | 100% |

At the time, for roughly half the paraphrased questions the coverage gate never
retrieved any evidence at all; an agent reading nothing cannot bridge anything, so the dominant
failure is upstream of the agent, not downstream. Where evidence did reach the
model, some of the strict-substring misses were the model answering correctly in
its own words rather than quoting the note, which the fixed-string grader cannot
credit. The fix for the paraphrase gap, if it is worth closing, is still on the
retrieval side, not the agent. Stem matching (2026-11-30) closed the part of it
that was word forms; the remaining part is synonyms, which a stdlib scorer
cannot bridge without a model or embeddings.

## Layout

```
leel/
  config.py        vault location, entity folders
  core.py          gates, frontmatter I/O, entity resolution, bi-temporal writes
  indexer.py       markdown -> index.json projection
  recall.py        scoring, graph expansion, injection block, salience decay
  capture.py       transcript cleaning and session notes
  hooks.py         the live path: three handlers plus the settings installer
  consolidate.py   the sleep pass, extractor prompt, end-to-end pipeline
  maintain.py      links, key drift, duplicates, reinforcement, proposals
  onboard.py       the interview to vault path, drafts, eval cases
  backfill.py      seed from coding sessions you have already had
  agents.py        wiring for Claude Code, Codex and Gemini CLI
  mcp.py           the vault as an MCP server, for agents without hooks
  plugin.py        Claude Code plugin entry: vault resolution, never-fail hooks
  switch.py        on / learn-only / off
  injected.py      per-session dedup, so a fact is paid for once
  lint.py          check a draft against how you write
  tokens.py        measure the live path against your own vault
  verify.py        38 numbered checks
  voice/           the window. Optional; nothing above imports it
    cli.py         `leel voice` and `leel doctor`
    server.py      local aiohttp: static files, control socket, PTY channel
    pty_pane.py    one PTY per pane -- a real `claude`, not a chat client
    panes.py       the pane roster; supervisor.py the session daemon client
    transcript.py  tails the agent's JSONL into typed events
    narrate.py     typed event -> one spoken line, from templates
    speakable.py   assistant markdown -> speech-safe text
    voice_loop.py  mic -> whisper -> pane -> narration -> speakers
    stt.py, tts.py Silero VAD, faster-whisper, Kokoro
    health.py      the things that fail silently (`leel doctor`)
    ui/            the page, and vendored xterm.js
mem/               the old name, kept as a thin alias that forwards to leel/
.claude-plugin/
  plugin.json      the Claude Code plugin manifest (the plugin's name lives here;
                   the listing icon goes at .claude-plugin/icon.png, not added yet)
  marketplace.json makes this repo installable with /plugin marketplace add
plugin/
  run.py           what the plugin's hooks and MCP server execute
  hooks.json       SessionStart, UserPromptSubmit, Stop
docs/
  INTERVIEW.md     the 137-question setup interview
  SCHEMA.md        the data contract
  HOOKS.md         the hooks, the installer, and wiring other harnesses
  PERSONA.md       the fictional demo persona and what it tests
tools/
  seed_persona.py  the fictional demo corpus
  example_answers.md            a short filled-in interview
  example_onboard_fixture.json  candidates, so onboarding runs with no model
examples/vault/    the demo vault, checked in, evaluated by `verify` and `eval/`
vault/             your real vault (gitignored, empty on a fresh clone; onboarding
                   writes here by default so it never collides with the demo)
eval/              benchmark harness and reports
```

## Commands

```bash
leel backfill       # seed from sessions you have already had; --apply to write
leel onboard a.md   # --apply to write; --fixture; --approve-identity
leel init           # wire claude / codex / gemini; --dry-run to preview
leel voice          # the window; --browser, --no-voice, --port
leel doctor         # what is wired, what is broken, how to fix it

leel memory off     # on / capture-only / off
leel status         # last pass, pending captures, failures, switch, vault
leel remember "..." # recallable from the next prompt, provisional until consolidated
leel why            # why the last prompt did or did not get a recall block
leel autopass       # the background pass: run (now), every <2h|30m|off>, due
leel recall "..."   # --context for bodies, --block for injection, --decay
leel consolidate    # extract, gate, write; --dry-run, --fixture, --commit
leel lint draft.md  # check a draft against your `lint::` rules
leel tokens         # what the live path costs against your own vault

leel hook           # the live-path handler the hooks call
leel mcp            # serve the vault over MCP on stdio
leel capture        # stdin JSON from your harness stop hook
leel index          # rebuild index.json
leel maintain       # dry run by default; --apply, --merge-dupes, --merge-keys
leel verify         # exit non-zero on any failed check
```

`LEEL_DIR` points the whole system at a different vault (defaults to
`~/.leel/vault` for a pip install or the plugin, and to `vault/` beside the
library when you run from a clone; `leel vault <path>` remembers another
choice for this machine; the demo fixture lives at `examples/vault/` and is
never the default).
`LEEL_EXTRACTOR_CMD` sets the extractor subprocess (anything that reads a
prompt on stdin and prints JSON; `LEEL_EXTRACTOR_INPUT=argv` passes it as the
last argument instead). `LEEL_EXTRACTOR_CHUNK_CHARS` and
`LEEL_EXTRACTOR_MAX_CHUNKS` bound how much of one capture goes to the extractor
per call and per source (defaults 150000 and 12).

### Formerly Mem

This project was called Mem until it was renamed Leel. An install made under
the old name keeps working without you doing anything:

| Old | Still works? | New |
|---|---|---|
| `mem <command>`, `python3 -m mem ...` | yes, with a one-line note on stderr | `leel <command>`, `python3 -m leel ...` |
| `import mem`, `from mem.recall import ...` | yes, the same modules | `import leel` |
| hooks wired as `python3 -m mem hook` | yes; `leel init` replaces them in place, never adds a second copy | `python3 -m leel hook` |
| `MEM_DIR`, `MEM_EXTRACTOR_CMD`, any `MEM_*` | yes, read when the `LEEL_*` name is not set | `LEEL_DIR`, `LEEL_EXTRACTOR_CMD`, ... |
| `~/.mem`, `~/.mem-voice` | yes, used as long as `~/.leel` / `~/.leel-voice` does not exist | `~/.leel`, `~/.leel-voice` |
| `mem:start` blocks in AGENTS.md / GEMINI.md, the `mem` MCP server in Codex and Gemini | yes; `leel init` rewrites them under the new name | `leel:start`, MCP server `leel` |

Nothing is moved for you. To switch an old install over, run `leel init` once
and, if you like, `mv ~/.mem ~/.leel && mv ~/.mem-voice ~/.leel-voice` while
the window is closed. The Claude Code plugin is now `leel@leel`; if you had
installed it under the old name, uninstall that one and install `leel@leel`.

## Verification

`leel verify` runs 38 checks. Checks 1 to 23 build a throwaway
vault in a temp directory and exercise the machinery directly: supersession,
history preservation, both gates, the identity guard, entity resolution and
fuzzy matching, event immutability, index round-tripping of `valid_to`, ranking,
injection silence, key drift, duplicate merging and its refusal to merge subsets,
link repair, decay, reinforcement, proposals, and the full consolidation
pipeline. Checks 24 to 29 cover onboarding, running against the example answers
and fixture in `tools/`: the parser's refusal to shred an in-answer list into
fake questions, one verbatim capture per section, entities seeded through the
real gates with a planted junk candidate and a planted ungrounded one, drafts
that never touch `identity.md`, approval that backs up the previous file and
leaves it locked, and golden cases that point back at the capture they came from.
Checks 30 to 33 cover the live path, driven through the real hook dispatcher
with the JSON a harness actually sends: SessionStart carrying identity core and
pending proposals, UserPromptSubmit injecting byte-for-byte what `recall` would
and staying silent on short, slash and junk prompts, Stop round-tripping a
transcript into `episodic/`, and `init-hooks` merging into a populated
`settings.json` idempotently without writing a machine-specific path. Checks 34
to 36 assert properties of whichever vault is configured: no dangling links,
every assertion provenanced, identity-core present and guarded. Check 37 covers
the failure that used to be silent: a missing extractor now exits non-zero and
leaves the capture unconsolidated so the run is retryable, rather than reporting
success over an empty vault. Check 38 covers the GROUND support half: a real
quote carrying a false date, a false number, or the wrong person is reported,
and the same date written differently is kept.

Two more suites cover the window:

```bash
python3 verify.py          # 16 structural checks, no hardware needed
python3 -m pytest tests    # behavioural tests
```

`verify.py` runs on a machine with no microphone, no weights, no vault and no
agent installed, which is what a CI runner is, and what a new user's laptop is
five seconds before they install anything. It is mostly a static resolver: it
walks every module's AST and confirms that every import and every `module.attr`
names something real. The bug that motivated it was a call to a function that
had never been defined anywhere: valid Python, invisible to `py_compile`, fatal
the moment that line ran. The rest pin the invariants that were each once a real
bug: one function decides the orb state, nothing scrapes a terminal, the
settings panel writes the file the TTS engine watches, and nothing personal to
any one author is baked into the package.

The suite is the specification. If a claim in this README is not covered by a
numbered check, treat it as marketing.

## Licence

MIT. See `LICENSE`.
