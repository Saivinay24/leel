"""Where the vault lives, and nothing else.

Every module imports `vault_path()` rather than hardcoding a directory, so a test
(or a benchmark harness driving a throwaway corpus) can point the whole system at
a temp directory with one environment variable.
"""
from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------- the rename
# This product was called Mem before it was called Leel. Every environment
# variable is read as LEEL_<NAME> first and MEM_<NAME> second, so a shell, a
# launchd job or a hook written under the old name keeps working unchanged.
ENV_PREFIX = "LEEL_"
LEGACY_ENV_PREFIX = "MEM_"


def env_names(name: str) -> tuple[str, str]:
    """("LEEL_<name>", "MEM_<name>") for a bare name like "DIR"."""
    return ENV_PREFIX + name, LEGACY_ENV_PREFIX + name


def env(name: str, default: str | None = None, environ=None) -> str | None:
    """LEEL_<name>, else MEM_<name>, else `default`.

    Presence decides, not truthiness, exactly like ``os.environ.get``: a
    variable that is set to "" is set. The new name wins when both are set.
    """
    source = os.environ if environ is None else environ
    for key in env_names(name):
        if key in source:
            return source[key]
    return default


def set_env(target, name: str, value: str) -> None:
    """Set LEEL_<name> AND MEM_<name> in `target` (a dict or os.environ).

    Both, always: a child process may be this version (reads LEEL_ first) or
    an older install's hook still wired as `python3 -m mem hook` (reads only
    MEM_). Setting one would let the other side see a stale inherited value.
    """
    for key in env_names(name):
        target[key] = value


def env_pair(name: str, value: str) -> dict:
    """{"LEEL_<name>": value, "MEM_<name>": value}, for `{**os.environ, ...}`."""
    return {key: value for key in env_names(name)}


def home_dir(new: str, old: str) -> Path:
    """~/<new>, unless only the pre-rename ~/<old> exists, then ~/<old>.

    Never moves anything. An install from before the rename keeps reading and
    writing where its state already is; a fresh install gets the new name.
    """
    home = Path.home()
    fresh, legacy = home / new, home / old
    if not fresh.exists() and legacy.exists():
        return legacy
    return fresh


def voice_home() -> Path:
    """The window's machine-local state: LEEL_VOICE_HOME / MEM_VOICE_HOME,
    else ~/.leel-voice, else a pre-rename ~/.mem-voice that already exists."""
    chosen = env("VOICE_HOME")
    return Path(chosen) if chosen else home_dir(".leel-voice", ".mem-voice")


ENV_VAR, LEGACY_ENV_VAR = env_names("DIR")
# Machine-local state: the saved vault choice, pass locks, injection ledgers.
STATE_HOME = home_dir(".leel", ".mem")
# Where a chosen vault location is remembered. A GUI launch inherits nothing
# from your login shell -- double-clicking the app runs with an empty
# environment -- so LEEL_DIR in a .zshrc cannot reach it, and without somewhere
# to write the choice down the window is stuck on whatever the default is.
# Deliberately not in the vault: it is the pointer TO the vault.
SETTINGS = STATE_HOME / "config.json"
REPO_ROOT = Path(__file__).resolve().parent.parent

# True when the package is being run out of a git clone rather than out of
# site-packages. The repository is the supported way to run Leel (the
# verifier, the benchmarks and seed_persona.py all resolve `examples/` and
# `tools/` relative to REPO_ROOT), but the package still has to behave when it
# is merely installed: writing somebody's vault into site-packages, where the
# next `pip install --upgrade` silently deletes it, is not an option.
IS_SOURCE_CHECKOUT = (REPO_ROOT / "pyproject.toml").is_file() and (
    REPO_ROOT / "examples"
).is_dir()

DEFAULT_VAULT = (
    REPO_ROOT / "vault" if IS_SOURCE_CHECKOUT else STATE_HOME / "vault"
)


def saved_vault() -> Path | None:
    """The vault this machine was told to use, if it was told.

    Read with json, tolerant of anything: a broken settings file must degrade
    to the default rather than take down a hook that runs inside somebody's
    coding session.
    """
    try:
        import json
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        chosen = data.get("vault")
    except (OSError, ValueError, AttributeError):
        return None
    return Path(chosen).expanduser().resolve() if chosen else None


def set_vault(path: str | Path) -> Path:
    """Remember which vault to use, for launches that have no shell."""
    import json
    resolved = Path(path).expanduser().resolve()
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data["vault"] = str(resolved)
    SETTINGS.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return resolved


def vault_path(override: str | Path | None = None) -> Path:
    """Most explicit wins: an argument, then the environment, then what this
    machine was told to use, then the default."""
    if override:
        return Path(override).expanduser().resolve()
    chosen = env("DIR")
    if chosen:
        return Path(chosen).expanduser().resolve()
    return saved_vault() or DEFAULT_VAULT


# Folders that hold entity nodes. Order matters only for cross-type resolution,
# where the first plausible hit wins.
ENTITY_FOLDERS = [
    "people",
    "projects",
    "concepts",
    "artifacts",
    "skills",
    "goals",
    "organizations",
    "procedures",
]

# entity type -> folder. Only irregular plurals need an entry.
_IRREGULAR = {"person": "people"}


def folder_for(entity_type: str) -> str:
    return _IRREGULAR.get(entity_type, entity_type + "s")


def type_for(folder: str) -> str:
    for etype, f in _IRREGULAR.items():
        if f == folder:
            return etype
    return folder[:-1]
