"""leel relay: describe a program, and a chat model writes it on this machine.

    leel relay "a script that renames photos by date taken" --dir ~/photos-tool
    leel relay "make the tests pass" --check "python3 -m pytest -q"
    leel relay "..." --via codex            your ChatGPT sign-in, through Codex
    leel relay "..." --via chatgpt          ChatGPT's website, in your own Chrome
    leel relay "..." --via web              every chat site you are signed in to, in turn
    leel relay connect                      set that up, once (disconnect undoes it)
    leel relay accounts                     which chat sites are signed in, and where to sign in
    leel relay undo                         put back the files the last run changed
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from . import protocol
from .sources import AgentSource, Stopped, default_source
from .workspace import Refused, Workspace, has_sandbox, state_dir, undo

# Spelled out here so that --help does not have to load the browser side.
WEB_SITES = ("chatgpt", "gemini", "deepseek", "copilot", "mistral", "grok")


@dataclass
class Outcome:
    ok: bool
    text: str
    rounds: int


def _say(text: str) -> None:
    print(text, flush=True)


def _approve(command: str) -> bool:
    try:
        return input(f"  run this?  {command}\n  [y/N] ").strip().lower() == "y"
    except EOFError:
        return False


def _apply(actions, ws: Workspace, say, approve) -> tuple[list[str], bool, str | None]:
    """Carry out one answer. (report lines, all good, the DONE text or None)"""
    report = []
    for a in actions:
        if a.kind == "done":
            return report, True, a.arg or "done"
        try:
            if a.kind == "read":
                text = ws.read(a.arg)
                say(f"  read   {a.arg}")
                report.append(f"READ {a.arg}:\n{text}")
            elif a.kind == "file":
                how = ws.write(a.arg, a.body)
                say(f"  wrote  {a.arg}")
                report.append(f"FILE {a.arg}: {how}")
            elif a.kind == "edit":
                ws.edit(a.arg, a.find, a.body)
                say(f"  edited {a.arg}")
                report.append(f"EDIT {a.arg}: applied")
            else:
                if approve and not approve(a.arg):
                    raise Refused(f"{a.arg}: the user did not allow this command")
                say(f"  run    {a.arg}")
                code, out = ws.run(a.arg)
                say(f"         exit {code}")
                report.append(f"RUN {a.arg}\nexit code {code}\n{out}")
                if code:
                    return report, False, None
        except Refused as e:
            say(f"  no     {e}")
            report.append(f"{a.kind.upper()} FAILED: {e}")
            return report, False, None
    return report, True, None


def relay(task: str, source, ws: Workspace, check: str = "", rounds: int = 15,
          helper=None, approve=None, say=_say,
          log=None) -> Outcome:
    """Ask, apply, run, report back, until it is done or out of rounds."""
    message = protocol.opening(task, ws.tree())
    if check:
        message += f"\nThe work counts as done when this passes: {check}\n"
    last, repeats = None, 0
    for n in range(1, rounds + 1):
        say(f"[{n}] asking {source.label}")
        text = source.ask(message)
        if log:
            log(f"===== sent {n}\n{message}\n===== got {n}\n{text}\n")
        reply = protocol.parse(text)
        if helper and not reply.actions:
            say("  the answer was loose, tidying it with the helper")
            reply = protocol.parse(helper().ask(protocol.repair(text)))
        repeats = repeats + 1 if text == last else 0
        last = text
        if repeats >= 2:
            return Outcome(False, "the model gave the same answer three times", n)
        if reply.errors:
            for e in reply.errors:
                say(f"  no     {e}")
            message = ("Nothing from that answer was applied:\n- "
                       + "\n- ".join(reply.errors)
                       + "\nSend the whole answer again in the format, in one "
                         f"code block, ending with {protocol.OVER}.")
            continue
        report, good, done = _apply(reply.actions, ws, say, approve)
        if good and done is not None:
            if not check:
                return Outcome(True, done, n)
            say(f"  check  {check}")
            code, out = ws.run(check)
            say(f"         exit {code}")
            if code == 0:
                return Outcome(True, done, n)
            report.append(f"You said DONE, but the check failed.\n{check}\n"
                          f"exit code {code}\n{out}")
            good = False
        tail = ("All of it was applied. Continue, or send @@DONE if the results "
                "prove the task works." if good else
                "Anything after the failure was skipped. Fix it.")
        message = "Results:\n\n" + "\n\n".join(report) + f"\n\n{tail}"
    return Outcome(False, f"not finished after {rounds} rounds", rounds)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="leel relay", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("task", help="what to build, or `connect`, `disconnect`, "
                                "`accounts`, `undo`")
    p.add_argument("--dir", default=".", help="the project folder (default: here)")
    p.add_argument("--via", choices=("opencode", "codex", "web", *WEB_SITES),
                   help="where answers come from (default: opencode, else codex). "
                        "`web` tries each chat site in turn; --sites narrows it")
    p.add_argument("--sites", default="", metavar="A,B",
                   help="with --via web: the chat sites to use, in order")
    p.add_argument("--model", default="", help="model id for opencode or codex")
    p.add_argument("--helper", default="", metavar="MODEL",
                   help="a small OpenCode model, local or free, that tidies "
                        "answers which ignore the format")
    p.add_argument("--check", default="", help="a command that must pass at the end")
    p.add_argument("--rounds", type=int, default=15)
    p.add_argument("--timeout", type=int, default=180,
                   help="seconds one command may take")
    p.add_argument("--net", action="store_true",
                   help="let its commands use the internet (to install packages)")
    p.add_argument("--ask", action="store_true", help="approve each command yourself")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.task == "undo":
        _say(undo())
        return 0
    try:
        if args.task == "connect":
            from . import chrome
            return chrome.connect(_say)
        if args.task == "accounts":
            from . import chrome
            _say("Chat sites in the Chrome you use (nothing is typed, each page "
                 "is opened and closed):")
            found = chrome.accounts(_say)
            if found and "ready" not in found.values():
                _say("Sign in to one of them in Chrome, then run this again.")
            return 0 if "ready" in found.values() else 1
        if args.task == "disconnect":
            from . import chrome
            chrome.uninstall()
            _say("Disconnected. Remove Leel at chrome://extensions as well.")
            return 0
        return _start(args)
    except Stopped as e:
        print(f"stopped: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nstopped. `leel relay undo` puts the files back.", file=sys.stderr)
        return 130


def _start(args) -> int:
    ws = Workspace(args.dir, net=args.net, timeout=args.timeout)
    via = args.via or default_source()
    if not via:
        raise Stopped("no source found. The free one: npm i -g opencode-ai")
    approve = None
    if args.ask or not has_sandbox():
        approve = _approve
        if not args.ask:
            _say("No sandbox on this system, so you approve each command.")
    helper = (lambda: AgentSource("opencode", args.helper)) if args.helper else None
    if via == "web" or via in WEB_SITES:
        from . import chrome
        sites = [via] if via != "web" else [
            s.strip() for s in args.sites.split(",") if s.strip()] or list(WEB_SITES)
        unknown = [s for s in sites if s not in chrome.SITES]
        if unknown:
            raise Stopped(f"unknown chat site: {', '.join(unknown)}. Choose from "
                          + ", ".join(WEB_SITES))
        makers = ", ".join(dict.fromkeys(chrome.SITES[s].maker for s in sites))
        _say(f"The terms of these sites forbid automated use ({makers}). The "
             "account you are signed in with can be closed.")
        source = chrome.WebPool(sites, say=_say)
    else:
        source = AgentSource(via, args.model)
    state_dir().mkdir(parents=True, exist_ok=True)
    transcript = state_dir() / "last-transcript.txt"
    try:
        with transcript.open("w", encoding="utf-8") as fh:
            out = relay(args.task, source, ws, args.check, args.rounds, helper,
                        approve, log=lambda t: (fh.write(t), fh.flush()))
    finally:
        source.close()
    _say(("done: " if out.ok else "not done: ") + out.text)
    if ws.saved:
        _say(f"{len(ws.saved)} file(s) changed in {ws.root}. "
             "Undo with: leel relay undo")
    _say(f"Everything sent and received: {transcript}")
    return 0 if out.ok else 1
