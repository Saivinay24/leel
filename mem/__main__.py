"""``python3 -m mem`` and the ``mem`` console script: forward to ``leel``.

One line on stderr says the name changed, then the exact same command runs.
Stderr, never stdout: a hook's stdout is injected into the agent's context and
an MCP server's stdout is the protocol, so the note must not touch either.
"""
from __future__ import annotations

import sys

from mem import DEPRECATION


def main() -> int:
    print(DEPRECATION, file=sys.stderr)
    from leel.__main__ import main as leel_main
    return leel_main()


if __name__ == "__main__":
    sys.exit(main())
