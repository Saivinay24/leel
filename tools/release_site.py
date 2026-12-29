#!/usr/bin/env python3
"""
release_site.py — turn the repo into a folder you can upload.

    python3 tools/release_site.py https://yoursite.com/leel

Produces `dist/site/`, which is the entire public surface of this project:

    index.html            the page
    install.sh            the one line the page tells people to run
    leel-latest.tar.gz     what install.sh installs
    leel-0.1.0.tar.gz      the same bytes, under their real version

Upload that folder. That is the whole deployment.

WHY A STAMP AND NOT A CONFIG FILE
---------------------------------
`install.sh` is fetched by curl and piped straight into a shell. It cannot read
a config file, cannot know its own URL, and must not go looking for one -- a
script that fetches a second thing to find out where to fetch a third from is
a supply chain nobody can audit at a glance. So the address is baked in, once,
here, by a command that also builds the tarball it points at. The two can
never disagree, because nothing produces one without the other.

THE PAGE AND THE SCRIPT GET THE SAME URL for the same reason the button shows
exactly the string it copies: the command a person reads is the command they
run, and anything that makes those two different is indistinguishable from an
attack.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER = "REPLACE-WITH-YOUR-DOMAIN"


def build_sdist(out: Path) -> Path:
    """Build the source distribution with the PEP 517 backend directly.

    Not `python -m build`, which is a dependency this repo does not otherwise
    have and which is missing on plenty of machines that can perfectly well
    make a tarball.
    """
    from setuptools import build_meta

    out.mkdir(parents=True, exist_ok=True)
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        name = build_meta.build_sdist(str(out))
    finally:
        os.chdir(cwd)
    return out / name


# What the repository ships pointing at GitHub, and what a self-hosted site
# rewrites it to. The root install.sh installs `DEFAULT_SRC`; the page shows
# the raw.githubusercontent.com line. Both are re-pointed here, together.
REPO_DEFAULT_SRC = 'DEFAULT_SRC="git+https://github.com/Saivinay24/leel"'
REPO_INSTALL_URL = "https://raw.githubusercontent.com/Saivinay24/leel/main/install.sh"


def stamp(text: str, base: str, build_id: str = "") -> str:
    # Both the bare placeholder and any https:// already wrapped around it, so
    # this is idempotent and can be re-run over an already-stamped tree.
    if build_id:
        text = text.replace(REPO_DEFAULT_SRC,
                            f'DEFAULT_SRC="{base}/leel-{build_id}.tar.gz"')
    text = text.replace(REPO_INSTALL_URL, f"{base}/install.sh")
    text = text.replace(f"https://{PLACEHOLDER}", base)
    return text.replace(PLACEHOLDER, base.split("://", 1)[-1])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="release_site.py",
        description="build the uploadable site folder")
    p.add_argument("base", help="public URL the files will live at, e.g. "
                                "https://yoursite.com/mem")
    p.add_argument("--out", default=str(ROOT / "dist" / "site"))
    args = p.parse_args(argv)

    base = args.base.rstrip("/")
    if not base.startswith(("http://", "https://")):
        print("The address needs a scheme: https://yoursite.com/mem",
              file=sys.stderr)
        return 2
    if base.startswith("http://"):
        # curl | sh over plain http is somebody else's shell, on your users'
        # machines, at the mercy of any network they happen to be on.
        print("Refusing to build for http://. This address is piped into a "
              "shell;\nit has to be https.", file=sys.stderr)
        return 2

    out = Path(args.out).expanduser().resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    # STAMP THE BUILD BEFORE PACKING IT.
    #
    # So "did the update actually land" is a question with an answer, instead
    # of something inferred from whether an error message reads like the old
    # wording. That inference was wrong twice.
    stamp_file = ROOT / "leel" / "_build.py"
    original = stamp_file.read_text(encoding="utf-8")
    build_id = time.strftime("%Y%m%d-%H%M%S")
    try:
        sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
        if sha:
            build_id += "-" + sha
    except OSError:
        pass
    stamp_file.write_text(
        original.replace('BUILD = "dev"', f'BUILD = "{build_id}"'),
        encoding="utf-8")
    try:
        sdist = build_sdist(out)
    finally:
        # The checkout goes back to saying "dev". A working tree that claims to
        # be a release is how you ship a stamp that means nothing.
        stamp_file.write_text(original, encoding="utf-8")
    # A UNIQUE FILENAME PER RELEASE, AND install.sh POINTS AT THAT.
    #
    # `leel-latest.tar.gz` is one URL forever, which is precisely what a CDN is
    # built to cache -- and it did. A tester ran the current install.sh and got
    # a tarball several releases old: their edge still held the previous object
    # while mine served the new one, so every check I made looked correct and
    # every install they made was stale. Three fixes "did not work" for this
    # reason alone.
    #
    # A URL that has never existed before cannot be served from cache. So the
    # installer fetches leel-<build>.tar.gz, and leel-latest.tar.gz stays only as
    # a convenience for a human poking at it by hand.
    versioned = out / f"leel-{build_id}.tar.gz"
    shutil.copy2(sdist, versioned)
    latest = out / "leel-latest.tar.gz"
    shutil.copy2(sdist, latest)

    # The build id, as a file anyone can curl. This is what makes "is the
    # installed copy current" answerable from the outside.
    (out / "BUILD").write_text(build_id + "\n", encoding="utf-8")

    for name in ("index.html", "install.sh", "doctor.sh"):
        # install.sh lives at the repository root (site/install.sh links to
        # it); reading through the link keeps one copy of the script.
        src = ROOT / "site" / name
        dest = out / name
        dest.write_text(stamp(src.read_text(encoding="utf-8"), base, build_id),
                        encoding="utf-8")
    (out / "install.sh").chmod(0o755)
    (out / "doctor.sh").chmod(0o755)

    # CHECK THE RESULT, NOT THE SUBSTITUTION.
    #
    # "the placeholder is gone" is not the property that matters -- the first
    # version of this produced https://yoursite.com/mem/MEM/install.sh, with
    # the path doubled, and passed that test cleanly. What matters is that the
    # two files now name the exact addresses the two files will be uploaded
    # to, so assert those literally.
    want = {
        "install.sh": f"{base}/{versioned.name}",
        "index.html": f"curl -fsSL {base}/install.sh | sh",
    }
    for name, expected in want.items():
        body = (out / name).read_text(encoding="utf-8")
        if PLACEHOLDER in body:
            print(f"error: {PLACEHOLDER} still in {name}", file=sys.stderr)
            return 1
        if expected not in body:
            print(f"error: {name} does not point at {expected}\n"
                  f"       (the stamp produced something else -- check the "
                  f"placeholder in site/{name})", file=sys.stderr)
            return 1

    # Old builds are worth keeping a few of -- pinning one is how you bisect a
    # regression -- but not all of them, at 428 kB each in a git repository
    # that is also somebody's portfolio.
    olds = sorted(out.parent.glob("leel-2*.tar.gz")) if out.parent != out else []
    for stale in sorted(out.glob("leel-2*.tar.gz"))[:-3]:
        stale.unlink(missing_ok=True)

    digest = hashlib.sha256(latest.read_bytes()).hexdigest()
    size = latest.stat().st_size
    assets = sorted(out.glob("*.tar.gz")) + [out / "install.sh", out / "doctor.sh"]
    (out / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(asset.read_bytes()).hexdigest()}  {asset.name}\n"
        for asset in assets), encoding="utf-8")

    print(f"\n  built {out}\n")
    for f in sorted(out.iterdir()):
        print(f"    {f.name:<24} {f.stat().st_size / 1e3:>8.0f} kB")
    print(f"\n  build         {build_id}")
    print(f"  sdist sha256  {digest}")
    print(f"  sdist size    {size / 1e3:.0f} kB")
    print(f"\n  upload the folder, then the link for your testers is:\n")
    print(f"      {base}/\n")
    print(f"  and the line that page tells them to run is:\n")
    print(f"      curl -fsSL {base}/install.sh | sh\n")
    print("  check it before you send it:\n")
    print(f"      curl -fsSL {base}/install.sh | head -20\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
