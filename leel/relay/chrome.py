"""Chat sites in the Chrome you already use, signed in the way you already are.

    leel relay  <- unix socket ->  host  <- native messaging ->  extension
    (WebChat)                      (serve)                      (worker.js)

WHY AN EXTENSION. Chrome refuses remote debugging on your everyday profile, a
second profile means a second sign-in, and copying cookies out of Chrome is
what malware does. An extension needs none of that: it runs where you are
signed in, and its manifest limits it to the chat sites in SITES.

`connect` is run once. Chrome then starts the host by itself whenever it is
open. The socket sits in a folder only you can read, and commands that relay
runs are kept away from it by the sandbox.

WHAT IT WILL NOT DO: hide that it is automated, solve a CAPTCHA, switch
accounts, or retry past a usage limit. It stops and says which it hit.
"""
from __future__ import annotations

import hashlib
import base64
import json
import os
import re
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import REPO_ROOT
from .protocol import OVER
from .sources import Stopped
from .workspace import state_dir

# A temporary chat stays out of your history and out of ChatGPT's memory.
CHATGPT = "https://chatgpt.com/?temporary-chat=true"


@dataclass(frozen=True)
class Site:
    key: str
    name: str        # what the person calls it
    maker: str       # whose terms and limits apply
    url: str         # where a new chat starts
    home: str        # where the person signs in
    tested: str      # the date a whole task last ran on the live site, or ""


# The order is the order they are tried in. Every one of these forbids
# automated use in its terms, so none is ever used without being chosen.
SITES = {s.key: s for s in (
    Site("chatgpt", "ChatGPT", "OpenAI", CHATGPT, "https://chatgpt.com/", "2026-12-30"),
    Site("gemini", "Gemini", "Google", "https://gemini.google.com/app",
         "https://gemini.google.com/", "2026-12-30"),
    Site("deepseek", "DeepSeek", "DeepSeek", "https://chat.deepseek.com/",
         "https://chat.deepseek.com/", ""),
    Site("copilot", "Copilot", "Microsoft", "https://copilot.microsoft.com/",
         "https://copilot.microsoft.com/", ""),
    Site("mistral", "Le Chat", "Mistral", "https://chat.mistral.ai/chat",
         "https://chat.mistral.ai/", ""),
    Site("grok", "Grok", "xAI", "https://grok.com/", "https://grok.com/", ""),
)}
HOST = "dev.leel.relay"
EXTENSION = Path(__file__).with_name("extension")
_LIMIT = re.compile(
    r"(reached|hit|exceeded) (your|the|our)\b.{0,40}\blimit|too many requests|"
    r"limit (resets|will reset)|unusual activity|out of (free )?(messages|credits)|"
    r"(daily|message|usage|rate) limit|try again (later|in \d+|after)|"
    r"server is busy|at capacity", re.I)


# ---------------------------------------------------------------- setting up

def extension_id(manifest: Path = EXTENSION / "manifest.json") -> str:
    """Chrome derives the id from the manifest's public key, so it is fixed."""
    key = base64.b64decode(json.loads(manifest.read_text())["key"])
    return "".join(chr(97 + int(c, 16))
                   for c in hashlib.sha256(key).hexdigest()[:32])


def chrome_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Google/Chrome"
    return Path.home() / ".config/google-chrome"


def socket_path() -> Path:
    return state_dir() / "chrome.sock"


def install(chrome: Path | None = None) -> Path:
    """Tell Chrome about the host, and put the extension somewhere that stays
    put. Returns the extension's folder."""
    base = state_dir()
    base.mkdir(parents=True, exist_ok=True)
    base.chmod(0o700)
    folder = base / "extension"
    shutil.copytree(EXTENSION, folder, dirs_exist_ok=True)

    # Chrome starts the host with next to no environment, so it is spelled out.
    launcher = base / "chrome-host"
    launcher.write_text(
        "#!/bin/sh\n"
        f"export PYTHONPATH={shlex.quote(str(REPO_ROOT))}\n"
        f"export LEEL_STATE_DIR={shlex.quote(str(base.parent))}\n"
        f"exec {shlex.quote(sys.executable)} -m leel.relay.chrome\n")
    launcher.chmod(0o700)
    hosts = (chrome or chrome_dir()) / "NativeMessagingHosts"
    hosts.mkdir(parents=True, exist_ok=True)
    (hosts / f"{HOST}.json").write_text(json.dumps({
        "name": HOST, "description": "Leel relay", "type": "stdio",
        "path": str(launcher),
        "allowed_origins": [f"chrome-extension://{extension_id()}/"]}, indent=2))
    return folder


def uninstall() -> None:
    (chrome_dir() / "NativeMessagingHosts" / f"{HOST}.json").unlink(missing_ok=True)


# ------------------------------------------------------ the host Chrome starts

def serve(stdin=None, stdout=None) -> None:
    """Pass requests from the socket to the extension, and answers back."""
    stdin, stdout = stdin or sys.stdin.buffer, stdout or sys.stdout.buffer
    path = socket_path()
    if _dial() is not None:
        return                       # another Chrome profile already has it
    path.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    path.chmod(0o600)
    server.listen()
    lock, waiting, count = threading.Lock(), {}, 0

    def client(conn: socket.socket) -> None:
        nonlocal count
        with conn, conn.makefile("rwb") as fh:
            try:
                for line in fh:
                    msg, box = json.loads(line), []
                    ready = threading.Event()
                    with lock:
                        count += 1
                        msg["id"] = count
                        waiting[count] = (ready, box)
                        data = json.dumps(msg).encode()
                        stdout.write(struct.pack("=I", len(data)) + data)
                        stdout.flush()
                    ready.wait()
                    fh.write(json.dumps(box[0]).encode() + b"\n")
                    fh.flush()
            except (OSError, ValueError):
                pass                 # that client went away

    def accept() -> None:
        while True:
            conn, _ = server.accept()
            threading.Thread(target=client, args=(conn,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    try:
        while len(head := stdin.read(4)) == 4:
            msg = json.loads(stdin.read(struct.unpack("=I", head)[0]))
            ready, box = waiting.pop(msg.get("id"), (None, None))
            if ready:
                box.append(msg), ready.set()
    finally:
        path.unlink(missing_ok=True)  # Chrome quit, or the extension was removed


# ------------------------------------------------------------- relay's end

def _dial() -> socket.socket | None:
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(str(socket_path()))
        return s
    except OSError:
        s.close()
        return None


class Bridge:
    """Requests to the extension. Waits for Chrome, which may need starting."""

    def __init__(self, wait: float = 45, launch: bool = True):
        end, sock = time.monotonic() + wait, _dial()
        if sock is None and launch and sys.platform == "darwin":
            subprocess.run(["open", "-g", "-a", "Google Chrome"],
                           capture_output=True)
        while sock is None:
            if time.monotonic() > end:
                raise Stopped("Leel's Chrome extension is not answering. Set it "
                              "up once with: leel relay connect")
            time.sleep(0.5)
            sock = _dial()
        sock.settimeout(60)
        self.sock, self.fh = sock, sock.makefile("rwb")

    def call(self, op: str, **more):
        try:
            self.fh.write(json.dumps({"op": op, **more}).encode() + b"\n")
            self.fh.flush()
            line = self.fh.readline()
        except OSError:
            line = b""
        if not line:
            raise Stopped("lost the connection to Chrome")
        got = json.loads(line)
        if "error" in got:
            raise Stopped(f"Chrome: {got['error']}")
        return got.get("result")

    def close(self) -> None:
        self.fh.close(), self.sock.close()


def is_answer(block: str) -> bool:
    """A finished answer. A copy button's label may trail the last line."""
    tail = [ln.strip() for ln in block.strip().split("\n") if ln.strip()][-3:]
    return OVER in tail


class WebChat:
    """One conversation on one chat site, in a window of its own."""

    def __init__(self, url: str = "", timeout: int = 600, quiet: float = 25,
                 bridge: Bridge | None = None, site: str = "chatgpt"):
        self.site = SITES[site]
        self.label = f"{self.site.name} in Chrome"
        self.timeout, self.quiet, self.sent = timeout, quiet, []
        self.stopped = False
        self.bridge = bridge or Bridge()
        self.tab = self.bridge.call("open", url=url or self.site.url)
        end = time.monotonic() + 40
        while True:
            state = self._state()
            self._clear()
            if state["box"] and not (state.get("signin") and site != "chatgpt"):
                break
            # A sign-in page is there at once; a slow chat page is not.
            if state.get("signin") and time.monotonic() > end - 32:
                self._stop(f"you are not signed in. Sign in at {self.site.home} "
                           "in Chrome as you normally do, then try again",
                           kind="signin")
            if time.monotonic() > end:
                self._stop(f"there is no message box. Sign in at {self.site.home} "
                           "in Chrome as you normally do, then try again",
                           kind="signin")
            time.sleep(0.5)

    def _stop(self, why: str, kind: str = ""):
        self.stopped = True          # leaves the window open, to look at
        stop = Stopped(f"{self.label}: {why}")
        stop.kind = kind
        raise stop

    def _state(self) -> dict:
        blank = {"box": False, "blocks": [], "gate": False, "text": "",
                 "signin": False, "busy": False}
        try:
            state = {**blank, **(self.bridge.call("state", tab=self.tab) or {})}
        except Stopped as e:
            if re.search(r"frame|cannot access|error page", str(e), re.I) \
                    and not self.sent:
                return blank         # still loading
            raise
        if state["gate"]:
            self._stop("it is asking whether you are human. Answer that in the "
                       "window yourself, then run this again", kind="human")
        return state

    def _clear(self) -> None:
        """Close a notice that only wants reading. An older extension cannot."""
        try:
            if self.bridge.call("clear", tab=self.tab):
                time.sleep(0.6)
        except Stopped as e:
            if not re.search(r"unknown request|frame|cannot access|error page", str(e), re.I):
                raise

    def _landed(self, mark: str) -> bool:
        """Did the site take the message? Its box is empty, or it shows the message,
        or it has started answering. An older extension cannot say, and is trusted."""
        for _ in range(16):
            state = self._state()
            if "draft" not in state or not state["draft"] or mark in state["text"] or state["busy"]:
                return True
            time.sleep(0.5)
        return False

    def _answers(self, state: dict) -> list[str]:
        """Finished blocks, minus our own messages if the page shows those."""
        ours = [" ".join(t.split()) for t in self.sent]
        return [b for b in state["blocks"] if is_answer(b)
                and not any(" ".join(b.split()) in t for t in ours)]

    def ask(self, text: str) -> str:
        mark = f"(relay message {len(self.sent) + 1})"
        text = f"{text.rstrip()}\n\n{mark}"
        before = len(self._answers(self._state()))
        self.sent.append(text)
        self._clear()
        # A site still finishing its last answer takes the text and never sends it.
        for _ in range(120):
            if not self._state()["busy"]:
                break
            time.sleep(0.5)
        if not self.bridge.call("type", tab=self.tab, text=text):
            self._clear()            # a notice can arrive a moment late
            time.sleep(1)
            if not self.bridge.call("type", tab=self.tab, text=text):
                self._stop("the message box could not be typed in. Look at the "
                           "window: something on the page may want an answer")
        for _ in range(3):
            for _ in range(60):      # the button wakes up after the text lands
                time.sleep(0.5)
                if self.bridge.call("send", tab=self.tab):
                    break
            else:
                self._stop("the message could not be sent")
            if self._landed(mark):
                break
        else:
            self._stop("the message could not be sent")

        start = changed = time.monotonic()
        last = ""
        while time.monotonic() - start < self.timeout:
            time.sleep(1)
            state = self._state()
            done = self._answers(state)
            if len(done) > before:
                return done[-1]
            if state["text"] != last or state["busy"]:
                # Still writing, or still thinking with a stop button showing.
                last, changed = state["text"], time.monotonic()
            elif time.monotonic() - changed > self.quiet:
                # Gone quiet with no finished block: a limit, or loose prose.
                tail = last.rpartition(mark)[2] if mark in last else ""
                if _LIMIT.search(tail or last[-2000:]):
                    self._stop("a usage limit was reached. Wait for it, or use "
                               "another --via", kind="limit")
                if state["signin"] and not tail.strip():
                    self._stop(f"it wants a sign-in first. Sign in at "
                               f"{self.site.home} in Chrome", kind="signin")
                if tail.strip():
                    return tail.strip()
                self._stop("no answer appeared")
        self._stop(f"no answer in {self.timeout} seconds")

    def close(self) -> None:
        try:
            if not self.stopped:
                self.bridge.call("close", tab=self.tab)
        except Stopped:
            pass
        self.bridge.close()


def check(site: str, bridge: Bridge | None = None, wait: float = 20) -> str:
    """Is this site ready to use? "ready", "sign in", "human" or "unreachable".

    It opens the site's own page in a window, looks for a message box, and
    closes the window. Nothing is typed and no cookie is read.
    """
    own = bridge is None
    try:
        bridge = bridge or Bridge(wait=5)
    except Stopped:
        return "not connected"
    tab, found = None, "unreachable"
    try:
        tab = bridge.call("open", url=SITES[site].url)
        end, steady = time.monotonic() + wait, 0
        while time.monotonic() < end:
            time.sleep(0.5)
            try:
                state = bridge.call("state", tab=tab) or {}
            except Stopped:
                continue             # still loading
            if state.get("gate"):
                found = "human"
                break
            now = ("sign in" if state.get("signin") and (site != "chatgpt" or not state.get("box"))
                   else "ready" if state.get("box") else "")
            # A page can show its box a moment before it asks for a sign-in.
            steady = steady + 1 if now and now == found else 0
            found = now or found
            if steady >= 4:
                break
    except Stopped:
        pass
    finally:
        try:
            if tab is not None:
                bridge.call("close", tab=tab)
        except Stopped:
            pass
        if own:
            bridge.close()
    return found


class WebPool:
    """Several chat sites as one source. When one stops at a limit or a
    sign-in, the next takes over with the task and what was done so far."""

    def __init__(self, sites: list[str], say=None, **options):
        self.sites = [s for s in sites if s in SITES]
        if not self.sites:
            raise Stopped("no chat site is chosen")
        self.say, self.options = say or (lambda _: None), options
        self.chat, self.history, self.skipped = None, [], []
        # Name the site that will be asked first, so the first line is as plain as the rest.
        self.label = f"{SITES[self.sites[0]].name} in Chrome"

    def _open(self) -> None:
        while self.sites:
            site = self.sites[0]
            try:
                self.chat = WebChat(site=site, **self.options)
                self.label = self.chat.label
                return
            except Stopped as e:
                self._skip(e)
        raise Stopped("no chat site could answer. " + " ".join(self.skipped))

    def _skip(self, why: Stopped) -> None:
        if getattr(why, "kind", "") not in ("limit", "signin"):
            raise why                # a check for humans, or a lost browser
        self.skipped.append(f"{why}.")
        self.say(f"  {why}")
        self.sites.pop(0)
        self.chat = None

    def ask(self, text: str) -> str:
        while True:
            fresh = self.chat is None
            if fresh:
                self._open()
            message = text
            if fresh and self.history:
                # The new site has seen none of it: the task, then the latest.
                done = "\n\n".join(f"YOU ANSWERED:\n{got}" for _, got in self.history[-3:])
                message = (f"{self.history[0][0]}\n\nYou already started this task. "
                           f"Your latest answers were:\n\n{done[-12000:]}\n\n"
                           f"Now continue from here:\n\n{text}")
            try:
                got = self.chat.ask(message)
            except Stopped as e:
                self._skip(e)
                if not self.sites:
                    raise Stopped("every chosen chat site stopped. "
                                  + " ".join(self.skipped)) from None
                continue
            self.history.append((text, got))
            return got

    def close(self) -> None:
        if self.chat is not None:
            self.chat.close()


# -------------------------------------------------------------- the commands

def connect(say) -> int:
    folder = install()
    if (sock := _dial()) is not None:
        sock.close()
        return _refresh(say)
    say(f"""One time only. In the Chrome window that opens:

  1. Turn on "Developer mode", top right
  2. Click "Load unpacked"
  3. Press Cmd Shift G, paste this folder, and choose it:

     {folder}

Leel can then use the chat sites Chrome is already signed in to. The extension
can only reach these: """ + ", ".join(s.name for s in SITES.values()) + """.
Waiting for it...""")
    if sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=str(folder), text=True)
        subprocess.run(["open", "-a", "Google Chrome", "chrome://extensions"],
                       capture_output=True)
    Bridge(wait=300, launch=False).close()
    say("Connected. See which sites are signed in with: leel relay accounts")
    return 0


def shipped_version() -> str:
    return json.loads((EXTENSION / "manifest.json").read_text())["version"]


def _refresh(say) -> int:
    """Already connected: bring an older extension up to date."""
    bridge = Bridge(wait=5, launch=False)
    try:
        have = bridge.call("ping")
        if have == shipped_version():
            say("Already connected. Nothing else to do.")
            return 0
        try:
            bridge.call("reload")
        except Stopped:
            say(f"The extension in Chrome is version {have} and Leel now ships "
                f"{shipped_version()}. Open chrome://extensions and press the "
                "round arrow on the Leel card, once.")
            return 1
    finally:
        bridge.close()
    say("Updated the extension in Chrome.")
    return 0


def accounts(say, sites: list[str] | None = None) -> dict[str, str]:
    """Which chat sites are ready, and where to sign in to the rest."""
    words = {"ready": "ready", "sign in": "not signed in",
             "human": "asks if you are human: open it once yourself",
             "unreachable": "did not load", "not connected": "Chrome is not connected"}
    try:
        bridge = Bridge(wait=10)
    except Stopped as e:
        say(str(e))
        return {}
    found = {}
    try:
        for key in sites or list(SITES):
            site = SITES[key]
            found[key] = check(key, bridge)
            where = "" if found[key] == "ready" else f"   {site.home}"
            say(f"  {site.name:<9} {words[found[key]]}{where}")
    finally:
        bridge.close()
    return found


if __name__ == "__main__":
    serve()
