"""Words that must never ship, without writing them into the repo.

A denylist of the author's private names checked into the repository would
publish exactly the names it exists to keep out. So the list is built at
runtime, from three places, and the repo only carries the generic parts:

  1. this machine: the login name (whole word, 5+ characters so a short or
     common account name cannot flood the scan) and the home directory path.
  2. a local file, one term per line, `#` for comments, never committed:
       $LEEL_PRIVATE_TERMS_FILE, or ~/.leel/private-terms.txt by default.
     Put your real name, private project names, other people's names,
     internal script names. `private-terms.txt` is in .gitignore in case one
     is ever dropped into the checkout.
  3. $LEEL_PRIVATE_TERMS, a comma-separated list, for a one-off run.

On a machine with none of these (CI, a contributor's laptop) the check still
runs with the generic rules: no absolute home path that is not a placeholder.

Used by verify.py check 5 and tests/test_voice_prompt_voice.py.
"""
from __future__ import annotations

import getpass
import os
import re
from pathlib import Path

DEFAULT_FILE = Path.home() / ".leel" / "private-terms.txt"

# Example home directories that are obviously placeholders, not anybody's real
# one: "/Users/you/project" is documentation, a real first name would not be.
PLACEHOLDER_USERS = {"you", "me", "example", "name", "user", "username"}
HOME_PATH = re.compile(r"/Users/([A-Za-z0-9_.\-]+)")


GENERIC_ACCOUNTS = {"runner", "ubuntu", "admin", "administrator", "guest", "docker", "vscode",
                    "codespace", "jenkins", "circleci", "builder", "ec2-user", "gitpod"}


def terms() -> list[str]:
    out: list[str] = []
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    # A shared build machine's account is a plain word, not a person, and it
    # turns up in ordinary prose. The check is for the author's own machine.
    if len(user) >= 5 and user.lower() not in GENERIC_ACCOUNTS:
        out.append(user)
    home = str(Path.home())
    if home not in ("/", "") and home.startswith("/Users/"):
        out.append(home)
    path = Path(os.environ.get("LEEL_PRIVATE_TERMS_FILE") or DEFAULT_FILE)
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                out.append(line)
    except OSError:
        pass
    for t in os.environ.get("LEEL_PRIVATE_TERMS", "").split(","):
        if t.strip():
            out.append(t.strip())
    seen: set[str] = set()
    return [t for t in out if not (t.lower() in seen or seen.add(t.lower()))]


def pattern(term: str) -> re.Pattern[str]:
    """Case-insensitive, whole-word at whichever ends are word characters, so
    `intel` does not fire on `intelligence` but `tools/release` still
    matches `tools/release.py`."""
    left = r"(?<![A-Za-z0-9_])" if re.match(r"\w", term) else ""
    right = r"(?![A-Za-z0-9_])" if re.search(r"\w$", term) else ""
    return re.compile(left + re.escape(term) + right, re.I)


def home_paths(text: str) -> list[str]:
    """Absolute macOS home paths that are not a placeholder."""
    return [m.group(0) for m in HOME_PATH.finditer(text)
            if m.group(1).lower() not in PLACEHOLDER_USERS]
