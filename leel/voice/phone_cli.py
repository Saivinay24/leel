"""
leel phone: set up and control reaching Leel from your phone.

    leel phone go        everything for the phone app in one step: turn it on, publish it
                         over Tailscale, show the link as a QR code to scan
    leel phone setup     store your bot token (asked privately, kept in the Keychain)
    leel phone pair      a one-tap link that pairs your Telegram account
    leel phone tunnel    publish the phone app over Tailscale (private to your devices)
    leel phone link      the phone app's address, with its login token
    leel phone status    what is set up, who is paired, whether the app is reachable
    leel phone on|off    allow or block all phone access, right now
    leel phone forget    remove the token and every pairing

Telegram and the phone app talk to the Leel window, so Leel has to be open on
the Mac for either to answer.
"""
from __future__ import annotations

import getpass
import sys

from . import phone, tunnel


def _verify(token: str) -> tuple[bool, str]:
    from .telegram import TelegramBridge
    b = TelegramBridge(dash=None, token=token)
    try:
        me = b.call("getMe")
    except RuntimeError as e:
        return False, str(e)
    return True, me.get("username", "")


def setup(argv: list[str]) -> int:
    print("Create a bot first: in Telegram, message @BotFather, send /newbot, and copy")
    print("the token it gives you. Use a NEW bot just for Leel: a bot already used by")
    print("another assistant would stop working for it.\n")
    token = getpass.getpass("bot token (hidden): ").strip()
    if not phone.looks_like_token(token):
        print("That does not look like a bot token (it is digits, a colon, then ~35 characters).")
        return 2
    ok, who = _verify(token)
    if not ok:
        print(f"Telegram rejected it: {who}")
        return 1
    if not phone.set_token(token):
        print("Could not save it to the Keychain. Set LEEL_TELEGRAM_TOKEN instead.")
        return 1
    phone.update(bot=who, enabled=True)
    print(f"\nSaved. Your bot is @{who}.")
    return pair([])


def pair(argv: list[str]) -> int:
    cfg = phone.load()
    if not phone.get_token():
        print("No bot yet. Run: leel phone setup")
        return 1
    code = phone.new_pair_code()
    link = phone.pair_link(code)
    print("\nOn your phone, open this link and press Start (valid for 10 minutes):\n")
    print(f"    {link}" if link else f"    send /start {code} to your bot")
    print("\nThen restart Leel on the Mac if it is open, so it picks up the bot.")
    if cfg["allowed"]:
        print(f"(already paired: {', '.join(cfg['names'].get(str(u), str(u)) for u in cfg['allowed'])})")
    return 0


def status(argv: list[str]) -> int:
    cfg = phone.load()
    tok = phone.get_token()
    print(f"phone access : {'on' if cfg['enabled'] else 'off'}")
    print(f"telegram bot : {'@' + cfg['bot'] if tok and cfg['bot'] else ('token stored' if tok else 'not set up (leel phone setup)')}")
    names = [cfg["names"].get(str(u), str(u)) for u in cfg["allowed"]]
    print(f"paired       : {', '.join(names) if names else 'nobody yet (leel phone pair)'}")
    st = tunnel.status()
    url = tunnel.public_url(cfg["port"]) if st["running"] else ""
    if not st["installed"]:
        ts = "Tailscale not installed"
    elif not st["running"]:
        ts = "Tailscale installed, not connected"
    else:
        ts = url or f"connected as {st['host']}, not serving (leel phone tunnel)"
    print(f"phone app    : {ts}")
    print(f"answers on Mac: {'spoken' if cfg['speak_on_mac'] else 'quiet'}")
    return 0


def do_tunnel(argv: list[str]) -> int:
    # Publishing the phone app is asking for phone access.
    phone.update(enabled=True)
    port = phone.load()["port"]
    ok, msg = tunnel.serve(port)
    print(msg)
    if ok:
        print(f"\nOpen it on your phone (also from your bot with /app):\n\n    {msg}/phone?k={phone.web_token()}")
        print("\nYour phone needs the Tailscale app, signed into the same account.")
        print("Restart Leel on the Mac if it was already open, so it listens on the phone port.")
    return 0 if ok else 1


def go(argv: list[str]) -> int:
    """The whole phone app setup in one command. No bot, no pairing: those are
    only for Telegram. Safe to run again; it reuses what is already there."""
    import shutil
    import subprocess
    was_on = bool(phone.load()["enabled"])
    phone.update(enabled=True)
    port = phone.load()["port"]
    url = tunnel.public_url(port)
    if not url:
        ok, msg = tunnel.serve(port)
        if not ok:
            if not was_on:
                phone.update(enabled=False)     # nothing got published: leave phone access as it was
            print(msg)
            return 1
        url = msg
    full = f"{url}/phone?k={phone.web_token()}"
    qr = shutil.which("qrencode")
    if qr:
        # The link goes in on stdin, never as an argument: it holds the login
        # token, and every user on this Mac can read arguments with `ps`.
        drawn = subprocess.run([qr, "-t", "ANSIUTF8", "-m", "2"], input=full.encode(), check=False).returncode == 0
        print("Scan this with your phone's camera." if drawn else "(qrencode could not draw the code. Use the link below.)")
    else:
        print("(Install `qrencode` to get a QR code here: brew install qrencode)")
    pb = shutil.which("pbcopy")
    if pb:
        subprocess.run([pb], input=full.encode(), check=False)
        print("The link is also on your clipboard (it pastes on an iPhone signed into the same Apple ID).")
    print(f"\n    {full}\n")
    print("The phone needs the Tailscale app, signed into the same account.")
    print("Leel has to be open on this Mac to answer: leel voice")
    if not was_on:
        print("Phone access was off until now. If Leel is already open, restart it so it listens on the phone port.")
    return 0


def link(argv: list[str]) -> int:
    url = tunnel.public_url(phone.load()["port"])
    if not url:
        print("Not being served. Run: leel phone tunnel")
        return 1
    print(f"{url}/phone?k={phone.web_token()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(argv or [])
    cmd = argv[0] if argv else "status"
    rest = argv[1:]
    if cmd in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    if cmd == "go":
        return go(rest)
    if cmd == "setup":
        return setup(rest)
    if cmd == "pair":
        return pair(rest)
    if cmd == "status":
        return status(rest)
    if cmd == "tunnel":
        return do_tunnel(rest)
    if cmd == "link":
        return link(rest)
    if cmd == "on":
        phone.update(enabled=True)
        print("Phone access is on. Restart Leel so it takes the phone port.")
        return 0
    if cmd == "off":
        phone.lock()
        print("Phone access is off. Open phone app sessions are logged out.")
        return 0
    if cmd == "forget":
        phone.delete_token()
        phone.update(allowed=[], names={}, enabled=False, bot="")
        phone.rotate_web_token()
        tunnel.unserve(phone.load()["port"])
        print("Forgotten: token, pairings, and the phone app link.")
        return 0
    print(f"unknown: leel phone {cmd}\n\n{__doc__.strip()}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
