"""relay: get code out of a chat model, run it here, send back what happened.

    protocol.py    what the model is told to write, and the parser for it
    workspace.py   the one folder it may touch, and the sandbox it runs in
    sources.py     where answers come from: a free agent, Codex, a web chat
    chrome.py      ChatGPT in your own Chrome, through extension/
    cli.py         the loop, and `leel relay`

Standard library only, like the rest of the engine.
"""
