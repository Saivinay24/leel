# Relay: a chat model writes it, your Mac runs it

To control a Mac app, use [Drive](HANDS.md). It sends accessible app text
to the chosen model and checks proposed actions through Hands. For code
and files, use `leel relay`. Its sandbox, command approvals and undo apply
only to relay. Drive cannot undo a click.

```bash
leel relay "a script that renames photos by the date they were taken" --dir ~/photos-tool
leel relay "make the tests pass" --check "python3 -m pytest -q"
```

It sends the task, applies the files that come back, runs the commands in a
sandbox, and returns the errors until the work is done. With `--check`, "done"
from the model counts only if that command passes.

## Where the answers come from

| `--via` | What it uses | State |
|---|---|---|
| `opencode` (default) | A free OpenCode model, no account. The provider sets a usage limit | Run live 2026-12-22: fixed a failing test in 2 rounds |
| `codex` | Your ChatGPT sign-in, through Codex. Plan limits apply. If the default model is refused, pass `--model` | Run live 2026-12-22 on `gpt-6-luna`: same task, 4 rounds |
| `chatgpt` | ChatGPT's website, in the Chrome you are already signed in to | Run live 2026-12-30: two small tested programs, 2 rounds each, about 15 s |
| `gemini` | Gemini's website, the same way | Run live 2026-12-30: one small tested program, 2 rounds |
| `deepseek`, `copilot`, `mistral`, `grok` | Those websites, the same way | Not yet run on the live sites |
| `web` | Each chat site you are signed in to, in turn. When one hits its limit or wants a sign-in, the next takes over with the task and the latest answers | Run live 2026-12-30 with ChatGPT first: a todo app with 11 unit tests, 2 rounds. The hand-over between sites is tested against stand-in pages only |

No source is unlimited. When one reports a limit, relay stops and says so.

## Chat sites in your own Chrome

**The terms of these sites forbid automating them and your account could be
suspended.** The web bridge is opt-in. There is no automatic fallback to it.
Connecting the extension does not select it for Drive. Choose it separately
under Free if you want to send app text through the bridge. The live results
above concern coding runs only. Drive tests use a scripted source.

```bash
leel relay connect                 # once
leel relay accounts                # which sites are signed in, and where to sign in
leel relay "..." --via chatgpt     # one site
leel relay "..." --via web         # all of them, in turn
leel relay "..." --via web --sites gemini,chatgpt
```

The sites are ChatGPT, Gemini, DeepSeek, Copilot, Le Chat and Grok. You sign
in to each one yourself, in Chrome, the way you normally do. That is the
sign-in Leel uses. There is no second one, and Leel never sees a password.
`accounts` opens each site's page in a small window, looks for a message box,
and closes it. In the Leel window the same list is under **Free**, with a
button that opens each site for you to sign in.

`connect` adds a small extension to Chrome (three clicks, it lists them) and
stays set up after restarts. Run it again after updating Leel: if the
extension in Chrome is older it says so. Each run opens its own chat window
and closes it at the end. On ChatGPT that is a temporary chat, so your history
stays clean. On the other sites the conversation stays in your history. If a
run has to stop, it leaves the window open for you to look at.

The extension can only reach the six sites, acts only in windows it opened,
and does not read cookies or passwords. It closes a notice that only wants
reading, such as ChatGPT's note about temporary chats. It leaves anything
that asks for a decision. It talks to Leel through Chrome's native
messaging, so no network port is opened. `leel relay disconnect` undoes it.

Leel does not hide that it is automated, and stops at CAPTCHAs. A limit on
one site is not worked around on that site: with `--via web` the task moves
to the next site you chose, and with one site it stops and says so.

## A small model as helper

If answers ignore the format, `--helper MODEL` has a small OpenCode model
(free, or local through Ollama) rewrite them into it. It is told to copy the
code, not change it. It sees the answer, so a hosted helper is one more
company that does.

## What it can touch

- **Files:** only the project folder. `.git`, `.env`, keys and similar files
  are refused, for reading too.
- **Commands (macOS):** can write only in the project folder, package caches
  and a temporary folder. They cannot read the rest of your home folder, apart
  from installed toolchains. No internet unless you pass `--net`. They can
  reach servers on your own machine.
- **Commands (Linux):** there is no sandbox yet, so you approve each one.
- `--ask` has you approve each command on a Mac as well.
- `leel relay undo` puts back the files the last run wrote. It does not cover
  what its commands changed, so start from a clean git state.

The file list, the files the model asks for, and command output go to the
source you chose. The last conversation is saved on your machine, and its path
is printed at the end. Read the code before you use it for anything real.
