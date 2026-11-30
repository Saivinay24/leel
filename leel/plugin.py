"""What a Claude Code plugin install runs.

``leel init-hooks`` writes three hooks into one project's settings.json and
assumes the package is importable from wherever the user put it. A plugin is a
different deal: Claude Code copies the repository into its own plugin cache and
runs our commands from there, in every project, with nothing pip-installed. This
module is the seam between the two, and it does exactly three jobs.

1. **Pick the vault the way the package already does, minus one default.**
   Explicit ``LEEL_DIR`` wins, then the machine's saved choice (``leel vault``),
   then ``~/.leel/vault``. The one thing that must NOT happen is the source
   checkout default: the plugin cache contains ``pyproject.toml`` and
   ``examples/``, so ``config.IS_SOURCE_CHECKOUT`` is true there and the vault
   would land inside a directory Claude Code deletes on the next plugin update.
   Resolving the vault here and exporting it as ``LEEL_DIR`` closes that hole
   without teaching ``config.py`` about plugins.

2. **Never break the session.** Hook stdout on exit 0 is context; a non-zero
   exit or a traceback is an error the user sees on every message. Whatever
   goes wrong (a broken vault, an unreadable transcript, an interpreter too old
   to import the package), the hook path prints nothing and exits 0.

3. **Dispatch** ``hook``, ``mcp`` and ``cli`` (the slash commands) to the
   modules that already implement them.
   No behaviour is duplicated here; ``init-hooks`` and the plugin run the very
   same handlers.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .config import STATE_HOME, saved_vault, set_env

PLUGIN_DEFAULT_VAULT = STATE_HOME / "vault"
COMMANDS = ("hook", "mcp", "cli")


def resolve_vault(environ: dict | None = None) -> Path:
    """Most explicit wins: ``LEEL_DIR`` (or the pre-rename ``LEEL_DIR``), then
    the saved choice, then ~/.leel/vault (~/.leel/vault on an older install)."""
    from .config import env
    chosen = env("DIR", environ=environ)
    if chosen:
        return Path(chosen).expanduser().resolve()
    return saved_vault() or PLUGIN_DEFAULT_VAULT


def _hook(argv: list[str]) -> int:
    try:
        from . import hooks
        hooks.main(argv)
    except BaseException as exc:                         # noqa: BLE001
        # SystemExit from argparse included: a malformed hook command is our
        # bug, and the user's conversation should not pay for it.
        print(f"leel plugin: hook failed quietly ({type(exc).__name__}: {exc})",
              file=sys.stderr)
    return 0


def _mcp(argv: list[str]) -> int:
    from . import mcp
    return mcp.main(argv) or 0


def _cli(argv: list[str]) -> int:
    """``run.py cli <leel subcommand> ...``: what the plugin's slash commands run.

    The same table as ``python3 -m leel``, so a slash command can never do
    something the terminal command does not.
    """
    from . import __main__ as entry
    saved = sys.argv
    sys.argv = ["leel", *argv]
    try:
        return entry.main() or 0
    finally:
        sys.argv = saved


def run(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else ""
    if command not in COMMANDS:
        print(f"leel plugin: expected one of {', '.join(COMMANDS)}, got {command!r}",
              file=sys.stderr)
        # Exit 0 on the hook path is the contract; an unknown command can only
        # come from a broken manifest, and that is still not the user's problem.
        return 0
    set_env(os.environ, "DIR", str(resolve_vault()))
    if command == "cli":
        return _cli(args[1:])
    return _hook(args[1:]) if command == "hook" else _mcp(args[1:])


if __name__ == "__main__":
    sys.exit(run())
