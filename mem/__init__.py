"""Deprecated alias: this project is now called Leel (package ``leel``).

Kept so an install made before the rename keeps working unchanged: hooks wired
as ``python3 -m mem hook``, an MCP server launched as ``-m mem mcp``, an app
bundle that runs ``-m mem voice``, the hands gate ``-m mem.voice.hands gate``,
and any script that does ``import mem`` or ``from mem.recall import ...``.

``import mem`` gives you the ``leel`` package's public names, and any
``mem.<module>`` import resolves to the very same module object as
``leel.<module>`` (one copy in memory, so state and monkeypatches are shared).
New code should import ``leel``.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys

try:
    import leel as _leel
except ImportError:
    # An editable install made before the rename maps only the name `mem` to
    # this directory, so `leel`, its sibling, is not importable through it.
    # The two always ship side by side; look beside this package.
    import os as _os
    sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    import leel as _leel
from leel import *  # noqa: F401,F403
from leel import __version__  # noqa: F401

DEPRECATION = "note: `mem` is now `leel`; this old name still works, but use `leel` from now on."


class _LeelAlias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Resolve ``mem.<x>`` to the already-importable ``leel.<x>``.

    First on sys.meta_path, so no other finder (an old editable install of
    the pre-rename package, say) can hand out a stale ``mem.<x>``. The few
    real shim files in this directory, which ``python -m`` needs as actual
    source, are skipped here and found the normal way.
    """

    REAL = {"mem.__main__", "mem.voice", "mem.voice.hands"}

    def find_spec(self, name, path=None, target=None):
        if not name.startswith("mem.") or name in self.REAL:
            return None
        real = "leel" + name[3:]
        try:
            if importlib.util.find_spec(real) is None:
                return None
        except (ImportError, ValueError):
            return None
        return importlib.util.spec_from_loader(name, self)

    def create_module(self, spec):
        return importlib.import_module("leel" + spec.name[3:])

    def exec_module(self, module):
        pass


if not any(isinstance(f, _LeelAlias) for f in sys.meta_path):
    sys.meta_path.insert(0, _LeelAlias())

__path__ = list(__path__)  # noqa: F821 (a package, so mem.voice.hands is found)
__all__ = [n for n in dir(_leel) if not n.startswith("_")]
