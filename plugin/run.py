"""Claude Code plugin launcher: ``python3 run.py hook|mcp``.

The plugin manifest points every hook and the MCP server here. This file only
puts the plugin root (the directory holding the ``leel`` package) first on
sys.path, so the copy Claude Code installed is the one that runs, with nothing
pip-installed and no PYTHONPATH shell syntax that would not survive Windows.

Anything that stops the package from importing at all (a Python older than the
package supports, a damaged install) exits 0 with nothing on stdout: a memory
layer that cannot load is a missing feature, not a broken session.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from leel.plugin import run
except Exception as exc:  # noqa: BLE001
    sys.stderr.write("leel plugin: could not load the leel package (%s)\n" % exc)
    sys.exit(0)

sys.exit(run(sys.argv[1:]))
