---
description: Leel why - explain why the last prompt did or did not get a recall block
allowed-tools: Bash(python3:*)
disable-model-invocation: true
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/plugin/run.py" cli why`

Show the explanation above to the user exactly as printed, in a code block, then say in one plain sentence which gate decided it. Do not run anything else.
