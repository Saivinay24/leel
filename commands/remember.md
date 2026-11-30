---
description: Leel remember - write something down now; recallable from the next prompt, provisional until consolidated
argument-hint: <what to remember>
allowed-tools: Bash(python3:*)
disable-model-invocation: true
---

Save this text to Leel, verbatim:

$ARGUMENTS

If the text above is empty, ask the user what to remember and stop. Otherwise run exactly one Bash command, with the text passed on stdin through a quoted heredoc so the shell interprets none of its characters:

```
python3 "${CLAUDE_PLUGIN_ROOT}/plugin/run.py" cli remember <<'LEEL_REMEMBER_EOF'
<the text, verbatim>
LEEL_REMEMBER_EOF
```

Then reply with the one line the command printed. Do not run anything else.
