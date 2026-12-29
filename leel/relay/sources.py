"""Where answers come from. A source holds one conversation: ask(text) -> str."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time

from .. import adapters


_REFUSED = re.compile(r"[\w ]*usage limit reached", re.I)


def _peek(fh) -> str:
    """Everything in a file a child is writing, without moving its offset."""
    return os.pread(fh.fileno(), 1 << 24, 0).decode("utf-8", "replace")


class Stopped(Exception):
    """The source cannot go on: a limit, a sign-in, a check for humans."""


class AgentSource:
    """An installed CLI used as a plain chat model.

    It runs in an empty folder, read-only: the relay does the work, so that
    one set of walls covers every source. The folder is the one the memory
    import already skips.

    OpenCode's free models are for use inside OpenCode, and it refuses a
    request with every tool turned off. So it runs on its default agent,
    with only edits and what could reach past the empty folder
    denied. That refusal is a limit like any other: say so and stop.
    """

    def __init__(self, name: str, model: str = "", timeout: int = 300, *, proposals: bool = False):
        agent = adapters.get(name)
        if agent is None or not agent.installed():
            raise Stopped(f"{name} is not installed")
        self.agent, self.model, self.timeout = agent, model, timeout
        self.session = ""
        self.proposals = proposals
        self.label = f"{agent.label}{' ' + model if model else ''}"

    def _command(self, text: str) -> tuple[list[str], dict]:
        env = {**os.environ, "LEEL_SKIP_HOOKS": "1", "MEM_SKIP_HOOKS": "1",
               # OpenCode believes PWD over the folder it was started in.
               "PWD": str(adapters.EXTRACT_DIR)}
        argv = self.agent.headless_argv(text, self.session, self.model, auto=False)
        if self.agent.name == "opencode":
            if self.proposals:
                env.pop("OPENCODE_CONFIG", None)
                argv.pop()  # Window text goes via stdin, never in process listings.
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"permission": {
                "edit": "deny", "bash": "deny", "webfetch": "deny",
                "external_directory": "deny"}})
            argv[2:2] = ["--print-logs", "--log-level", "ERROR"]
        return argv, env

    def ask(self, text: str) -> str:
        adapters.EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
        argv, env = self._command(text)
        with (tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err,
              tempfile.TemporaryFile("w+") as prompt):
            if self.proposals:
                prompt.write(text)
                prompt.seek(0)
            p = subprocess.Popen(argv, cwd=adapters.EXTRACT_DIR, env=env,
                                 stdin=prompt if self.proposals else subprocess.DEVNULL,
                                 stdout=out, stderr=err, text=True)
            end = time.monotonic() + self.timeout
            try:
                while p.poll() is None:
                    time.sleep(0.3)
                    # OpenCode logs a refusal and then waits for ever.
                    refused = _REFUSED.search(_peek(err))
                    if refused:
                        raise Stopped(f"{self.label}: {refused.group(0)}. Wait, or "
                                      "choose another --model or --via")
                    if time.monotonic() > end:
                        raise Stopped(f"{self.label} gave no answer in "
                                      f"{self.timeout} seconds")
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait()
            stdout, stderr = _peek(out), _peek(err)
        turn = adapters.Turn(session=self.session)
        said = []
        for line in stdout.splitlines():
            for event in self.agent.parse(line, turn):
                if event["kind"] == "tool" and self.proposals:
                    raise Stopped(f"{self.label} requested a tool")
                if event["kind"] == "assistant":
                    said.append(event["text"])
        if self.proposals and (turn.error or p.returncode or not said):
            raise Stopped(turn.error or stderr.strip()[-500:] or
                          ("Exited with an error" if p.returncode else "No single answer"))
        self.session = turn.session
        if not said:
            raise Stopped(f"{self.label} failed: "
                          f"{turn.error or stderr.strip()[-300:] or 'no answer'}")
        return "\n".join(said)

    def close(self) -> None:
        pass


def default_source() -> str:
    """Free first. Never the web chat: that one has to be asked for."""
    for name in ("opencode", "codex"):
        if adapters.get(name).installed():
            return name
    return ""
