"""
agents — wire the vault into Claude Code, Codex, or Gemini CLI.

    leel init            every agent this machine actually has
    leel init claude
    leel init codex --dry-run

ONE HONEST TABLE
----------------
The three CLIs do not offer the same thing, and pretending otherwise would mean
shipping a feature that quietly works less well on two of them:

                 identity at start   recall per message      capture at end
  Claude Code    SessionStart hook   UserPromptSubmit hook   Stop hook
  Codex          AGENTS.md           `recall` MCP tool       `remember` tool
  Gemini CLI     GEMINI.md           `recall` MCP tool       `remember` tool

Leel uses lifecycle hooks for Claude Code. On Codex and Gemini the context
file asks the model to call the tools. Loading the file alone does not
load the user's identity or guarantee recall or capture.

WHAT WAS OBSERVED, AND WHAT WAS NOT
-----------------------------------
These adapters were first written from documentation alone. On 2026-11-30 they
met real CLIs (eval/CROSS_VENDOR-2026-11-30.md): codex-cli 0.147.0 round-tripped
facts with Claude Code in both directions; gemini 0.56.0 loaded the config and
connected to the server, but no model call was possible (the account's sign-in
was refused), so the Gemini row is "wired, unproven". That run found four bugs,
each fixed with a test: Gemini's real home variable is GEMINI_CLI_HOME (parent
of .gemini), `codex exec` cancels tool calls that are not annotated read-only,
models rephrase the recall query unless told not to, and Gemini silently drops
every MCP server in an untrusted folder. `verify_wiring` still reads each file
back rather than trusting the write.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import ENV_VAR, REPO_ROOT, vault_path

MARKER = "leel"
SERVER_KEY = "leel"
# What the product was called before it was Leel. An install made under the old
# name wrote these markers and this server key into the user's files; a re-run
# must find and replace them in place, never add a second copy beside them.
LEGACY_SERVER_KEY = "mem"

# Bracketed so an update can find and replace exactly its own block, leaving
# whatever else the user keeps in that file completely alone. Two sets, because
# a marker has to be a COMMENT in the file it lives in: an HTML comment in a
# markdown context file is invisible, and in a TOML config it is a syntax error
# that stops the agent reading its own settings. (Found by verify_wiring on the
# first real run, which is what that function is for.)
BLOCK_START = "<!-- leel:start -->"
BLOCK_END = "<!-- leel:end -->"
TOML_START = "# >>> leel start"
TOML_END = "# <<< leel end"
LEGACY_BLOCK = ("<!-- mem:start -->", "<!-- mem:end -->")
LEGACY_TOML = ("# >>> mem start", "# <<< mem end")


def _splice(current: str, start: str, end: str, replacement: str) -> str | None:
    """Replace the first start..end span with `replacement`, or None if absent."""
    if start in current and end in current.partition(start)[2]:
        head, _, rest = current.partition(start)
        _, _, tail = rest.partition(end)
        return head + replacement + tail
    return None

CONTEXT_INSTRUCTIONS = """\
## Your memory of this user

You have a personal memory vault for this user, served over MCP as `leel`.

- Call `identity` once at the start of a session to load who they are, how they
  think, and what they are working on now.
- Call `recall` whenever the right answer depends on *this specific user*:
  their preferences, their projects, their past decisions, their people,
  rather than on general knowledge. Pass their message as the query verbatim,
  not a rephrasing: matching is on their own words. It returns nothing when it
  holds nothing relevant, and that is a useful answer: do not invent a personal
  detail to fill the gap.
- Call `remember` when they tell you something that should outlive this
  conversation: a stated preference, a decision, a correction to something you
  had wrong. Use their own words.

This is their long-term memory, not a scratchpad for facts about the code. The
repository already records the code.
"""


def codex_home() -> Path:
    """Where Codex keeps config.toml: $CODEX_HOME, else ~/.codex (codex --help:
    "Override a configuration value that would otherwise be loaded from
    `~/.codex/config.toml`"; CODEX_HOME relocates the whole directory)."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def gemini_home() -> Path:
    """Where Gemini CLI keeps settings.json, resolved the way Gemini does.

    Gemini 0.56 computes `(process.env.GEMINI_CLI_HOME || os.homedir()) +
    "/.gemini"`. Note the variable names the PARENT of `.gemini`, not the
    directory itself. GEMINI_HOME is not a Gemini variable at all; it is kept
    only as a Leel-specific alias for the `.gemini` directory, behind the real
    one, so older scripts that set it keep working.
    """
    cli_home = os.environ.get("GEMINI_CLI_HOME")
    if cli_home:
        return Path(cli_home) / ".gemini"
    legacy = os.environ.get("GEMINI_HOME")
    if legacy:
        return Path(legacy)
    return Path.home() / ".gemini"


@dataclass(frozen=True)
class Wiring:
    agent: str
    path: Path
    changed: list[str]
    wrote: bool
    backup: Path | None
    note: str = ""


def _stamp() -> str:
    import datetime
    return datetime.datetime.now().strftime("%Y%m%dT%H%M%S")


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    dest = path.with_suffix(path.suffix + f".bak-{_stamp()}")
    dest.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def mcp_command(vault: Path) -> tuple[str, list[str], dict]:
    """How to launch the MCP server: (command, args, env).

    `sys.executable` rather than a bare "python3" on purpose. The user may well
    have installed leel into a virtualenv, and the agent that launches this
    server will not have that virtualenv activated — a bare interpreter name
    resolves to whichever Python is on the agent's PATH, which is how you get a
    server that works when you test it by hand and fails when the agent starts it.
    """
    env = {ENV_VAR: str(vault)}
    if not _installed():
        # Running out of a checkout rather than site-packages: the server needs
        # to be able to import the package it is part of.
        env["PYTHONPATH"] = str(REPO_ROOT)
    return sys.executable, ["-m", "leel", "mcp"], env


def _installed() -> bool:
    """Is `leel` importable without help from PYTHONPATH?"""
    return "site-packages" in str(Path(__file__).resolve()) or \
        not (REPO_ROOT / "pyproject.toml").is_file()


# ------------------------------------------------------------- context files

def merge_context_file(path: Path, body: str) -> tuple[str, bool]:
    """Put our block into a markdown context file, idempotently.

    Returns (new text, changed). The block is delimited by HTML comments, so a
    second run replaces our section in place instead of appending a second copy
    — and everything the user wrote around it survives untouched. Appending
    blindly is how a GEMINI.md ends up with the same paragraph six times.
    """
    block = f"{BLOCK_START}\n{body.rstrip()}\n{BLOCK_END}"
    try:
        current = path.read_text(encoding="utf-8")
    except OSError:
        current = ""

    spliced = (_splice(current, BLOCK_START, BLOCK_END, block)
               or _splice(current, *LEGACY_BLOCK, block))
    if spliced is not None:
        updated = spliced
    elif current.strip():
        updated = current.rstrip() + "\n\n" + block + "\n"
    else:
        updated = block + "\n"
    return updated, updated != current


# -------------------------------------------------------------- claude code

def wire_claude(project: Path, vault: Path, apply: bool) -> Wiring:
    """Hooks, via the existing installer. Not reimplemented — see hooks.py."""
    from .hooks import init_hooks
    result = init_hooks(project, REPO_ROOT, vault, apply=apply)
    return Wiring(agent="claude", path=result["path"], changed=result["changed"],
                  wrote=result["wrote"], backup=result["backup"],
                  note="hooks: identity, recall and capture all automatic")


# --------------------------------------------------------------------- codex

def _toml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def render_codex_block(vault: Path) -> str:
    """The `[mcp_servers.leel]` table, as text.

    Written rather than round-tripped through a TOML library on purpose:
    Python has no TOML *writer* in the standard library (`tomllib` reads only),
    and taking a dependency to emit eleven lines would break the library's
    zero-dependency promise for every user, including the ones who never touch
    Codex.
    """
    command, args, env = mcp_command(vault)
    arglist = ", ".join(f'"{_toml_escape(a)}"' for a in args)
    lines = [
        f"[mcp_servers.{SERVER_KEY}]",
        f'command = "{_toml_escape(command)}"',
        f"args = [{arglist}]",
    ]
    if env:
        lines.append(f"[mcp_servers.{SERVER_KEY}.env]")
        lines += [f'{k} = "{_toml_escape(v)}"' for k, v in env.items()]
    return "\n".join(lines)


def merge_codex_toml(current: str, block: str) -> tuple[str, bool]:
    """Add or replace our tables in a config.toml, leaving the rest alone.

    A line-level splice, not a parse-and-reserialise. Reserialising would
    silently reformat the user's file and drop their comments, which is a rude
    thing for an installer to do to a config somebody hand-maintains.
    """
    wrapped = f"{TOML_START}\n{block}\n{TOML_END}"
    spliced = (_splice(current, TOML_START, TOML_END, wrapped)
               or _splice(current, *LEGACY_TOML, wrapped))
    if spliced is not None:
        updated = spliced
    elif (f"[mcp_servers.{SERVER_KEY}]" in current
          or f"[mcp_servers.{LEGACY_SERVER_KEY}]" in current):
        # Wired by hand before, without our markers. Do not touch it: two
        # definitions of the same server is worse than one we did not write.
        return current, False
    elif current.strip():
        updated = current.rstrip() + "\n\n" + wrapped + "\n"
    else:
        updated = wrapped + "\n"
    return updated, updated != current


def wire_codex(project: Path, vault: Path, apply: bool) -> Wiring:
    path = codex_home() / "config.toml"
    try:
        current = path.read_text(encoding="utf-8")
    except OSError:
        current = ""

    updated, changed = merge_codex_toml(current, render_codex_block(vault))
    ctx_path = project / "AGENTS.md"
    ctx_text, ctx_changed = merge_context_file(ctx_path, CONTEXT_INSTRUCTIONS)

    notes = []
    if changed:
        notes.append(f"mcp_servers.{SERVER_KEY}: wired")
    elif (f"[mcp_servers.{SERVER_KEY}]" in current
          or f"[mcp_servers.{LEGACY_SERVER_KEY}]" in current) and TOML_START not in current \
            and LEGACY_TOML[0] not in current:
        notes.append(f"mcp_servers.{SERVER_KEY}: already defined by hand, left alone")
    else:
        notes.append(f"mcp_servers.{SERVER_KEY}: already wired")
    notes.append(f"AGENTS.md: {'updated' if ctx_changed else 'already current'}")

    backup = None
    if apply and changed:
        backup = _backup(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(updated, encoding="utf-8")
    if apply and ctx_changed:
        ctx_path.parent.mkdir(parents=True, exist_ok=True)
        ctx_path.write_text(ctx_text, encoding="utf-8")

    return Wiring(agent="codex", path=path, changed=notes,
                  wrote=apply and (changed or ctx_changed), backup=backup,
                  note="AGENTS.md asks the agent to call identity, recall and remember. "
                       "The agent can skip these calls.")


# -------------------------------------------------------------------- gemini

def merge_gemini_settings(settings: dict, vault: Path) -> tuple[dict, bool]:
    command, args, env = mcp_command(vault)
    entry: dict = {"command": command, "args": args}
    if env:
        entry["env"] = env
    servers = settings.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise SystemExit("mcpServers in your Gemini settings is not an object; "
                         "fix or move it before wiring")
    legacy = servers.get(LEGACY_SERVER_KEY)
    if _is_our_legacy_server(legacy):
        # Wired under the old name: same server, so move it rather than run
        # two. Only an entry that is unmistakably ours (it launches
        # `-m mem mcp`) is touched; any other "mem" server is the user's.
        del servers[LEGACY_SERVER_KEY]
    elif servers.get(SERVER_KEY) == entry:
        return settings, False
    servers[SERVER_KEY] = entry
    return settings, True


def _is_our_legacy_server(entry) -> bool:
    if not isinstance(entry, dict):
        return False
    args = [str(a) for a in entry.get("args") or []]
    return args[-3:] == ["-m", "mem", "mcp"]


def gemini_trusts(project: Path) -> bool:
    """Will Gemini CLI start MCP servers in `project`? Mirrors gemini 0.56.

    Gemini disables every MCP server, user-level ones included, in a folder it
    does not trust. The rules, read from the 0.56.0 bundle (checkPathTrust,
    isPathTrusted): GEMINI_CLI_TRUST_WORKSPACE=true trusts everything;
    `security.folderTrust.enabled: false` turns the feature off; otherwise the
    longest matching rule in trustedFolders.json decides (TRUST_PARENT applies
    to the rule's parent directory), and no match means untrusted. The IDE
    trust signal is not visible from here and is ignored.

    Read only. Trusting a folder is the user's security decision, not ours.
    """
    if os.environ.get("GEMINI_CLI_TRUST_WORKSPACE") == "true":
        return True
    home = gemini_home()
    try:
        settings = json.loads((home / "settings.json").read_text(encoding="utf-8"))
        if settings.get("security", {}).get("folderTrust", {}).get("enabled") is False:
            return True
    except (OSError, ValueError, AttributeError):
        pass
    rules_path = Path(os.environ.get("GEMINI_CLI_TRUSTED_FOLDERS_PATH")
                      or home / "trustedFolders.json")
    try:
        rules = json.loads(rules_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(rules, dict):
        return False
    where = Path(project).expanduser().resolve()
    best_len, best = -1, None
    for rule, level in rules.items():
        base = Path(rule).expanduser()
        if level == "TRUST_PARENT":
            base = base.parent
        try:
            base = base.resolve()
        except OSError:
            continue
        if (where == base or base in where.parents) and len(rule) > best_len:
            best_len, best = len(rule), level
    return best in ("TRUST_FOLDER", "TRUST_PARENT")


def wire_gemini(project: Path, vault: Path, apply: bool) -> Wiring:
    path = gemini_home() / "settings.json"
    settings: dict = {}
    if path.exists():
        try:
            settings = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path} is not valid JSON ({exc}); fix or move it first")
        if not isinstance(settings, dict):
            raise SystemExit(f"{path} is not a JSON object; fix or move it first")

    merged, changed = merge_gemini_settings(copy.deepcopy(settings), vault)
    ctx_path = project / "GEMINI.md"
    ctx_text, ctx_changed = merge_context_file(ctx_path, CONTEXT_INSTRUCTIONS)

    notes = [f"mcpServers.{SERVER_KEY}: {'wired' if changed else 'already wired'}",
             f"GEMINI.md: {'updated' if ctx_changed else 'already current'}"]
    if not gemini_trusts(project):
        # Observed live on gemini 0.56.0: in an untrusted folder it disables
        # every MCP server, so Leel would be wired and silently absent.
        notes.append(f"WARNING: Gemini treats {project} as untrusted and will "
                     f"not start any MCP server there, Leel included. Trust it "
                     f"once in interactive `gemini`, or run headless with "
                     f"--skip-trust (or GEMINI_CLI_TRUST_WORKSPACE=true).")

    backup = None
    if apply and changed:
        backup = _backup(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    if apply and ctx_changed:
        ctx_path.parent.mkdir(parents=True, exist_ok=True)
        ctx_path.write_text(ctx_text, encoding="utf-8")

    return Wiring(agent="gemini", path=path, changed=notes,
                  wrote=apply and (changed or ctx_changed), backup=backup,
                  note="GEMINI.md asks the agent to call identity, recall and remember. "
                       "The agent can skip these calls.")


# ------------------------------------------------------------------ opencode

def opencode_home() -> Path:
    """$XDG_CONFIG_HOME/opencode, else ~/.config/opencode (checked live, 1.19.6:
    `opencode mcp list` honours XDG_CONFIG_HOME)."""
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "opencode"


def merge_opencode_config(config: dict, vault: Path) -> tuple[dict, bool]:
    command, args, env = mcp_command(vault)
    entry: dict = {"type": "local", "command": [command, *args], "enabled": True}
    if env:
        entry["environment"] = env
    servers = config.setdefault("mcp", {})
    if not isinstance(servers, dict):
        raise SystemExit("`mcp` in your OpenCode config is not an object; "
                         "fix or move it before wiring")
    if servers.get(SERVER_KEY) == entry:
        return config, False
    servers[SERVER_KEY] = entry
    config.setdefault("$schema", "https://opencode.ai/config.json")
    return config, True


def wire_opencode(project: Path, vault: Path, apply: bool) -> Wiring:
    """MCP server in opencode.json, instructions in the project's AGENTS.md.

    Always the plain `opencode.json`, never the user's `opencode.jsonc`:
    OpenCode merges both (checked live), and rewriting a .jsonc would throw
    away its comments.
    """
    path = opencode_home() / "opencode.json"
    config: dict = {}
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path} is not valid JSON ({exc}); fix or move it first")
        if not isinstance(config, dict):
            raise SystemExit(f"{path} is not a JSON object; fix or move it first")
    merged, changed = merge_opencode_config(copy.deepcopy(config), vault)
    ctx_path = project / "AGENTS.md"
    ctx_text, ctx_changed = merge_context_file(ctx_path, CONTEXT_INSTRUCTIONS)
    notes = [f"mcp.{SERVER_KEY}: {'wired' if changed else 'already wired'}",
             f"AGENTS.md: {'updated' if ctx_changed else 'already current'}"]
    backup = None
    if apply and changed:
        backup = _backup(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    if apply and ctx_changed:
        ctx_path.parent.mkdir(parents=True, exist_ok=True)
        ctx_path.write_text(ctx_text, encoding="utf-8")
    return Wiring(agent="opencode", path=path, changed=notes,
                  wrote=apply and (changed or ctx_changed), backup=backup,
                  note="MCP tools: identity via AGENTS.md, recall and capture "
                       "are the model's call")


# ------------------------------------------------------------------- registry

ADAPTERS = {"claude": wire_claude, "codex": wire_codex, "gemini": wire_gemini,
            "opencode": wire_opencode}

# How to tell whether the user actually has each one. The config directory
# counts as well as the binary: somebody may have the desktop app and not the
# CLI, and wiring the vault in ahead of the CLI install is harmless and useful.
PRESENCE = {
    "claude": ("claude", Path.home() / ".claude"),
    "codex": ("codex", Path.home() / ".codex"),
    "gemini": ("gemini", Path.home() / ".gemini"),
    "opencode": ("opencode", Path.home() / ".config" / "opencode"),
}


def detect() -> list[str]:
    """Which agents this machine appears to have, in preference order."""
    found = []
    for name, (binary, home) in PRESENCE.items():
        if shutil.which(binary) or home.is_dir():
            found.append(name)
    return found


def verify_wiring(agent: str, vault: Path,
                  project: Path | None = None) -> tuple[bool, str]:
    """Read the file back and confirm the server is really declared.

    Separate from the write on purpose. `wrote: True` only says a file was
    written; this says the result parses and contains what it should. For the
    two adapters that were never exercised against a live CLI, that difference
    is the whole point.
    """
    if agent == "claude":
        from .hooks import SETTINGS_REL
        # The project that was wired, not wherever the command ran from:
        # `leel init claude --project X` used to verify ./.claude instead of X.
        path = Path(project or Path.cwd()).expanduser().resolve() / SETTINGS_REL
        try:
            from .hooks import is_our_hook
            return is_our_hook(path.read_text(encoding="utf-8")), str(path)
        except OSError:
            return False, str(path)

    if agent == "codex":
        path = codex_home() / "config.toml"
        try:
            raw = path.read_bytes()
        except OSError:
            return False, str(path)
        try:
            import tomllib
            data = tomllib.loads(raw.decode("utf-8"))
        except ValueError as e:
            return False, f"{path}: TOML no longer parses ({e})"
        except ImportError:                             # Python < 3.11
            text = raw.decode("utf-8", "replace")
            return (f"[mcp_servers.{SERVER_KEY}]" in text
                    or f"[mcp_servers.{LEGACY_SERVER_KEY}]" in text), str(path)
        servers = data.get("mcp_servers") or {}
        return (SERVER_KEY in servers or LEGACY_SERVER_KEY in servers), str(path)

    if agent == "gemini":
        path = gemini_home() / "settings.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False, str(path)
        return SERVER_KEY in (data.get("mcpServers") or {}), str(path)

    if agent == "opencode":
        path = opencode_home() / "opencode.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False, str(path)
        return SERVER_KEY in (data.get("mcp") or {}), str(path)

    return False, agent


def _mem_plugin_enabled() -> str:
    try:
        from .voice.health import _plugin_enabled
        return _plugin_enabled()
    except Exception:                                   # noqa: BLE001
        return ""


def wire(agent: str, project: Path, vault: Path, apply: bool = True) -> Wiring:
    adapter = ADAPTERS.get(agent)
    if adapter is None:
        raise SystemExit(f"unknown agent {agent!r}; pick one of "
                         f"{', '.join(sorted(ADAPTERS))}")
    return adapter(Path(project).expanduser().resolve(), vault, apply)


# ------------------------------------------------------------------------ cli

def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        prog="leel init",
        description="wire the vault into Claude Code, Codex, or Gemini CLI")
    parser.add_argument("agents", nargs="*", default=None,
                        help="claude, codex, gemini, or all "
                             "(default: whichever this machine has)")
    parser.add_argument("--project", default=".",
                        help="project directory for context files (default: cwd)")
    parser.add_argument("--vault", help=f"vault location (default: ${ENV_VAR})")
    parser.add_argument("--dry-run", action="store_true", help="print, write nothing")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    vault = vault_path(args.vault)
    project = Path(args.project).expanduser().resolve()

    wanted = args.agents or []
    if not wanted or wanted == ["auto"]:
        wanted = detect()
        if not wanted:
            print("No coding agent found on this machine (looked for claude, "
                  "codex, gemini).\nName one explicitly to wire it anyway: "
                  "leel init codex", file=sys.stderr)
            return 1
        print(f"found: {', '.join(wanted)}\n")
    elif wanted == ["all"]:
        wanted = list(ADAPTERS)

    print(f"vault: {vault}\n")
    # Auto-detect (what the window's Setup runs) leaves Claude Code to the
    # plugin when it is enabled: hooks next to it run every event twice.
    # Naming `claude` explicitly still writes them, with the warning below.
    if (not args.agents or args.agents == ["auto"]) and "claude" in wanted:
        plugin = _mem_plugin_enabled()
        if plugin:
            wanted = [a for a in wanted if a != "claude"]
            print(f"claude\n  skipped: the plugin {plugin} already wires every project "
                  f"(`leel init claude` writes project hooks anyway)\n")
            if not wanted:
                print("Done. Nothing else to wire.")
                return 0
    failed = 0
    for agent in wanted:
        result = wire(agent, project, vault, apply=not args.dry_run)
        print(f"{agent}")
        print(f"  config : {result.path}")
        for line in result.changed:
            print(f"  {line}")
        if result.backup:
            print(f"  backed up: {result.backup.name}")
        print(f"  {result.note}")
        if not args.dry_run:
            ok, where = verify_wiring(agent, vault, project=project)
            print(f"  verified: {'yes' if ok else 'NO -- check ' + where}")
            failed += 0 if ok else 1
        if agent == "claude":
            plugin = _mem_plugin_enabled()
            if plugin:
                # Wired twice means every event runs twice. The README said
                # so; nothing at the moment of doing it did.
                print(f"  WARNING: the Claude Code plugin {plugin} is already enabled "
                      f"for every project, so these hooks would run every event "
                      f"twice here. Use one: `claude plugin disable {plugin}`, or "
                      f"remove the `leel hook` (or older `mem hook`) entries from {result.path}.")
        print()

    if args.dry_run:
        print("(dry run, nothing written; drop --dry-run to apply)")
        return 0
    if failed:
        print(f"{failed} agent(s) did not verify. Nothing else was changed.",
              file=sys.stderr)
        return 1
    print("Done. Restart any running agent session to pick up the change.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
