# Take Leel with you

## Pair from the Mac

1. Install cloudflared on your Mac with `brew install cloudflared`. Keep Leel open and the Mac awake.
2. Open **Phone → Show the phone code**. A temporary Cloudflare HTTPS address can take a minute to become reachable.
3. Scan the one-time QR code within ten minutes. Check that the four characters match on both screens. Choose **Approvals only** for individual Hands decisions. Keep the phone page open. It can show proposed text. **Full access** also enables chat, screen and terminal commands. QR grants expire 12 hours after scanning.
4. With Full access, in your phone browser, ask “What project is open?” for a local answer. Then send a follow-up for your agent. Keep the same project and voice agent selected.
5. For [Drive](HANDS.md), use Full access and choose **Look only** on your Mac. Open one Calculator window. Send “Drive: find the 7 button in Calculator”. Accessible app text goes to the chosen provider. Switch to **Ask first** to approve input. Send “Drive: stop” to interrupt the dashboard task.
6. For direct commands, set the Mac app in Defaults. Try “Mac, list controls”.

**Disconnect.** Remove the phone in the Phone tab to revoke its device key. Stop link closes the temporary tunnel and clears QR grants. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) are for testing. Cloudflare terminates HTTPS. Use `leel phone off` for all phone access. Closing a link cannot undo work already started. Pair again after the address changes.

The temporary link is public and passes through Cloudflare. Keep the QR private. Calls work over the same link: Leel first tries a direct path between the phone and the Mac, and when there is none, as on most mobile data, it carries the call through the link instead. Then the call's audio passes through Cloudflare, like your messages do.

## Optional private link and Telegram

The phone app alone is one command: `leel phone go`. It turns phone access on, publishes the app over Tailscale, and prints the login link as a QR code (and puts it on the clipboard). Scan it, add the page to the home screen, done. The QR code needs `qrencode` (`brew install qrencode`); without it you get the link alone. If Tailscale is missing, signed out, or Serve is switched off for your tailnet, `go` says which and leaves phone access as it was. If it had to turn phone access on, restart Leel so it listens on the phone port. The numbered steps below are only for the Telegram bot.

Phone access is **off** on a fresh install: no bot runs, the fixed phone port is not taken, and anything arriving through the tunnel gets a 403. Steps 2 or 4 below are what turn it on. Threats and mitigations: SECURITY.md.

1. In Telegram, message @BotFather, `/newbot`. Use a NEW bot just for Leel.
2. `leel phone setup` (token asked hidden, stored in the Keychain), open the pairing link, press Start.
3. Restart Leel on the Mac.
4. For the phone app: Tailscale on Mac and phone (same account), then `leel phone tunnel`.
5. Send `/app` to the bot for the one-tap login link. Add it to the home screen.

## Calls and watching the screen (built 2026-11-14)
- **Call** in the phone app is a live call to the Mac: no phone network, no paid voice API. The first choice is a direct WebRTC connection (`leel/voice/call.py`). Your speech goes to Silero VAD, then whisper, then the clone; the answer comes back through Kokoro sentence by sentence. The phone's echo cancellation is what makes hands-free work; talk over it and it stops (barge-in). A direct call is encrypted end to end by WebRTC (DTLS-SRTP), and has no STUN/TURN, so nobody else learns it happened.
- **Away from home.** If no direct path opens within about three seconds, or a direct call loses its network, the call goes through the link the page came from (`leel/voice/call_link.py`). The phone says so. Replies start a little later than on Wi-Fi. If the signal drops, the phone tries to rejoin the same call for up to 20 seconds. If you leave Wi-Fi while Leel is answering, that answer may only appear in the chat. It uses about 1 MB a minute up while the microphone is on, and up to 1.5 MB a minute down while Leel speaks. Over a Cloudflare link the audio passes through Cloudflare; over Tailscale it stays in your tailnet.
- **Screen** (the monitor button, or on a call) shows the Mac's screen, view-only, twice a second while open, with a ring where the mouse is. Needs Screen Recording permission for Leel once.
- Every local endpoint now refuses cross-site requests (Origin check), so a website open on the Mac cannot drive Leel.
- Limits: keep the phone app open during a call (iOS stops the mic for background pages). The AI ringing YOU needs a native app: next step, Android first.
- First time: Tailscale Serve must be switched on for the tailnet once; `leel phone tunnel` prints the link if it is not.

## Desk: what is due, on the phone
Optional. Point Leel at a folder holding a `desk.py` (`LEEL_DESK=/path`, or `"desk": "/path"` in the dashboard config) and the phone app shows a desk button with a count of what is pressing. Tapping it opens your board; Done, Checked and Drop are written to your own ledger. Leel does not own that ledger: the contract is four functions (`sync`, `board`, `resolve`, `append_event`), described in `leel/voice/desk.py`. No desk set means no button and a 404. The routes sit behind the same phone login and same-origin check as everything else.

The path may start with `~`; a path that is not absolute is taken from your home folder. A `desk.py` is your own script, so Leel keeps it at arm's length: it runs on two threads of its own with a time limit (`LEEL_DESK_TIMEOUT`, in seconds, default 8), and a `desk.py` that hangs, raises, calls `sys.exit()` or returns something that is not a ledger costs you the desk button and an error on the desk page, never the phone app.

`leel phone off` blocks everything at once and logs out phone sessions; `leel phone forget` removes it all.

## Design limits
- Leel gets its **own** Telegram bot: a bot token can only be long-polled by one process, so do not reuse a bot another tool already polls.
- The optional Telegram and Tailscale path does not require a paid calling API.
- Claude voice sessions default to bypassPermissions, so phone access is remote control of the Mac. Auth is mandatory.
