"""Exercise the installer without downloads or a real home directory."""
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"


def test_help_works_from_stdin(tmp_path):
    result = subprocess.run(["sh", "-s", "--", "--help"], input=SCRIPT.read_text(),
                            cwd=tmp_path, text=True, capture_output=True, check=True)
    assert "--no-hands" in result.stdout
    assert "LEEL_SRC" in result.stdout


def test_installer_never_runs_a_global_python_repair():
    assert "Install\\ Certificates.command" not in SCRIPT.read_text()


@pytest.mark.parametrize("minor", [None, 9, 12])
def test_python_preflight_and_download_failure(tmp_path, minor):
    # Hide the host's fallback interpreters and expose only these tools.
    script = SCRIPT.read_text().replace("/opt/homebrew/", "/nonexistent/").replace(
        "/usr/local/", "/nonexistent/").replace("/Library/Frameworks/", "/nonexistent/")
    for name in ("grep", "mkdir"):
        (tmp_path / name).symlink_to(shutil.which(name))

    def command(path, body):
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    command(tmp_path / "uname", "echo Darwin")
    prefix = tmp_path / "Library/Application Support/Leel"
    if minor:
        command(tmp_path / "python3", f"echo {minor}")
    if minor == 12:
        python = prefix / "venv/bin/python"
        python.parent.mkdir(parents=True)
        command(python, 'test "$1" = -c')
    result = subprocess.run(["/bin/sh"], input=script, text=True, capture_output=True,
                            cwd=tmp_path, env={"LEEL_SRC": ".", "HOME": str(tmp_path), "PATH": str(tmp_path)})
    assert result.returncode == 1
    if minor == 12:
        assert "internet connection" in result.stderr
    else:
        assert "Leel needs Python 3.10 or newer" in result.stdout
        assert not prefix.exists()


def test_uninstall_only_names_leel_files(tmp_path):
    # A custom prefix can contain unrelated files. A command pasted from the
    # installer must also preserve literal shell characters in a path.
    home = tmp_path / "home with $special"
    prefix = home / "shared"
    script = SCRIPT.read_text().split("# ---- 13. what next")[1]
    env = dict(HOME=str(home), PY=sys.executable, PREFIX=str(prefix),
               VENV=str(prefix / "venv"), APP_DIR=str(home / "Applications"),
               APP_NAME="Leel", BIN_DIR=str(home / ".local/bin"), MODE="curl",
               PLUGIN_OK="0", ON_PATH="1", MODELS_OK="0", HANDS="0")
    result = subprocess.run(["/bin/sh"], input="say() { echo \"$*\"; }\n" +
                            script.split("\n", 1)[1], env=env, text=True,
                            capture_output=True, check=True)
    commands = [s.strip() for s in result.stdout.splitlines() if "rm -rf" in s]
    assert len(commands) == 2
    assert str(prefix) not in shlex.split(commands[0])
    assert str(prefix / "venv") in shlex.split(commands[0])
    assert shlex.quote(str(home / ".leel")) in commands[1]


def test_guide_does_not_remove_shared_install_directory():
    guide = (SCRIPT.parent / "docs/FRIEND.md").read_text()
    for line in guide.splitlines():
        if line.startswith("rm -rf "):
            assert "~/Library/Application Support/Leel" not in shlex.split(line)
