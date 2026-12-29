"""One Drive task per source. Never resume a coding session or switch providers."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
from functools import partial
from pathlib import Path
from typing import Callable

from .. import adapters
from ..agents import codex_home
from ..relay.chrome import WebChat
from ..relay.protocol import OVER
from ..relay.sources import AgentSource, Stopped
from . import settings


def _consent() -> None:
    cfg = settings.load_defaults()
    if cfg.get("driveWeb") is not True or cfg.get("voiceAgent") != "opencode":
        raise Stopped("Web chat is off. Review the opt-in under Free. "
                      "The sites' terms forbid automating them and your account "
                      "could be suspended.")


def _sites() -> list[str]:
    from ..relay.cli import WEB_SITES
    chosen = settings.load_defaults().get("webSites")
    chosen = [s for s in chosen if s in WEB_SITES] if isinstance(chosen, list) else []
    return chosen or ["chatgpt"]


def _web(prompt: str, image=None) -> str:
    """One question to the first chosen chat site that can take it."""
    _consent()
    if image:
        raise Stopped("Web chat in Leel cannot see screenshots. Choose Claude or Codex.")
    stops = []
    for site in _sites():
        chat = None
        try:
            chat = WebChat(timeout=60, site=site)
            _consent()  # The extension can take a while to connect.
            reply = chat.ask(prompt + "\n\nFor transport put the JSON inside a single "
                             "plain code block with @@OVER on its own last line inside "
                             "the block. Do not use tools.")
            lines = reply.strip().splitlines()
            if not lines or lines[-1].strip() != OVER:
                raise Stopped("The chat site returned an incomplete answer. Try again.")
            return "\n".join(lines[:-1]).strip()
        except Stopped as exc:
            limit = "usage limit" in str(exc).lower()
            if not limit and getattr(exc, "kind", "") != "signin":
                raise
            stops.append("reached a usage limit" if limit else "is not signed in")
        finally:
            if chat is not None:
                chat.close()
    if len(stops) == 1:
        raise Stopped(f"The chat site {stops[0]}. Wait for it to reset or choose "
                      "another provider.") from None
    raise Stopped("None of your chat sites could answer: " + ", ".join(stops)
                  + ". Sign in to one in Chrome, wait for a limit to reset or "
                    "choose another provider.") from None


def _failure(brain, detail):
    """Classify diagnostics without copying app text or account details into the UI."""
    label = adapters.get(brain).label
    error = detail.lower()
    if re.search(r"login reached its time limit|not (logged|signed) in|signed out|login required|"
                 r"auth.*(expired|failed|required)|token.*expired|unauthorized|\b401\b|"
                 r"claude auth login|codex login|invalid api key", error):
        login = {"claude": "claude auth login", "codex": "codex login",
                 "opencode": "opencode auth login"}[brain]
        reason = f"needs a fresh sign-in. Run {login}"
    elif re.search(r"usage limit|rate.?limit|hit your limit|quota|\b429\b|out of credits", error):
        reason = "reached a usage limit. Wait for the limit to reset"
    elif re.search(r"model.*(unavailable|not (supported|found|available)|does not exist|"
                   r"denied|unsupported|invalid)|unknown model|model_not_found|modelnotfound", error):
        reason = "cannot use that model. Pick another model in Defaults" if brain == "codex" else (
            "cannot use that model. Check your model access")
    elif re.search(r"network (?:is )?unreachable|enotfound|enetunreach|eai_again|"
                   r"connection (?:failed|refused|reset)|could not resolve host|offline", error):
        reason = "could not connect. Check your internet connection"
    elif "not installed" in error:
        reason = "is missing. Install it from the provider menu in Drive Mac"
    elif "requested a tool" in error or "no single answer" in error:
        # Not an account problem: worth one corrected question, and the next task.
        failure = Stopped(f"{label} did not answer with a plan. Try again or word it more simply, "
                          "or choose another provider.")
        failure.soft = True
        return failure
    elif "no answer in" in error:
        reason = "timed out. Check your connection"
    else:
        reason = "gave no usable proposal. Check its model and sign-in"
    failure = Stopped(f"{label} {reason}, or choose another provider.")
    failure.transient = "timed out" in reason  # one slow answer, not an account problem
    return failure


def _codex_model():
    """Import only the model choice, never personal tools, hooks or other settings."""
    model = settings.load_defaults().get("codexVoiceModel")
    if model:
        return model
    try:
        raw = (codex_home() / "config.toml").read_text()
    except (OSError, UnicodeError):
        return ""
    for line in raw.splitlines():
        if line.lstrip().startswith("["):
            break
        match = re.fullmatch(r"""\s*model\s*=\s*["']([\w./:+-]+)["']\s*(?:#.*)?""", line)
        if match:
            return match[1]
    return ""


def _command(brain: str, image) -> list[str]:
    if brain == "claude":
        cmd = ["claude", "-p", "--model", "haiku", "--output-format", "stream-json", "--verbose",
               "--no-session-persistence", "--strict-mcp-config", "--tools", "",
               "--settings", '{"disableAllHooks":true}']
        if image:
            cmd += ["--input-format", "stream-json"]
        return cmd
    cmd = ["codex", "exec", "--ignore-user-config", "--ephemeral",
           "--sandbox", "read-only", "--json", "--skip-git-repo-check",
           "-c", "features.shell_tool=false", "-c", "features.unified_exec=false",
           "-c", "features.multi_agent=false", "-c", 'web_search="disabled"',
           "-c", 'model_reasoning_effort="low"']
    model = _codex_model()
    if model:
        cmd += ["-m", model]
    if image:
        cmd += ["-i", str(Path(image).resolve())]
    return cmd + ["-"]


def _claude_image(prompt, image):
    data = Path(image).read_bytes()
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    content = [{"type": "image", "source": {"type": "base64", "media_type": mime,
                                            "data": base64.b64encode(data).decode("ascii")}},
               {"type": "text", "text": prompt}]
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"


def _cli(brain: str, prompt: str, image=None) -> str:
    agent = adapters.get(brain)
    try:
        with tempfile.TemporaryDirectory() as cwd:
            cmd = _command(brain, image)
            env = dict(os.environ, PWD=cwd, LEEL_SKIP_HOOKS="1", MEM_SKIP_HOOKS="1")
            if image and brain == "claude":
                prompt = _claude_image(prompt, image)
            reply = subprocess.run(cmd, input=prompt, cwd=cwd, env=env,
                                   capture_output=True, text=True, timeout=60)
    except FileNotFoundError as exc:
        raise _failure(brain, "not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise _failure(brain, "no answer in 60 seconds " + str(exc.stderr or "")) from exc
    except (OSError, ValueError) as exc:
        raise Stopped(f"Could not start {agent.label}. Check its installation.") from exc
    turn = adapters.Turn()
    parts = []
    try:
        for line in reply.stdout.splitlines():
            for event in agent.parse(line, turn):
                if event["kind"] == "tool":
                    raise _failure(brain, "requested a tool")
                if event["kind"] == "assistant":
                    parts.append(event["text"])
    except (ValueError, TypeError, AttributeError, KeyError):
        raise Stopped(f"Unexpected {agent.label} response. Check its version.") from None
    if reply.returncode or turn.error or not turn.done:
        raise _failure(brain, " ".join([turn.error, reply.stderr or "", reply.stdout]))
    if not parts:
        raise _failure(brain, "no single answer")
    return "\n".join(parts).strip()


def _free():
    # Reuse only the session started for this task. AgentSource watches stderr
    # for OpenCode gateway refusals even when the CLI has not exited.
    agent = None

    def ask(prompt, image=None):
        nonlocal agent
        if image:
            raise Stopped("Free in Leel cannot see screenshots. Choose Claude or Codex.")
        try:
            if agent is None:
                agent = AgentSource("opencode", model=adapters.OpenCode.FREE_MODEL,
                                    timeout=60, proposals=True)
            return agent.ask(prompt)
        except (Stopped, OSError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired) as exc:
            raise _failure("opencode", str(exc)) from None

    return ask


REMINDER = "\nYou have no tools here. Reply with only the JSON array."


def _patient(ask):
    """A tool request or an empty answer gets one corrected question. Limits and sign-in do not."""
    def again(prompt, image=None):
        try:
            return ask(prompt, image) if image else ask(prompt)
        except Stopped as exc:
            if not getattr(exc, "soft", False):
                raise
        return ask(prompt + REMINDER, image) if image else ask(prompt + REMINDER)
    return again


def source(brain: str) -> Callable[..., str]:
    if brain == "chatgpt":
        _consent()
        return _web
    if brain == "opencode":
        return _patient(_free())
    if brain not in ("claude", "codex"):
        raise Stopped("Unknown Drive provider. Choose Claude, Codex or Free in Setup.")
    return _patient(partial(_cli, brain))
