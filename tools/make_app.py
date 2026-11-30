#!/usr/bin/env python3
"""
make_app.py — build the macOS .app from a checkout.

    python3 tools/make_app.py                # build to ./dist/Leel.app
    python3 tools/make_app.py --install      # and put it in ~/Applications

THE LOGIC MOVED. It is `leel/voice/appbundle.py` now, and this is a thin
wrapper over it. The reason is the installer: on somebody else's machine there
is no repository to run a tool out of, only a `leel` that pip has just
installed — so the code that turns that into a Dock icon has to be reachable
as `leel app`. Keeping a second copy here would be a second copy to drift.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leel.voice import appbundle                                  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="make_app.py",
        description="wrap the installed `leel` in a double-clickable macOS app")
    parser.add_argument("--out", default="dist", help="where to build")
    parser.add_argument("--python", default=sys.executable,
                        help="the interpreter that has `leel` installed")
    parser.add_argument("--install", action="store_true",
                        help="also put it in ~/Applications")
    args = parser.parse_args(argv)

    if sys.platform != "darwin":
        print("This builds a macOS bundle; nothing to do here.", file=sys.stderr)
        return 1

    check = subprocess.run([args.python, "-c", "import leel"], capture_output=True)
    if check.returncode != 0:
        print(f"{args.python} cannot import `leel`.\n"
              f'  pip install "leel[voice]"\n'
              f"or pass --python /path/to/the/right/python", file=sys.stderr)
        return 1

    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    if args.install:
        dest = appbundle.install(out=out, python=args.python)
        print(f"installed {dest}")
    else:
        print(f"built {appbundle.build(out, args.python)}")

    print("\nAd-hoc signed, so permissions are asked once and remembered.\n"
          "Built here rather than downloaded, so it is not quarantined and\n"
          "Gatekeeper never assesses it: no right-click dance, no notarising.\n"
          f"Logs: ~/Library/Logs/{appbundle.APP_NAME}.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
