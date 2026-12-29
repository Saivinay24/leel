"""
quicktunnel — your phone reaching this Mac with no account and nothing to set up.

A Cloudflare quick tunnel (`cloudflared tunnel --url ...`): free, no sign-up,
a real HTTPS address (the phone microphone only works on HTTPS), and it exists
only while Leel is running. Each launch gets a new random address.

Why this is not the whole security story: the address is public. Anyone who
learns it reaches the door, so the door is phone.py's device approval. A
phone gets in only by scanning a one-time code shown on this Mac AND being
allowed here with a click; then it carries its own device key. Tailscale
(tunnel.py) stays as the optional private, permanent link.

Checked live (cloudflared 2026.2.0, 2026-12-15):
  * the address appears on stderr about 6s after start
  * the new hostname takes ~30s to resolve in public DNS, so the link is not
    offered until it does (a phone that looks it up early caches the miss)
  * an empty ~/.cloudflared/config.yml makes cloudflared fail its defaults,
    so Leel passes a config of its own
"""
from __future__ import annotations

import atexit
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from .paths import STATE

URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
START_TIMEOUT_S = 45
DNS_TIMEOUT_S = 120
INSTALL = "brew install cloudflared"


def cli() -> str:
    return shutil.which("cloudflared") or ""


class QuickTunnel:
    """One tunnel to one local port. States: off, starting, waiting-dns, ready, failed."""

    def __init__(self, port: int, on_change=None):
        self.port = port
        self.on_change = on_change or (lambda st: None)
        self.proc: subprocess.Popen | None = None
        self.url = ""
        self.state = "off"
        self.error = ""
        self._lock = threading.Lock()
        atexit.register(self.stop)

    def snapshot(self) -> dict:
        return {"state": self.state, "url": self.url, "error": self.error,
                "installed": bool(cli()), "install": INSTALL}

    def _set(self, state: str, error: str = "") -> None:
        self.state, self.error = state, error
        try:
            self.on_change(self.snapshot())
        except Exception:                               # noqa: BLE001
            pass

    def start(self) -> dict:
        with self._lock:
            if self.proc and self.proc.poll() is None:
                return self.snapshot()
            binary = cli()
            if not binary:
                self._set("failed", f"cloudflared is not installed. Install it with: {INSTALL}")
                return self.snapshot()
            conf = STATE / "cloudflared.yml"
            conf.parent.mkdir(parents=True, exist_ok=True)
            conf.write_text("no-autoupdate: true\n")
            log = STATE / "cloudflared.log"
            self.url = ""
            self.proc = subprocess.Popen(
                [binary, "--config", str(conf), "tunnel", "--url",
                 f"http://127.0.0.1:{self.port}"],
                stdout=subprocess.DEVNULL, stderr=open(log, "w"),
                stdin=subprocess.DEVNULL, start_new_session=True)
            self._set("starting")
        threading.Thread(target=self._watch, args=(log, self.proc), daemon=True).start()
        return self.snapshot()

    def _watch(self, log: Path, proc: subprocess.Popen) -> None:
        end = time.time() + START_TIMEOUT_S
        while time.time() < end and proc.poll() is None:
            m = URL_RE.search(log.read_text(errors="replace"))
            if m:
                self.url = m.group(0)
                break
            time.sleep(0.5)
        if proc is not self.proc:
            return
        if not self.url:
            tail = log.read_text(errors="replace").strip().splitlines()[-1:] or ["no output"]
            self.stop()
            self._set("failed", "Cloudflare did not hand out an address: " + tail[0][-200:])
            return
        self._set("waiting-dns")
        host = self.url.removeprefix("https://")
        end = time.time() + DNS_TIMEOUT_S
        while time.time() < end and proc.poll() is None:
            if resolves(host):
                if proc is self.proc:
                    self._set("ready")
                return
            time.sleep(3)
        if proc is self.proc and proc.poll() is None:
            # Slow DNS is not fatal: offer it anyway, it usually lands soon.
            self._set("ready")

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        if self.state != "off":
            self.url = ""
            self._set("off")


def resolves(host: str) -> bool:
    """Is the new hostname in public DNS yet?

    Asks 1.1.1.1 with `dig` when it exists, so this Mac's own resolver never
    caches the early "no such host" (which would hide the link for minutes).
    """
    dig = shutil.which("dig")
    if dig:
        try:
            p = subprocess.run([dig, "+short", "+time=2", "+tries=1", "@1.1.1.1", host],
                               capture_output=True, text=True, timeout=6)
            return bool(p.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        return bool(socket.getaddrinfo(host, 443))
    except OSError:
        return False
