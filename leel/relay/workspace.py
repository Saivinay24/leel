"""The one folder a relay may touch, and how its commands are run.

The code comes from a stranger, so two walls that do not depend on what the
model says:

  files     every path is resolved (symlinks included) and must stay in the
            folder; .git and files that hold secrets are refused both ways
  commands  on macOS they run under sandbox-exec: writes only in the folder,
            package caches and a private temp folder; your home folder is
            unreadable apart from toolchains; no internet unless --net

With no sandbox (Linux, for now) every command has to be approved by a person.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..config import STATE_HOME, env

SANDBOX = "/usr/bin/sandbox-exec"
MAX_READ = 60_000
MAX_OUTPUT = 8_000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist",
             "build", ".next", "target", ".pytest_cache", ".mypy_cache"}
SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*",
           "id_ed25519*", ".netrc", ".npmrc", ".pypirc", "credentials*",
           "secrets.*")
NOT_SECRET = (".env.example", ".env.sample", ".env.template")
_SECRET_VAR = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH|COOKIE", re.I)

# Under the home folder, commands may read these and nothing else.
_TOOLCHAINS = (
    ".local/bin", ".local/lib", ".local/share/uv", ".local/share/mise",
    ".local/share/pnpm", ".nvm", ".pyenv", ".rbenv", ".asdf", ".cargo/bin",
    ".cargo/registry", ".rustup", ".bun", ".deno", ".volta", "go",
    "Library/Python", "Library/pnpm")
_CACHES = (".cache/uv", ".cache/pip", ".cache/go-build", ".npm/_cacache",
           ".npm/_logs", ".cargo/registry", "go/pkg", "Library/Caches/pip",
           "Library/Caches/go-build", "Library/Caches/pnpm")


class Refused(Exception):
    """An action that was not carried out. The text goes back to the model."""


def state_dir() -> Path:
    chosen = env("STATE_DIR")
    return (Path(chosen) if chosen else STATE_HOME) / "relay"


def is_secret(name: str) -> bool:
    low = name.lower()
    return (not any(fnmatch.fnmatch(low, p) for p in NOT_SECRET)
            and any(fnmatch.fnmatch(low, p) for p in SECRETS))


def clip(text: str, limit: int = MAX_OUTPUT) -> str:
    """Keep both ends: the command's start, and the error at its finish."""
    if len(text) <= limit:
        return text
    half = limit // 2
    return (f"{text[:half]}\n[... {len(text) - 2 * half} characters left out "
            f"...]\n{text[-half:]}")


def has_sandbox() -> bool:
    return sys.platform == "darwin" and os.access(SANDBOX, os.X_OK)


class Workspace:
    def __init__(self, root: str | Path, net: bool = False, timeout: int = 180):
        self.root = Path(root).expanduser().resolve()
        home = Path.home().resolve()
        if not self.root.is_dir():
            raise SystemExit(f"not a folder: {self.root}")
        if self.root == home or self.root in home.parents:
            raise SystemExit("relay needs a project folder, not your whole home "
                             "folder. Pass one with --dir.")
        self.net, self.timeout = net, timeout
        self.run_dir: Path | None = None
        self.saved: dict[str, str | None] = {}

    # ------------------------------------------------------------- files

    def resolve(self, rel: str) -> Path:
        rel = rel.strip().strip("`")
        path = (self.root / rel).resolve()
        if path == self.root or self.root not in path.parents:
            raise Refused(f"{rel}: outside the project folder")
        parts = [p.lower() for p in path.relative_to(self.root).parts]
        if ".git" in parts:
            raise Refused(f"{rel}: .git is off limits")
        if any(is_secret(p) for p in parts):
            raise Refused(f"{rel}: looks like it holds secrets, off limits")
        return path

    def read(self, rel: str) -> str:
        path = self.resolve(rel)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise Refused(f"{rel}: not a text file") from None
        except OSError as e:
            raise Refused(f"{rel}: {e.strerror}") from None
        return clip(text, MAX_READ)

    def write(self, rel: str, body: str) -> str:
        path = self.resolve(rel)
        existed = path.exists()
        self._save(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        except OSError as e:
            raise Refused(f"{rel}: {e.strerror}") from None
        return "replaced" if existed else "created"

    def edit(self, rel: str, find: str, replace: str) -> None:
        path = self.resolve(rel)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise Refused(f"{rel}: cannot be read, so it cannot be edited") from None
        n = text.count(find)
        if n == 0 and not text.endswith("\n") and text.endswith(find[:-1]):
            text, n = text + "\n", 1      # last line of a file with no newline
        if n != 1:
            raise Refused(f"{rel}: the FIND text occurs {n} times, it must "
                          "occur exactly once")
        self.write(rel, text.replace(find, replace))

    def tree(self, limit: int = 300) -> str:
        names = []
        try:
            p = subprocess.run(
                ["git", "ls-files", "-co", "--exclude-standard"], cwd=self.root,
                capture_output=True, text=True, timeout=20)
            if p.returncode == 0:
                names = p.stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
        if not names:
            for base, dirs, files in os.walk(self.root):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                names += [os.path.relpath(os.path.join(base, f), self.root)
                          for f in files]
                if len(names) > limit * 10:
                    break
        names = sorted(n for n in names
                       if not any(is_secret(p) for p in Path(n).parts))
        more = len(names) - limit
        text = "\n".join(names[:limit]) or "(empty)"
        return text + (f"\n(and {more} more)" if more > 0 else "")

    # -------------------------------------------------------------- undo

    def _save(self, path: Path) -> None:
        """Keep the original of a file before its first change in this run."""
        rel = str(path.relative_to(self.root))
        if rel in self.saved:
            return
        if self.run_dir is None:
            base = state_dir() / "runs"
            base.mkdir(parents=True, exist_ok=True)
            self.run_dir = Path(tempfile.mkdtemp(
                prefix=time.strftime("%Y%m%dT%H%M%S-"), dir=base))
        self.saved[rel] = None
        if path.exists():
            self.saved[rel] = str(len(self.saved))
            shutil.copy2(path, self.run_dir / self.saved[rel])
        (self.run_dir / "manifest.json").write_text(
            json.dumps({"root": str(self.root), "files": self.saved}))

    # ---------------------------------------------------------- commands

    def profile(self, tmp: str) -> str:
        """The sandbox rules. In this language the LAST matching rule wins."""
        home = Path.home().resolve()
        q = json.dumps

        def under(paths) -> str:
            return " ".join(f"(subpath {q(str(p))})" for p in paths)

        caches = [home / c for c in _CACHES]
        tools = [home / t for t in _TOOLCHAINS]
        rules = [
            "(version 1)", "(allow default)",
            "(deny appleevent-send)", "(deny lsopen)",
            '(deny process-exec (literal "/usr/bin/osascript") '
            '(literal "/usr/bin/open") (literal "/bin/launchctl") '
            '(literal "/usr/bin/security"))',
            "(deny file-write*)",
            f"(allow file-write* {under([self.root, tmp, *caches])} "
            '(subpath "/dev"))',
            f"(deny file-read-data (subpath {q(str(home))}))",
            f"(allow file-read-data {under([self.root, tmp, *caches, *tools])})",
            f"(deny file-write* (subpath {q(str(self.root / '.git'))}))",
            # Same names is_secret() refuses, for a command that tries `cat`.
            r'(deny file-read-data file-write* '
            r'(regex #"/\.env(\.[^/]*)?$") (regex #"\.(pem|key|p12|pfx)$") '
            r'(regex #"/(id_rsa|id_ed25519|credentials)[^/]*$") '
            r'(regex #"/\.(netrc|npmrc|pypirc)$"))',
            r'(allow file-read-data (regex #"/\.env\.(example|sample|template)$"))',
        ]
        if self.net:
            # Internet yes, local control sockets (Docker and friends) no.
            rules += ["(deny network-outbound (remote unix-socket))",
                      "(allow network-outbound "
                      '(literal "/private/var/run/mDNSResponder"))']
        else:
            rules += ["(deny network*)",
                      '(allow network* (local ip "localhost:*"))',
                      '(allow network-outbound (remote ip "localhost:*"))']
        return "\n".join(rules)

    def run(self, command: str) -> tuple[int, str]:
        """(exit code, output). 124 means it hit the time limit."""
        with tempfile.TemporaryDirectory(prefix="leel-relay-") as tmp:
            tmp = os.path.realpath(tmp)
            argv = ["/bin/sh", "-c", command]
            if has_sandbox():
                argv = [SANDBOX, "-p", self.profile(tmp), *argv]
            child_env = {k: v for k, v in os.environ.items()
                         if not _SECRET_VAR.search(k)}
            child_env.update(TMPDIR=tmp, CI="1", NO_COLOR="1",
                             PYTHONDONTWRITEBYTECODE="1")
            log = Path(tmp) / ".output"
            with log.open("wb") as fh:
                p = subprocess.Popen(argv, cwd=self.root, env=child_env,
                                     stdin=subprocess.DEVNULL, stdout=fh,
                                     stderr=subprocess.STDOUT,
                                     start_new_session=True)
                try:
                    code = p.wait(self.timeout)
                except subprocess.TimeoutExpired:
                    code = 124
                finally:
                    # The whole group: a server it left behind goes too.
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                    p.wait()
            out = log.read_text(encoding="utf-8", errors="replace")
        if code == 124:
            out += f"\n[stopped after {self.timeout} seconds]"
        return code, clip(out.strip())


def undo() -> str:
    """Put back the files the last run changed."""
    base = state_dir() / "runs"
    runs = sorted(d for d in base.glob("*") if (d / "manifest.json").is_file()) \
        if base.is_dir() else []
    if not runs:
        return "nothing to undo"
    run = runs[-1]
    data = json.loads((run / "manifest.json").read_text())
    root = Path(data["root"])
    for rel, copy in data["files"].items():
        target = root / rel
        if root not in target.resolve().parents:
            continue
        if copy is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(run / copy, target)
    (run / "manifest.json").rename(run / "undone.json")
    return (f"put back {len(data['files'])} file(s) in {root}. Files that its "
            "commands made or changed are not covered.")
