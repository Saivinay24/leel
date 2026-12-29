# Mac app control

## Drive a Mac app by voice or text

1. Install Leel (Mac control comes with it). Open Leel. Choose Claude Code,
   Codex or Free (OpenCode). Follow the sign-in or installation prompt if
   needed. Click the provider name to switch later.
2. Start by listing open apps. Hands starts off. Under **Mac access**,
   choose **Ask first** to review actions or **Look only** to read without acting.
3. In Drive Mac, type **Find the 7 button in Calculator** with Calculator
   open. You can also say **Drive, find the 7 button in Calculator** or
   run `leel drive "Find the 7 button in Calculator"`. Cua Driver needs
   Accessibility for controls and Screen Recording for images. Follow the
   prompts in Leel or use `leel hands grant` for permission help.
4. For a reversible step, clear Calculator, choose **Ask first** and try **Click
   the 7 button in Calculator**. Review the app and control before approving.
   Use `leel hands off` to turn off access.

**Free** in setup chooses a model. **Automatic** under Mac access relaxes
approvals.
The two settings are independent. ChatGPT web requires separate opt-in
inside Free. **OpenAI's terms forbid automating the site and your account
could be suspended.** See [the bridge setup](RELAY.md#chat-sites-in-your-own-chrome).

You can name an app and a window by its exact title. Otherwise, the model
can choose from installed and running apps, open one or switch between
apps. Leel tries the frontmost usable window, skips inaccessible or
menu-only views when possible and pins the chosen window for actions.
The **Mac app** preference is for
direct commands below. The CLI uses your chosen provider unless you specify
`--brain claude`, `--brain codex`, `--brain opencode` or `--brain chatgpt`.
Selecting ChatGPT still requires prior consent. Drive's OpenCode route uses
the bundled free model, even if you configured a different voice model.

### What happens during a task

Drive can send your task, app names, window titles, recent actions and
accessible window text to the provider. Close sensitive documents first.
OpenCode uses its usual environment and can keep session history.

The model can propose batches of up to five steps. Leel can click tabs and
buttons, toggle checkboxes, type in fields, choose values, use supported
keys and shortcuts, invoke a menu, scroll, open a web address or wait.
It marks partial views so the model can ask for controls by name.
Before acting, Leel checks the level and resolves the target again.
A clock changing elsewhere need not interrupt a step. A changed target,
ambiguous control or lack of visible progress can stop the task. Check
the app before retrying. A visible change cannot prove external delivery.

When a task changed something, Leel asks the model one more question before
it says done: does the final screen show what was asked? If the answer is no,
the task goes back with what is missing, twice at most. The check cannot
approve a step or act. It sends your task and the final window text to the
same provider once more. Tasks that only read are not checked.

With Claude or Codex, you can allow window screenshots for a task, or
pass `--image` to `leel drive`. This can expose everything in the captured
window, including sensitive content omitted from the text view. Pixel
clicks always need approval. Canvas-only apps may still lack accessible
evidence for a result. OpenCode and ChatGPT web use text only.

- **Look only** blocks input. **Ask first** requests approval for each action unless
  you temporarily allow ordinary steps. **Automatic** allows ordinary steps
  automatically. Risky actions still need individual approval, including
  sending, paying, deleting, installing and clicks on unlabeled controls.
  Drive excludes fields marked secure. Screen text cannot grant approval
  or change the level. It can still mislead the model.
- **Window and voice**. No prefix is needed in Drive Mac. Use “Drive,”
  for an explicit voice request. Say or type a correction during a task.
  Click Stop, press Escape twice in the window or say “Drive, stop” to cancel.
- **Phone**. A [paired phone](PHONE.md) can approve a dashboard step.
  With Full access, tap Stop or send “Drive: stop” or a new instruction.
- **Terminal**. A separate `leel drive` run takes approval at its own
  terminal. Type `y` or `yes` within two minutes to allow a step. Use Ctrl+C to stop.
  It cannot receive instructions from the window or phone.

Stopping cannot undo input already delivered. Check the window before
starting another request.

## Evidence and alternatives

Run `python3 -m eval.drive_bench` in the checkout. The offline test
passed **56/56** scripted runs in 8.42 seconds (120 proposals,
68 writes, 372 snapshots). Each of four source routes attempted 14 tasks.
The fake Mac simulates overlapping windows, unresolved reads, partial trees,
changing clocks, fresh element tokens and unverifiable input. Tasks include
opening an app, querying hidden text, scrolling, toggling a checkbox twice,
advancing two pages and selecting a tab. The judge checks actual fixture
state, visible evidence, writes and approvals. The scripted answers are
correct by construction, so this run checks Leel's loop and gate, not a model.

For a real model with the same fake Mac, run
`python3 -m eval.drive_bench --live-brain opencode`, substituting `claude`
or `codex` as desired. This sends synthetic data to the provider and uses
your allowance. A limit or sign-in problem stops the run. One slow or
unusable answer fails only its own task. Measured on 2026-12-27, one run each:

| Model route | Tasks passed | Total time |
|---|---|---|
| Free: OpenCode, bundled free model | 14 of 14 | 178 s |
| Claude CLI, Haiku | 14 of 14 | 90 s |
| Codex CLI | 14 of 14 | 152 s |

With the second look described above switched on, all three were rerun on
2026-12-30, one run each: Claude CLI on Haiku 14 of 14 in 142 s, Codex CLI
14 of 14 in 166 s, Free (OpenCode) 14 of 14 in 159 s.

The same day, on a real Mac in Ask first with every step approved by a test
script, Claude and Codex each: worked out a sum in Calculator, typed a line
into a new TextEdit document, carried a result from Calculator into TextEdit
in one task, and clicked a named box on a web page that was only a drawing,
by position, in a Safari window that stayed in the background. That is four
tasks and one run each, not a benchmark. Those runs are where these came from:

- **A new window is followed.** When a step opens a document or a dialog,
  Leel moves to it, as a person's eyes would.
- **What one app showed travels to the next.** A model sees one window at a
  time. When it switches app it can carry a note, and if it does not, Leel
  records what the window it left was showing.
- **Keys the Mac holds back are sent with the window in front.** Cua Driver
  will not send a shortcut to a window it cannot confirm has the keyboard. It
  says so, and Leel repeats that one step with the window brought forward.
- **Clicks by position.** With image access on, a control that has no
  accessibility row can be clicked at a point in the picture.

Results vary between runs. Earlier runs on earlier revisions gave OpenCode
11 to 14 of 14 and Claude 12 to 14 of 14. Two OpenCode answers in those
runs took over 60 seconds and were counted as failures.

On one real Mac, Claude completed two tasks with every step approved.
It worked out 12 times 7 in Calculator and read 84 from the display in 16
seconds, and it made a new TextEdit document and typed a line in 25
seconds. Each passed once from start to finish, after earlier runs failed
and exposed faults that the fake Mac had hidden. Those are fixed: apps open
in the background, some have no window, and the driver lists plain text
apart from controls. The fake Mac now copies the first and the last.

Reading was also checked in Chrome, Claude, System Settings, Preview and
Finder. In a file panel with a long list, the buttons can be out of reach.
Real permission prompts, screenshots, ChatGPT web, voice, and Codex or Free
driving a real app still need a live check. No head-to-head timing against
other tools was run.

These comparisons use published project descriptions and December 2026
press reports for Skydive.

| Tool | When to consider it |
|---|---|
| OpenAI Skydive | Reported live screen video, mouse takeover and highlights on supported Macs. Drive reads discrete accessibility snapshots and optionally shares window images with Claude or Codex. |
| [NVIDIA NOCA](https://github.com/NVIDIA/NOCA) | A research toolkit that drives a separate machine with a planner, an executor and an assessor. Leel's second look before "done" borrows the assessor idea and nothing else. |
| [Peekaboo](https://github.com/openclaw/Peekaboo) | CLI, menu-bar app and MCP tools for Mac automation, including numbered screen annotations and background clicks. Like Peekaboo, Leel needs fresh element references when a view changes. |
| [localdive](https://github.com/EschatiaLabs/localdive) | Designed for local inference on macOS, Linux and Windows. Leel targets Mac apps, and hosted models receive app text. |
| [open-computer-use](https://github.com/iFurySt/open-computer-use) | Cross-platform MCP service for agents. Leel combines its own task loop with a coding terminal, memory and phone approvals. |

## Direct commands for every agent

Install Leel and grant the two permissions via
`leel hands grant`. Choose **Ask first** in Leel. In **Defaults → Mac app**, enter an
exact app name, e.g. Safari. Bring your target window forward. Clear
the setting to disable targeting. Use the Mac or a Full access phone to say or type
a command starting with **Mac,**.

| Example | Effect |
|---|---|
| Mac, show grid | Map up to 20 named controls to cells A1 through C3, starting at the top left |
| Mac, click Search at C1 | Choose a unique Search button in the top right cell |
| Mac, list controls | Names of available text fields, links and buttons |
| Mac, click Search | One uniquely named button or link |
| Mac, type Dublin into the City field | Insert text at the cursor in one named field |
| Mac, search for Dublin | Insert text into Search, then click Search after a confirmed insertion and approval |
| Mac, read the status label | Read one matching static accessibility label, if available |
| Mac, scroll down | Send a page scroll to the target app |
| Mac, open the find bar | Send Command-F |
| Mac, next tab | Send Control-Tab to apps that support it |
| Mac, zoom in | Send Command-= |
| Mac, stop | Cancel remaining steps. Already delivered input cannot be undone. A pending approval can also be denied. |

**Look only** allows read commands. Clicks and insertions require approval
even with **Automatic**. Direct scroll and shortcut commands follow the selected level.
Window identity is checked again after approval. A refused or unconfirmed
insertion ends a sequence. Leel never automatically repeats an uncertain click.
If a fresh view reveals new controls, Leel reports how many appeared. That alone
does not prove a business operation succeeded. The name of the target app and
the visible text matter. Check both before approving. Avoid password fields.

## Optional language translation

Select Codex or OpenCode explicitly in Defaults. For **Mac, plan** requests only,
Leel sends the instruction to that CLI in a temporary folder. It omits the
accessibility tree, screenshots, conversation history and Leel memory. Provider
and CLI settings can still affect how the request is processed. Codex runs
read-only with an ephemeral thread. OpenCode uses pure mode and a deny-all tool
permission configuration. Use a model ID listed by OpenCode, including a compatible
local server if you have one. Only a response matching the command grammar can
proceed, and each planned action asks for approval.

This is a limited command translator. It cannot navigate a novel workflow by
watching a live screen. Canvas content, hidden fields, custom controls and apps
without good accessibility labels can require a different workflow.

## Full Claude Code integration


Leel's voice session can work in your real Mac apps with a **cursor of its own**.
It clicks, types, scrolls, drags and picks menu items in the background.
Some actions can bring a window forward. Check the target before you approve.

The engine is [Cua Driver](https://github.com/trycua/cua) (MIT). It reads each
app's accessibility tree, so it clicks "the Send button" rather than guessing
at pixels. Leel's installer sets it up when you ask for it
(the default install):

- It pins a driver version (`leel hands status` shows it).
- It requests that Cua Driver turn telemetry off. Check with `cua-driver telemetry status`.
- It skips automatic agent connections. Drive calls the driver through Leel.
  Claude Code can also use the native integration below.

## Permissions, once

Cua Driver is a signed app, so macOS remembers its two switches, and they
survive updates:

    leel hands grant     # opens a short guide: Accessibility, then Screen Recording

Once hands are on, Leel opens this guide by itself on the first launch that needs it. After that,
**Health** says if anything is off. Because Cua Driver can see the screen, Leel
doesn't need Screen Recording for itself: the phone's screen view captures
through Cua Driver when Leel has no permission of its own.

The Leel app is built on your machine, byte-identical on every install, so its
own microphone grant also sticks.

## How much it may do

Hands start **off** on a fresh install. Turn them on with `leel hands ask` (or
the switch in the window), then open a new voice session: a session started
while hands were off has no cursor tools at all.

| Level | Native Claude tools |
|---|---|
| `off` *(fresh install default)* | Nothing. The voice session gets no hands tools, every hands call is refused, and Leel never asks Cua Driver for a screenshot. |
| `watch` (Look only) | Look (screenshots, the accessibility tree) and point. Nothing is clicked or typed. Looking still shows the model whatever is on your screen. |
| `ask` (Ask first) | Every action is put to you first ("Can I click "Send" in Mail?"). It runs only on a yes. |
| `free` (Automatic) | Ordinary actions can proceed without asking. Risky ones still need approval. |

An install from before `off` existed, which never picked a level, keeps `ask`,
the level it was already running on. A level you picked is never changed by an
upgrade.

Some actions are asked about **at every level that can act**:

- sending, posting, buying, paying, deleting;
- anything mentioning a password;
- force-quitting apps, running scripts, downloads, the clipboard.

You can set the level in three places:

- the **Mac access** switch in the window;
- the switch on a phone paired with **Full access**;
- the command line: `leel hands off|watch|ask|free`.

You can answer a question in three ways, and the first answer wins:

- tap **yes** or **no** in the window or on a paired phone.
- say "yes" or "no" at the Mac or on a call.
- stay silent. Two minutes without an answer counts as **no**.

In the window or on a Full access phone, **yes · 10 min** stops questions
for ordinary actions for ten minutes.
Risky ones are still asked.

## How the native Claude integration is enforced

The level is not a line in a prompt that the model could ignore. Leel starts its
voice session with two things:

- the Cua Driver tools (`--mcp-config`, as `mcp__hands__*`);
- a Claude Code `PreToolUse` hook, `python -m leel.voice.hands gate`, that runs
  before every one of those tools and before every Bash command.

The hook works like this:

- **Its refusals are final.** A hook's deny holds even in `bypassPermissions`.
- **Ask first waits for approval.** It holds the action until you answer, through Leel's
  window, phone or voice.
- **It catches workarounds.** It refuses Bash commands that call the
  `cua-driver` CLI directly, so the level can't be bypassed that way.
- **It fails closed.** If the gate itself can't run (a broken install, a missing
  module), the hands tools are refused rather than allowed.

### How the grid works

Leel divides the chosen window into nine equal cells. The centre of each
accessible control determines its cell. A1 is top left and C3 is bottom right.
A dash means geometry was unavailable. A cell can contain several controls.
If two controls still match, Leel stops. A cell alone cannot trigger input.

While transcribing Mac speech with Hands enabled and a target set, Leel can
read that window's accessibility tree without a screenshot. It keeps a
description for at most 1.8 seconds of reuse. The app checks the window on
lookup and fetches fresh controls for clicks and typing after confirmation.
The Cua connection closes after 45 idle seconds. This optimization covers
direct Mac commands. Speech recognition and provider turns have separate costs.
