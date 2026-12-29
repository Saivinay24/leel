# Leel with Claude Code in ten minutes

For Mac control, use the [Drive guide](HANDS.md).
For Codex or OpenCode, see the [agent guide](../README.md#choose-your-agent).
For browser access, see [phone pairing](PHONE.md).

Leel is a memory for Claude Code. It reads how you work, keeps what it learns as
plain markdown files on your Mac, and hands the relevant part to every new
session, so you stop re-explaining yourself. It also comes with a window: one
real Claude Code terminal, and beside it a voice you hold space to talk to.

## Install (about five minutes)

You need a Mac, git, and Claude Code. The installer finds a Python 3.10 or newer
and tells you exactly what to run if there is none.

```bash
git clone https://github.com/Saivinay24/leel && cd leel && ./install.sh
```

Once the repository is public, the same thing without a clone:

```bash
curl -fsSL https://raw.githubusercontent.com/Saivinay24/leel/main/install.sh | sh
```

What it does, all inside your home folder and without sudo: a private Python
environment in `~/Library/Application Support/Leel`, the app in
`~/Applications/Leel.app`, a `leel` command in `~/.local/bin`, and the Claude
Code plugin `leel@leel` (through `claude plugin`, never by editing your
settings). It asks before downloading the voice files (365 MB). Speech
recognition adds about 480 MB on first use. You can skip both and type. It ends with `leel doctor` and prints
the next steps, the update command and the uninstall.

If it says `~/.local/bin` is not on your PATH, run the one line it prints.

## The first ten minutes

1. **Let it learn from what you already did** (asks you nothing, a few minutes).
   Open Leel (Cmd Space, type Leel). Choose Claude, then open Setup.
   Tick the sessions you want it to learn from and press the one button. Or,
   from a terminal:

   ```bash
   leel backfill --apply
   leel consolidate
   ```

   `backfill` reads the Claude Code sessions already on this Mac.
   `consolidate` distils them into facts, using your own Claude Code (`claude -p`).

2. **Answer the ten questions** (about twenty minutes, optional but worth it):

   ```bash
   leel onboard --template ~/leel-answers.md
   # edit the file, then:
   leel onboard ~/leel-answers.md --apply
   ```

3. **Use Claude Code as usual.** Open a new `claude` session in any project.
   Your identity loads at the start, and each prompt gets a short block of
   relevant memory, or nothing when nothing is relevant. `/leel:status` shows
   what it is doing, `/leel:why` explains the last prompt.

4. **Work in the window**: it shows the folder you are in, one Claude Code
   terminal and the voice beside it. Change folder offers that folder's
   earlier sessions. macOS asks for the microphone the first time you hold
   space, and for Screen Recording or Accessibility only if you turn those
   features on.

If anything looks wrong, `leel doctor` lists every check with the command that
fixes it.

## Update

```bash
cd leel && git pull && ./install.sh
```

Running the installer again is the upgrade. It replaces the app and the package
and refreshes the plugin; your memory is left alone. Restart open `claude`
sessions afterwards.

## Uninstall

Use the uninstall commands printed by the installer. For a default install,
remove the Claude plugin only if you installed it, then remove Leel's files.

```bash
claude plugin uninstall leel@leel
claude plugin marketplace remove leel
rm -rf -- "$HOME/Library/Application Support/Leel/venv" "$HOME/Library/Application Support/Leel/install-receipt" ~/Applications/Leel.app ~/.local/bin/leel ~/Library/Logs/Leel.log
```

That keeps your memory. To delete it as well (cannot be undone):

```bash
rm -rf ~/.leel ~/.leel-voice
```

## Where your data lives

| What | Where |
|---|---|
| Your memory (the vault: markdown notes, in a git repo) | `~/.leel/vault` |
| Background pass logs and status | `~/.leel/passes/` |
| Window settings, voice settings, speech models | `~/.leel-voice/` |
| The app's log | `~/Library/Logs/Leel.log` |

`leel vault` shows the vault in use; `leel vault <path>` selects another
folder. It leaves your existing files in place.

## Privacy

The vault is stored on your Mac in plain text. Your agent can send prompts
and recalled notes to its provider. Drive can also send app text.

Consolidation sends session text to your extractor, normally `claude -p`.
Set `LEEL_EXTRACTOR_CMD` to a local model for local extraction. Read
[Security and privacy](../SECURITY.md) before importing sessions.
