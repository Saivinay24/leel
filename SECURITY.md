# Security and privacy

## Before using Drive

Hands starts off on new installations. Even in Look only (Watch), Drive can send the
task and accessible window text to your chosen provider. Ordinary labels
can expose private messages, addresses and account details. Avoid sensitive
windows. Free starts with OpenCode. ChatGPT web requires separate opt-in.
**OpenAI's terms forbid automating the site and your account could be
suspended.** See [Relay](docs/RELAY.md#chat-sites-in-your-own-chrome).

Drive treats model replies as proposals. It validates their format, checks
Hands policy and rechecks the target before acting through Cua Driver.
The provider may see installed and running app names, window titles, labels,
values, descriptions and recent actions. OpenCode runs in its usual user
environment and can store the session. Drive excludes marked secure fields
from its text view. Sensitive information may still appear in other fields.
Optional screenshots send window images to Claude or Codex. Text filtering
does not redact images. Only enable this on windows safe to share.
A local voice model setting does not make Drive local. OpenCode Drive uses
a hosted free model.

Screen text cannot grant approval or raise the level. It can still mislead
the model. App labels can misrepresent a button's real effect and the app
can change between a check and input. Use Watch to inspect and Ask to supervise.
Automatic (the `free` Hands level) permits ordinary input without prompting. Temporary trust in Ask
also permits ordinary input. Risk classification depends in part on labels
and can miss misleading ones. Turn Hands off to stop access. Stopping cannot recall delivered input. These
limits apply to Drive. Coding agents may have separate shell and file access.

## Memory

Leel asks you to write down more about yourself than most software does.
`docs/INTERVIEW.md` covers your people, your health, your emotional interior,
your money, and your hard boundaries. This file says plainly where that text
goes, what touches it, and what this project does not protect you from. Read it
before you answer the interview, not after.

## Where your data lives

Everything is plain files on your own disk, under the vault directory
(`vault/` in a clone, `~/.leel/vault` for an installed copy, or wherever
`LEEL_DIR` points). Leel runs the dashboard on your Mac. It requires no Leel account and
collects no telemetry of its own. The optional Cua Driver reports that it
sends content-free product telemetry by default. Leel requests that it be
disabled during installation. Check with `cua-driver telemetry status`. The
memory core makes one kind of network call, described below; the optional
desktop window adds a few more, all listed under "Threat model". Nothing is
encrypted at rest: your vault is exactly as protected as your filesystem is.

If you keep your vault in git, remember that git is durable in a way that
surprises people. A fact you delete in a later commit is still in the history,
and pushing that history to a remote publishes it. Keep a personal vault in a
private repository, or out of git entirely.

## What the memory extractor sends

During consolidation and onboarding, **the text being
consolidated is sent to your configured extractor.**

`consolidate.py` shells out to `LEEL_EXTRACTOR_CMD` (default `claude -p`,
the Claude Code CLI) with a prompt containing the source text. If that command
talks to a hosted model, then your session transcripts and your interview
answers are sent to that provider, under that provider's terms and retention
policy. Leel does not add a layer of its own and cannot revoke what it sent.

Consequences worth being explicit about:

- **The interview goes to the model.** Its whole premise is capturing what you
  would never type into a chat window, and `onboard --apply` then types it into
  a chat window on your behalf. That is a real trade. If a section is too
  sensitive for your provider, leave it blank; a skipped answer is a supported
  outcome, not a broken run.
- **You can keep it entirely local.** Point `LEEL_EXTRACTOR_CMD` at a local
  model and nothing leaves the machine. Any command that reads a prompt on
  stdin and prints JSON with a `"candidates"` key works. See
  `docs/HOOKS.md#extractor-configuration`.
- **You can see it first.** `onboard` without `--apply` and `consolidate
  --dry-run` write nothing, and `--fixture` runs the whole path with no model at
  all.

Capture writes a file and recall scores an index locally. An agent can send
recalled notes with its own requests.

## Threat model

Written from the code as of 2026-11-30 (`leel/voice/phone.py`, `telegram.py`,
`call.py`, `hands.py`, `hands_broker.py`, `server.py`, `act.py`,
`leel/consolidate.py`). Each part says what can go wrong, what stops it today,
what is left, and what we would do next. Fixed in this pass are marked
**(fixed 2026-11-30)**.

### Defaults on a fresh install

| Feature | Fresh install | How it is turned on |
|---|---|---|
| Phone access (Telegram, phone app, calls, screen view) | **off**: no bot runs, the fixed phone port is not taken, anything through the tunnel gets 403 | Phone → Show the phone code, `leel phone setup`, `leel phone tunnel`, `leel phone on` |
| Hands (Cua Driver cursor) | **off** **(fixed 2026-11-30)**: the voice session gets no hands tools, every hands call is refused, Leel never asks Cua Driver for a screenshot, no permission prompt on first launch | `leel hands ask` (or `watch`, `free`), or the hands switch in the window or on the phone |

An install from before the `off` level existed, which never picked a level,
keeps `ask` (the level it was running on). A level or phone setting someone
already chose is never changed by an upgrade. The decision is written to
`~/.leel-voice/hands.json` once, before the window writes anything else to
`~/.leel-voice`.

### 1. The phone is remote control of your Mac

**What it really is.** The voice session runs with the permission mode chosen
in Defaults, and the shipped default is `bypassPermissions`. A message from
the phone becomes a prompt in that session. The phone app's control socket can
also do everything the desktop window can: open panes, dispatch work, type
into a terminal (`/pty`), change Defaults (including the permission mode),
change the hands level, commit and push. **Anyone who gets through phone
auth has a shell on your Mac as you.** Everything below is about who can get
through.

**Threat: a stranger finds the bot.**
Mitigation: only paired Telegram user ids are answered (`phone.is_allowed`),
by `from.id`, never by chat id; group chats are ignored entirely; strangers
get no reply at all, so the bot does not confirm it exists. Pairing needs a
6-digit code printed on the Mac (`leel phone pair`), valid 10 minutes, single
use, compared in constant time. **(fixed 2026-11-30)** A code is cancelled
after 5 wrong guesses (`PAIR_MAX_FAILS`); before this, a code was protected
only by its 10 minute lifetime.
Residual: a stranger can cancel your pending code by guessing wrong five
times (annoyance, not entry). Rerun `leel phone pair`.

**Threat: someone reaches the phone app URL.**
Leel listens on loopback. The optional Cloudflare quick tunnel exposes a public
HTTPS address while running. Cloudflare terminates TLS. Treat it as a trusted
relay. A one-use code expires after ten minutes. The Mac must approve the new
device before it can use the app. Its device cookie is Secure, HttpOnly and
SameSite=Lax, valid for up to 12 hours from the scan. The Mac stores a hash of the key.
Compare the four characters before granting access. Pending requests expire after
ten minutes. Approvals only exposes pending Hands descriptions, including proposed
text, and accepts single decisions. Full access includes the terminal and screen.
Pairing controls are restricted to local control sockets. When device access
is revoked, control and terminal sockets recheck on input and once a second
while idle. This does not cancel running jobs or guarantee an active call ends.

The older web token login is blocked on the Cloudflare Quick Tunnel. It remains available on the private route.
Protect that token like a password. It uses a separate Secure, HttpOnly,
SameSite=Strict cookie. Use `leel phone off` to rotate it and revoke devices.
The alternative Tailscale Serve path is restricted to your tailnet.

Residual: the remote check depends on Tailscale Serve forwarding the tailnet
Host and adding forwarding headers. That was read from Tailscale's behavior,
not tested against a live tailnet in this pass. Any other device signed into
your tailnet can reach the login page (not past it).
Recommendation: restrict the Leel port with a Tailscale ACL to your own phone;
check `Tailscale-User-Login` against an allowlist in `_remote_auth`.

**Threat: a stolen or borrowed unlocked phone.**
What it can do: everything above, through Telegram (if the Telegram app is
open) or the phone app (if its cookie is still valid). The `/app` command puts
the phone link, token included, into the Telegram chat history.
Mitigation: the kill switch. `leel phone off` at the Mac, or `/lock` from any
paired phone, sets access off and rotates the web token, which logs every
phone app session out. **(fixed 2026-11-30)** It also cancels a pairing code
still waiting to be used; before this, a code issued just before `/lock` could
turn access back on from Telegram, contradicting "until you turn it on at the
Mac". `leel phone forget` removes the bot token, every pairing, the link and the
tunnel.
Residual: the phone's own lock screen is the real first line. Until you run the
kill switch, a stolen phone is a shell.
Recommendation: a short idle timeout on the phone cookie; a confirmation on the
Mac for permission-mode and hands-level changes that arrive from the phone.

**Threat: the Telegram bot token leaks.**
What it can do: run the bot as you, which means reading messages your phone
sends to it (yes, including prompts), sending you messages as the bot
(phishing), and stealing updates so Leel stops seeing them. It cannot send a
message as your Telegram account, so it cannot pass the allowlist.
Mitigation: the token is stored in the macOS Keychain (`mem-telegram`), asked
with `getpass` so it is not in shell history, passed to `security` as an
argument without a shell, and scrubbed from every log line and reply
(`telegram.scrub`). `LEEL_TELEGRAM_TOKEN` overrides it on machines without a
Keychain; then it is as safe as your environment.
Residual: Telegram bot chats are not end to end encrypted. Telegram can read
every prompt and answer that goes through the bot.
Recommendation: use the phone app (tailnet only) for anything sensitive;
revoke a leaked token with @BotFather `/revoke`, then `leel phone setup`.

**Threat: eavesdropping on calls and the phone app.**
Mitigation: the phone app is HTTPS over WireGuard (the tailnet). Calls are
WebRTC with DTLS-SRTP on top, with no STUN or TURN servers configured
(`iceServers=[]`), so no third party learns a call happened. The call's data
channel accepts only `mute`, `stop` and `hangup`. When there is no direct path
(most mobile data), the call uses the same HTTPS link and device key as the page
(`/phone/call/ws`). A dropped call can be rejoined for 20 seconds, only by the same
phone. Removing the phone or stopping the link ends either kind of call.
Residual: with the temporary Cloudflare link, call audio on that fallback passes
through Cloudflare, which ends the encryption at its edge and could read it, as it
could your messages. Use Tailscale to keep every call inside your own network.

### 2. Hands: the clone's own cursor

**Threat: the model does something in your apps you did not want.**
For native Claude Code tools, the level (`off`, `watch`, `ask`, `free`, in
`~/.leel-voice/hands.json`) is enforced by a Claude Code `PreToolUse` hook
(`python -m leel.voice.hands gate`) on every `mcp__hands__*` tool and every
Bash call, not by the prompt. A hook's deny holds even under
`bypassPermissions`. The hook fails closed for hands tools (if the gate cannot
run, the shell prints a deny). `off` also means the tools are never attached
to the session. On `ask`, nobody answering within 120 seconds is a no.

**The always-ask list.** These are put to you at every level that can act,
including `free`, and the "yes for 10 minutes" trust window never covers them:

- tools: `kill_app`, `run_script`, `browser_download`,
  `browser_set_input_files`, `clipboard_read`, `clipboard_write`, `set_config`,
  `install_extension`, `replay_trajectory`, `install_ffmpeg`;
- any action whose arguments mention send, submit, pay, payment, buy,
  purchase, order, checkout, delete, remove, trash, erase, wipe, transfer,
  password, passcode, passphrase, post, publish, tweet, sign in, log in,
  unsubscribe or empty;
- Cmd+Return (a send in most mail and chat apps) and Cmd+Delete;
- a `run_steps` batch takes the level of its riskiest step.

**Threat: watch is not private.** `watch` lets the model screenshot the
screen and read the accessibility tree of any app, which can include messages,
documents and passwords shown on screen. That text goes to the model provider
with the session. This is why fresh installs start at `off`, not `watch`.

**Residual (important): the hands level is not a sandbox for the session.**
It bounds the Cua Driver tools and blocks calling the `cua-driver` CLI from
Bash. It does not bound Bash itself. A voice session in `bypassPermissions`
can still run `osascript`, `screencapture` or `leel do look` (a screenshot
through Leel's own Screen Recording grant) whatever the hands level says. The
prompt tells it not to route around a refusal; that is a request, not a wall.
Recommendation: run the voice session in `acceptEdits` or `default` mode
(Defaults, or `leel voice --safe`) if you want the level to mean "it cannot see
my screen"; longer term, gate `leel do look` and `screencapture` on the hands
level in the same hook.

**Threat: approvals from the wrong place.** `/hands/ask` (where the gate asks
for a yes) refuses remote requests and, like every local endpoint, needs the
launch token (section 3), so only processes that can read your
`~/.leel-voice/local-token` can raise a question. Answers come from the window, a paired phone, or your voice. A full-access phone
can also set the level to `free`; see section 1 for what a phone already is.

### 3. Local HTTP and websocket endpoints

The window serves `/`, `/phone*`, `/hands/ask`, `/ws` (the control socket) and
`/pty/<pane>` (raw terminal input and output) on 127.0.0.1, on a random port
or the fixed phone port.

**Threat: a website you have open drives Leel.** Browsers let any page open a
websocket to 127.0.0.1 or POST to it; websockets are not covered by CORS.
Mitigation: the `_same_origin` middleware refuses any request whose `Origin`
is `null` or does not match the Host (or the forwarded host). Browsers always
send `Origin` on websocket handshakes and cross-site POSTs, and a page cannot
forge it. DNS rebinding (an attacker's name pointed at 127.0.0.1) arrives with
a non-loopback Host, so it is treated as remote and needs the phone token.
Residual: requests without `Origin` pass this check. They still need the
launch token below. **(fixed 2026-11-30)** A cross-site `<img>` could make the
window take a screenshot (`/phone/screen.jpg`); it now gets 403, because the
window's cookie is `SameSite=Strict` and is not sent on a request another site
starts.

**Threat: another program or user on the same Mac.** **(fixed 2026-11-30)**
Loopback is reachable by every process on the Mac, including ones run by
other user accounts, and a local program can send no `Origin` or a forged one,
so the Origin check above does not stop it. Without more, it could open `/ws`
or `/pty` and type into a session running with `bypassPermissions`.
Mitigation: a per-launch secret (`leel/voice/localauth.py`). Each `leel voice`
makes a fresh token (`secrets.token_urlsafe(32)`) and keeps it in memory.
Every request that is not phone traffic (see "remote" in section 1) must
carry it, on every HTTP path, the static files, and the `/ws` and `/pty`
websocket upgrades; anything else gets 403. It is compared in constant time.
It is handed out two ways only:

- **The window.** Its first URL carries `?t=<token>`. The server swaps that for
  a cookie (`mem_local_<port>`, `HttpOnly`, `SameSite=Strict`, no expiry, so it
  ends with the window) and sends the page on to the same address without the
  token, so it is not left in the address bar or the history. The desktop
  window gets this URL inside the process. `leel voice --browser` prints it to
  the terminal you ran it from. When there is no desktop window and no
  terminal (a Dock launch without pywebview), the log gets the address without
  the token, and the browser is opened through `osascript` on stdin so the
  token never appears in a process's arguments.
- **This Mac's own tools.** `~/.leel-voice/local-token` holds the port and the
  token, mode 0600, written atomically at launch and removed at exit (only if
  a later window has not replaced it). The hands gate reads it and sends the
  token in the `X-Leel-Token` header; with no token for the window's port it
  refuses the action without asking.

The phone and the desktop tokens never stand in for each other. A remote
request is judged only on the phone token, a local one only on the launch
token. A local program that adds a forwarding header to look remote is moved
to the phone check, which it then has to pass (and with phone access off,
every remote request is a 403).

Remaining limits, stated plainly:

- **A process running as you can still get in.** It can read the 0600 token
  file, or the browser's or window's cookie store. That is by design: such a
  process can already run any command as you, so the token does not try to
  stop it. The token keeps out other user accounts and anything that can reach
  the port but not your files.
- **Root can get in.** Root can read every file and every process's memory.
- **`--browser` puts the token in your terminal** (scrollback, and anything
  that records the terminal), and the cookie lives in that browser's cookie
  store for as long as the browser session does.
- **Browsers do not scope cookies by port.** The window cookie for
  `127.0.0.1` is also sent to any other server on `127.0.0.1` that the same
  browser visits, so a local server you open in that browser could collect it
  while this launch is running. The desktop window keeps its own cookie store,
  so this applies to `--browser` mode.
- **Phone traffic is told apart by the Host and forwarding headers that
  Tailscale Serve sends** (section 1). If those ever arrived looking local,
  phone requests would now be refused (they lack the launch token) rather than
  let through, so this fails closed.
- A token file left by a crash holds a token that died with that launch, and
  is replaced on the next one.

### 4. What leaves the machine

| Flow | When | Where it goes |
|---|---|---|
| Consolidation and onboarding | `leel consolidate`, scheduled passes, `onboard --apply` | `LEEL_EXTRACTOR_CMD` (default `claude -p`). The prompt holds the source text (session transcripts, interview answers) plus a catalog of existing note names, aliases and fact keys. See "What leaves your machine" above. |
| The sessions themselves | always, while you use an agent | your agent's own provider, as usual. Recall injects vault notes into the prompt, so recalled memory travels with it. Hands screenshots and accessibility text do too. |
| Telegram | phone access on, bot set up | `api.telegram.org`: your prompts, the answers, voice notes, session screens sent by `/screen`. Not end to end encrypted. |
| Cloudflare | Phone → Show the phone code | Temporary public HTTPS tunnel. Cloudflare can see relayed HTTP traffic, including phone messages and voice notes. |
| Tailscale | `leel phone tunnel` | your tailnet. Coordination goes through Tailscale; traffic is WireGuard between your devices. |
| Model downloads | Setup, first speech use, `leel models --fetch` | GitHub and Hugging Face (Silero VAD, smart-turn, Kokoro, whisper). The host sees your download request and IP address. |
| ElevenLabs TTS | only if you select it and set `ELEVENLABS_API_KEY` | `api.elevenlabs.io`: the text being spoken. |

Speech recognition (whisper) and the default voice (Kokoro) run on the Mac.
Direct calls carry no third party; calls through the Cloudflare link pass through
Cloudflare. Recall and capture never call a model.
Recommendation: a local `LEEL_EXTRACTOR_CMD` keeps consolidation entirely on the
machine.

### 5. The vault

**Threat: someone reads it.** The vault is plaintext markdown, not encrypted.
Anyone or anything with read access to your home directory can read it,
including backups and sync tools.

**Threat: it gets published.** If the vault is a git repository, consolidation
commits to it (`git add vault`, `git commit`). Leel never pushes the vault and
never adds a remote. The window's git panel can push the repo you are looking
at when you press push. Deleted facts stay in git history, and superseded facts
are kept on purpose, so pushing the history publishes everything ever written.
Recommendation: keep the vault in a private repository or none; scan for
secrets before any push; never add a public remote to a vault.

**Threat: it is used to inject instructions.** Notes are injected into the
agent's context. See "The vault is a trust boundary you own" below.

## Known weaknesses

These are real and currently unfixed. They are listed rather than quietly
carried.

- **`LEEL_EXTRACTOR_INPUT=argv` puts the prompt in the process list.** By
  default the prompt goes to the extractor on stdin, which other users cannot
  see. If you opt into `argv` mode for an extractor that cannot read stdin, the
  prompt becomes a command-line argument, and process arguments are readable
  by other users on the same machine (`ps aux`). On a shared or multi-user
  host, another local user could then read whatever is being consolidated,
  including interview answers. Prefer stdin; use `argv` only on a single-user
  machine.
- **`LEEL_EXTRACTOR_CMD` is executed.** It is split with `shlex.split` and
  run without a shell, so it is not a shell-injection vector, but it is by
  design a command this project will run for you. Do not point it at anything
  you would not run yourself, and be aware that anything able to set that
  variable in your environment can choose what code runs during consolidation.
- **No concurrency control.** Two consolidation passes over one vault at the
  same time can interleave writes. Run one at a time.
- **The vault is a trust boundary you own.** Facts in the vault are injected
  into your agent's context by the `UserPromptSubmit` hook. Anything that can
  write markdown into your vault directory can therefore put text in front of
  your agent. The gates (REJECT, GROUND) constrain what the *extractor* can add;
  they do not police files you or another program write directly. GROUND checks
  that the quote exists and lexically supports the claim's values and entity; it
  is not a semantic verifier, so an extractor can still distort meaning with
  words that all appear near a real quote (a negation flip, for example).

## Reporting a vulnerability

Open a private security advisory through the repository's
**Security -> Report a vulnerability** tab on GitHub. Please do not open a
public issue for anything that exposes user data.

This is a personal-scale project maintained without an SLA. Expect a best-effort
response, not a guaranteed timeline.
