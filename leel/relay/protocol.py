"""The text format a chat model answers in, and the parser for it.

Line markers instead of nested code fences: a file can contain ``` of its own,
and a web page throws fences away when it renders them. The whole answer sits
in one code block so a page keeps its whitespace; anything outside the markers
is ignored.

@@OVER closes every answer. Without it the answer was cut off, and a cut-off
answer is never applied, not even the part that arrived.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

OVER = "@@OVER"

RULES = """\
You are the coding half of an automatic loop. A program on my computer reads
your answer, applies it to one project folder, runs your commands there, and
sends you the results. Nobody is there to answer questions, so make sensible
choices and keep going. Use only the actions below, not tools of your own: the
project folder is not on your side, so ask for files with READ.

Put your ENTIRE answer in ONE code block opened and closed with ~~~~~~ and use
only these actions inside it. Every @@ marker starts its own line.

~~~~~~
@@READ path/to/file
@@FILE path/to/new_file.py
the complete content of the file
@@END
@@EDIT path/to/existing_file.py
@@FIND
exact text that occurs once in the file
@@REPLACE
the new text
@@END
@@RUN one shell command on one line
@@DONE one sentence on what now works
@@OVER
~~~~~~

- Paths are relative to the project folder. Nothing outside it can be changed.
- READ a file before you EDIT it.
- Actions run in order. If one fails, the rest of that answer is skipped.
- Commands get no input and are stopped after a time limit. No servers that
  run forever, no editors, no git commits.
- Prove your work with RUN. Send DONE only once the results show it works.
- Always finish with @@OVER, or your answer is thrown away as cut off.
"""


@dataclass
class Action:
    kind: str                       # read, file, edit, run, done
    arg: str = ""
    body: str = ""
    find: str = ""


@dataclass
class Reply:
    actions: list[Action] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


_HEAD = re.compile(r"^@@(READ|FILE|EDIT|RUN|DONE)(?:[ \t]+(.*?))?[ \t]*$")


def _until(lines: list[str], i: int, stop: str) -> tuple[str, int] | None:
    """Text from line i up to a `stop` line, and the index after it."""
    for j in range(i, len(lines)):
        if lines[j].rstrip() == stop:
            text = "\n".join(lines[i:j])
            return (text + "\n" if j > i else ""), j + 1
    return None


def parse(text: str) -> Reply:
    out = Reply()
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    over = False
    while i < len(lines):
        if lines[i].strip() == OVER:
            over = True
            break
        m = _HEAD.match(lines[i])
        i += 1
        if not m:
            continue
        kind, arg = m.group(1).lower(), (m.group(2) or "").strip()
        if not arg and kind != "done":
            out.errors.append(f"@@{kind.upper()} needs something after it")
            continue
        if kind == "file":
            got = _until(lines, i, "@@END")
            if got is None:
                out.errors.append(f"@@FILE {arg} has no @@END")
                break
            body, i = got
            out.actions.append(Action("file", arg, body))
        elif kind == "edit":
            end = _until(lines, i, "@@END")
            if end is None:
                out.errors.append(f"@@EDIT {arg} has no @@END")
                break
            inner = lines[i:end[1] - 1]
            i = end[1]
            find = replace = None
            if inner and inner[0].rstrip() == "@@FIND":
                got = _until(inner, 1, "@@REPLACE")
                if got:
                    find = got[0]
                    rest = inner[got[1]:]
                    replace = "\n".join(rest) + "\n" if rest else ""
            if not find or replace is None:
                out.errors.append(f"@@EDIT {arg} needs @@FIND, then @@REPLACE")
                continue
            out.actions.append(Action("edit", arg, replace, find))
        else:
            out.actions.append(Action(kind, arg))
    if not over:
        out.errors.append(f"the answer did not end with {OVER}, so it was cut off")
    elif not out.actions and not out.errors:
        out.errors.append("the answer contained no actions")
    return out


def opening(task: str, tree: str) -> str:
    return (f"{RULES}\nFiles in the project folder:\n{tree}\n\n"
            f"The task:\n{task.strip()}\n")


def repair(reply: str) -> str:
    """Asks a small model to put a loose answer into the format, no more."""
    return (f"{RULES}\nBelow is an answer another model gave that ignored that "
            "format. Rewrite it in the format. Copy all code exactly. Do not "
            "fix it, finish it, or add anything of your own.\n\n"
            f"<answer>\n{reply}\n</answer>\n")
