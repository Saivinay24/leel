"""One command in front of every subsystem: ``leel <cmd>``.

Dispatch is a table rather than an argparse tree on purpose. Every subcommand
owns its own parser and its own `--help`, and the table imports the module only
when that command is actually run — so `leel recall` does not pay for importing
the dashboard, and `leel voice` is the only path that needs aiohttp installed.
That is what lets the voice half be an optional extra rather than a dependency
everybody carries.
"""
from __future__ import annotations

import sys

# command -> "module" or "module:function"
COMMANDS = {
    "backfill": "leel.backfill",
    "capture": "leel.capture",
    "check-extractor": "leel.consolidate:main_check_extractor",
    "consolidate": "leel.consolidate",
    "do": "leel.voice.act",
    "doctor": "leel.voice.cli:main_doctor",
    "hook": "leel.hooks",
    "index": "leel.indexer",
    "init": "leel.agents",
    "init-hooks": "leel.hooks:main_init",
    "lint": "leel.lint",
    "maintain": "leel.maintain",
    "app": "leel.voice.app_cli",
    "autopass": "leel.autopass",
    "mcp": "leel.mcp",
    "memory": "leel.switch",
    "models": "leel.voice.models_cli",
    "onboard": "leel.onboard",
    "phone": "leel.voice.phone_cli",
    "drive": "leel.voice.drive",
    "hands": "leel.voice.hands",
    "recall": "leel.recall",
    "relay": "leel.relay.cli",
    "remember": "leel.status:main_remember",
    "status": "leel.status",
    "tokens": "leel.tokens",
    "vault": "leel.vault_cmd",
    "verify": "leel.verify",
    "voice": "leel.voice.cli",
    "why": "leel.status:main_why",
    "setup-gui": "leel.gui.wizard",
}

# Commands that live in the optional half. Naming them lets a missing extra
# produce one clear sentence instead of a traceback about aiohttp, which tells
# the user nothing about what they should install.
NEEDS_VOICE = {"voice", "doctor"}

USAGE = """usage: leel <command> [args]

start here
  backfill      seed the vault from coding sessions you have already had
                 (asks you nothing -- start here)
  onboard       build a vault from an answered interview
  init          wire the vault into every coding agent you have: Claude Code
                 (hooks), Codex and Gemini CLI (MCP)
  models        download the speech models (365 MB, once) -- without them
                 the microphone opens and holding space does nothing
  voice         open the dashboard -- one window, live sessions, hold space
                 to talk
  app           put a Leel icon in your Applications folder (macOS)
  doctor        what is wired, what is broken, and the command that fixes it
  vault         which vault this machine uses, and how to point it elsewhere

day to day
  drive         inspect or act in one open Mac app (leel drive --help)
  do            hands: open apps, music, volume, mail drafts, look at the
                 screen and point at things on it (macOS; never sends)
  hands         the clone's own cursor: click, type, scroll in real apps in
                 the background, at a level you set (watch / ask / free)
  phone         talk to Leel from your phone: Telegram text and voice notes,
                 and a phone app with calls (leel phone setup)
  relay         describe a program; a chat model writes it, it runs here in
                 a sandbox, and errors go back until it works
  memory        turn the clone on or off. `off` is a plain agent: nothing
                 injected, nothing recorded
  status        the memory loop at a glance: last pass, pending, failures
  remember      write something down now; recallable from the next prompt
  why           why the last prompt did or did not get a recall block
  recall        query the vault
  consolidate   run the sleep pass: extract, gate, write, commit
  autopass      the background pass a session start runs when one is due
                 (run it now, or set its interval: leel autopass every 2h)
  lint          check a draft against how you actually write
  tokens        measure what the live path costs against your own vault

plumbing
  hook          live-path handler (SessionStart, UserPromptSubmit, Stop)
  mcp           serve the vault over MCP on stdio, for agents without hooks
  capture       ingest a session transcript (stop-hook entry point)
  index         rebuild index.json from the markdown
  maintain      link repair, dedup, key drift, reinforcement, proposals
  verify        run the numbered checks
  check-extractor  preflight: does LEEL_EXTRACTOR_CMD actually run?
  init-hooks    just Claude Code's settings.json (what `init claude` calls)
  setup-gui     optional pywebview wizard over onboard + init-hooks

  LEEL_DIR overrides the vault location for one shell; `leel vault <path>`
  sets it for this machine, including for the app in your Dock, which
  inherits no environment at all.
"""


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    command = sys.argv[1]
    if command not in COMMANDS:
        print(f"unknown command: {command}\n\n{USAGE}", file=sys.stderr)
        return 2
    target, _, func = COMMANDS[command].partition(":")
    try:
        module = __import__(target, fromlist=["main"])
    except ImportError as e:
        if command in NEEDS_VOICE:
            print(f"`leel {command}` needs the voice extra, which is not "
                  f"installed:\n\n    pip install \"leel[voice]\"\n\n({e})",
                  file=sys.stderr)
            return 2
        raise
    return getattr(module, func or "main")(sys.argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main())
