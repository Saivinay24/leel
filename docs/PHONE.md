# Phone: text, call, and control Leel from your phone

Status: built 2026-11-14, covered by tests/test_phone.py.

## Set it up
Phone access is **off** on a fresh install: no bot runs, the fixed phone port is not taken, and anything arriving through the tunnel gets a 403. Steps 2 or 4 below are what turn it on. Threats and mitigations: SECURITY.md.

1. In Telegram, message @BotFather, `/newbot`. Use a NEW bot just for Leel.
2. `leel phone setup` (token asked hidden, stored in the Keychain), open the pairing link, press Start.
3. Restart Leel on the Mac.
4. For the phone app: Tailscale on Mac and phone (same account), then `leel phone tunnel`.
5. Send `/app` to the bot for the one-tap login link. Add it to the home screen.

## Calls and watching the screen (built 2026-11-14)
- **Call** in the phone app is a live WebRTC call straight to the Mac (`leel/voice/call.py`): no phone network, no server between, no paid voice API. Your speech goes to Silero VAD, then whisper, then the clone; the answer comes back through Kokoro sentence by sentence. The phone's echo cancellation is what makes hands-free work; talk over it and it stops (barge-in). Encrypted twice: the tailnet (WireGuard) and WebRTC (DTLS-SRTP). No STUN/TURN, so nobody else learns a call happened.
- **Screen** (the monitor button, or on a call) shows the Mac's screen, view-only, twice a second while open, with a ring where the mouse is. Needs Screen Recording permission for Leel once.
- Every local endpoint now refuses cross-site requests (Origin check), so a website open on the Mac cannot drive Leel.
- Limits: keep the phone app open during a call (iOS stops the mic for background pages). The AI ringing YOU needs a native app: next step, Android first.
- First time: Tailscale Serve must be switched on for the tailnet once; `leel phone tunnel` prints the link if it is not.

`leel phone off` blocks everything at once and logs out phone sessions; `leel phone forget` removes it all.

## Design limits
- Leel gets its **own** Telegram bot: a bot token can only be long-polled by one process, so do not reuse a bot another tool already polls.
- Free only: Telegram Bot API and Tailscale. No paid calling.
- Sessions run with bypassPermissions, so phone access is remote control of the Mac. Auth is mandatory.
