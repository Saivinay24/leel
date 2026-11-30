# Hands: the clone's own cursor

Leel's voice session can work in your real Mac apps with a **cursor of its own**.
It clicks, types, scrolls, drags and picks menu items in the background. Your
mouse doesn't move and the app you're using stays in front, so you can keep
working while it does.

The engine is [Cua Driver](https://github.com/trycua/cua) (MIT). It reads each
app's accessibility tree, so it clicks "the Send button" rather than guessing
at pixels. Leel's installer sets it up for you:

- It installs the version Leel is tested against (`leel hands status` shows it).
- It turns Cua Driver's telemetry off.
- It **does not** connect Cua Driver to your other agents. Only Leel's voice
  session gets these tools.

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

| Level | What the clone can do |
|---|---|
| `off` *(fresh install default)* | Nothing. The voice session gets no hands tools, every hands call is refused, and Leel never asks Cua Driver for a screenshot. |
| `watch` | Look (screenshots, the accessibility tree) and point. Nothing is clicked or typed. Looking still shows the model whatever is on your screen. |
| `ask` | Every action is put to you first ("Can I click "Send" in Mail?"). It runs only on a yes. |
| `free` | It acts without asking. |

An install from before `off` existed, which never picked a level, keeps `ask`,
the level it was already running on. A level you picked is never changed by an
upgrade.

Some actions are asked about **at every level that can act**:

- sending, posting, buying, paying, deleting;
- anything mentioning a password;
- force-quitting apps, running scripts, downloads, the clipboard.

You can set the level in three places:

- the **hands** switch in the window;
- the switch on the phone;
- the command line: `leel hands off|watch|ask|free`.

You can answer a question in three ways, and the first answer wins:

- tap **yes**, **no** or **yes · 10 min** on the window or the phone;
- just say "yes" or "no", at the Mac or on a call;
- stay silent: nobody answering for two minutes counts as **no**.

**yes · 10 min** stops the questions for ordinary actions for ten minutes.
Risky ones are still asked.

## How it is enforced

The level is not a line in a prompt that the model could ignore. Leel starts its
voice session with two things:

- the Cua Driver tools (`--mcp-config`, as `mcp__hands__*`);
- a Claude Code `PreToolUse` hook, `python -m leel.voice.hands gate`, that runs
  before every one of those tools and before every Bash command.

The hook works like this:

- **Its refusals are final.** A hook's deny holds even in `bypassPermissions`.
- **On Ask, it waits.** It holds the action until you answer, through Leel's
  window, phone or voice.
- **It catches workarounds.** It refuses Bash commands that call the
  `cua-driver` CLI directly, so the level can't be bypassed that way.
- **It fails closed.** If the gate itself can't run (a broken install, a missing
  module), the hands tools are refused rather than allowed.
