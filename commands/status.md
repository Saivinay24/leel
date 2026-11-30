---
description: Leel status - last consolidation pass, pending captures, failures, memory switch, vault path
allowed-tools: Bash(python3:*)
disable-model-invocation: true
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/plugin/run.py" cli status`

Show the Leel status above to the user exactly as printed, in a code block. If it has FAIL or WARN lines, repeat the fix command each one gives. Do not run anything else.
