"""Deprecated alias: ``python -m mem.voice.hands gate`` runs ``leel.voice.hands``.

A real file, not an import alias, because ``python -m`` needs source to run.
A hands session started before the rename still has this command as its
PreToolUse gate; it must keep answering, or the gate fails closed.
"""
from __future__ import annotations

import sys

if __name__ == "__main__":
    from leel.voice.hands import main
    sys.exit(main())
else:
    import importlib
    sys.modules[__name__] = importlib.import_module("leel.voice.hands")
