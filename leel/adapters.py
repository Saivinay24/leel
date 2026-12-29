"""
adapters: every coding agent Leel can work with, behind one interface.

Leel is not an agent. It is a window, a voice and a memory over the agent you
already use, so everything agent-specific lives here and nowhere else:

  installed()                is the CLI on this machine
  term_argv(resume)          start or resume it in a terminal pane
  headless_argv(...)         one turn, non-interactive, streaming JSON
  parse(line, state)         that stream -> Leel's event kinds
  sessions(cwd)              its past sessions, for the chooser and the import

The event kinds are the ones transcript.py already produces for Claude Code
(`user`, `assistant`, `tool`, `turn_end`), so the voice loop, the narrator, the
phone and the mood do not know or care which agent answered.

PROVENANCE OF EACH FORMAT. Formats change between releases; a parser written
from documentation is a guess. Each adapter says what it was checked against:

  claude    the interactive path in transcript.py; headless is Claude Code's
            documented stream-json, same shape Cursor uses
  opencode  1.19.6, run live on a free model (opencode/deepseek-v4.1-flash-free):
            step_start / text / tool_use / step_finish, session continue with -s,
            `session list --format json`, `export <id>`
  codex     0.147.0, run live: thread.started / item.completed / turn.completed
            / turn.failed; this machine's account could not complete a turn, so
            0.178.0 completed an agent_message with an explicit account model
  gemini    documented stream-json (init / message / tool_use / result); this
            machine's account is no longer eligible, so not run live
  cursor    documented stream-json, Claude-compatible; not logged in here
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Turn:
    """Parser state for one headless turn."""
    session: str = ""
    error: str = ""
    done: bool = False
    seen_text: set = field(default_factory=set)


def _ev_text(text: str) -> dict:
    return {"kind": "assistant", "text": text, "sidechain": False}


def _ev_tool(name: str, inp: dict | None = None) -> dict:
    return {"kind": "tool", "name": name or "tool", "input": inp or {},
            "sidechain": False}


END = {"kind": "turn_end", "durationMs": 0, "sidechain": False}


def _same_dir(a: str, b: str) -> bool:
    """/tmp and /private/tmp are one folder on macOS; compare real paths."""
    if a == b:
        return True
    try:
        return os.path.realpath(a) == os.path.realpath(b)
    except (OSError, ValueError):
        return False


class Agent:
    name = ""
    label = ""
    bin = ""
    rules = "AGENTS.md"
    install = ""
    free = False                     # usable with no paid account at all

    def installed(self) -> bool:
        return bool(shutil.which(self.bin))

    def term_argv(self, resume: str = "", model: str = "") -> list[str]:
        return [self.bin]

    def headless_argv(self, prompt: str, session: str = "", model: str = "",
                      auto: bool = True) -> list[str]:
        raise NotImplementedError

    def parse(self, line: str, st: Turn) -> list[dict]:
        raise NotImplementedError

    def extract_argv(self) -> list[str] | None:
        """One-shot: prompt on stdin, answer on stdout. None = not verified."""
        return None

    def sessions(self, cwd: str | None = None, limit: int = 50) -> list[dict]:
        return []

    def read(self, session: str) -> list[tuple[str, str]]:
        """(role, text) pairs, for the memory import."""
        return []


# ---------------------------------------------------------------- Claude Code

EXTRACT_DIR = Path.home() / ".cache" / "leel" / "extract"

# Separates what Leel prepends to a headless voice turn (voice rules, recalled
# memory) from what you actually said. The import keeps only what follows it,
# so your memory is built from your words, not from Leel's own instructions.
VOICE_MARK = "\n\n[what the user said]\n"


def strip_preamble(text: str) -> str:
    return text.rsplit(VOICE_MARK, 1)[-1] if VOICE_MARK in text else text


class Claude(Agent):
    name, label, bin, rules = "claude", "Claude Code", "claude", "CLAUDE.md"
    install = "https://claude.com/claude-code"

    def extract_argv(self):
        return ["claude", "-p"]

    def term_argv(self, resume="", model=""):
        cmd = ["claude"]
        if resume:
            cmd += ["--resume", resume]
        if model:
            cmd += ["--model", model]
        return cmd

    def headless_argv(self, prompt, session="", model="", auto=True):
        cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose"]
        if session:
            cmd += ["--resume", session]
        if model:
            cmd += ["--model", model]
        if auto:
            cmd += ["--permission-mode", "bypassPermissions"]
        return cmd

    def parse(self, line, st):
        return _parse_claude_stream(line, st)


def _parse_claude_stream(line: str, st: Turn) -> list[dict]:
    """Claude Code / Cursor stream-json."""
    try:
        o = json.loads(line)
    except ValueError:
        return []
    out = []
    st.session = o.get("session_id") or o.get("sessionId") or st.session
    t = o.get("type")
    if t == "assistant":
        for b in (o.get("message") or {}).get("content") or []:
            if b.get("type") == "text" and b.get("text", "").strip():
                out.append(_ev_text(b["text"]))
            elif b.get("type") == "tool_use":
                out.append(_ev_tool(b.get("name", ""), b.get("input")))
    elif t == "result":
        if o.get("is_error") or o.get("subtype", "success") != "success":
            st.error = str(o.get("result") or o.get("subtype") or "the turn failed")
        st.done = True
        out.append(END)
    return out


# ------------------------------------------------------------------- OpenCode

class OpenCode(Agent):
    name, label, bin = "opencode", "OpenCode", "opencode"
    install = "npm i -g opencode-ai"
    free = True
    # No account needed. Chosen for the default because its provider states
    # zero retention for it (the free models that keep data say so).
    FREE_MODEL = "opencode/deepseek-v4.1-flash-free"

    def extract_argv(self):
        # Checked live (1.19.6): `opencode run` reads the prompt from stdin.
        return ["opencode", "run", "-m", self.FREE_MODEL]

    def term_argv(self, resume="", model=""):
        cmd = ["opencode"]
        if resume:
            cmd += ["--session", resume]
        if model:
            cmd += ["--model", model]
        return cmd

    def headless_argv(self, prompt, session="", model="", auto=True):
        cmd = ["opencode", "run", "--format", "json", "-m", model or self.FREE_MODEL]
        if session:
            cmd += ["-s", session]
        if auto:
            cmd.append("--auto")
        return cmd + [prompt]

    def parse(self, line, st):
        try:
            o = json.loads(line)
        except ValueError:
            return []
        st.session = o.get("sessionID") or st.session
        p = o.get("part") or {}
        t = o.get("type")
        if t == "text" and (p.get("text") or "").strip():
            # The same part can be reported again as it grows; say it once.
            if p.get("id") in st.seen_text:
                return []
            st.seen_text.add(p.get("id"))
            return [_ev_text(p["text"])]
        if t == "tool_use":
            return [_ev_tool(p.get("tool", ""), (p.get("state") or {}).get("input"))]
        if t == "error":
            st.error = json.dumps(o.get("error") or o)[:300]
        return []

    def sessions(self, cwd=None, limit=50):
        try:
            # `session list` is scoped to the project of the folder it runs
            # in (checked live, 1.19.6): run from a git repo and you only see
            # that repo's sessions, from elsewhere only the "global" ones. So
            # it runs IN the folder being asked about.
            where = cwd if cwd and os.path.isdir(cwd) else str(Path.home())
            p = subprocess.run(["opencode", "session", "list", "--format", "json",
                                "-n", str(max(limit, 1) * 4)], cwd=where,
                               capture_output=True, text=True, timeout=20)
            rows = json.loads(p.stdout or "[]")
        except (OSError, subprocess.SubprocessError, ValueError):
            return []
        out = []
        for r in rows:
            d = r.get("directory") or ""
            if _same_dir(d, str(EXTRACT_DIR)):
                continue                  # Leel's own memory extraction calls
            if cwd and not _same_dir(d, cwd):
                continue
            out.append({"id": r.get("id", ""), "title": r.get("title") or "",
                        "cwd": d, "updated": (r.get("updated") or 0) / 1000,
                        "agent": self.name})
        return out[:limit]

    def read(self, session):
        try:
            p = subprocess.run(["opencode", "export", session],
                               capture_output=True, text=True, timeout=30)
            d = json.loads(p.stdout or "{}")
        except (OSError, subprocess.SubprocessError, ValueError):
            return []
        out = []
        for m in d.get("messages") or []:
            role = (m.get("info") or {}).get("role", "")
            text = " ".join(x.get("text", "") for x in m.get("parts") or []
                            if x.get("type") == "text").strip()
            if role in ("user", "assistant") and text:
                out.append((role, text))
        return out


# ---------------------------------------------------------------------- Codex

class Codex(Agent):
    name, label, bin = "codex", "Codex", "codex"
    install = "npm i -g @openai/codex"

    def term_argv(self, resume="", model=""):
        cmd = ["codex"]
        if resume:
            cmd += ["resume", resume]
        if model:
            cmd += ["-m", model]
        return cmd

    def headless_argv(self, prompt, session="", model="", auto=True):
        # --full-auto was removed. Sandbox is a parent option on resume.
        cmd = ["codex", "exec"]
        if auto:
            cmd += ["--sandbox", "workspace-write"]
        if session:
            cmd += ["resume", session]
        cmd += ["--json", "--skip-git-repo-check"]
        if model:
            cmd += ["-m", model]
        return cmd + ["--", prompt]

    def parse(self, line, st):
        try:
            o = json.loads(line)
        except ValueError:
            return []
        t = o.get("type")
        if t == "thread.started":
            st.session = o.get("thread_id") or st.session
        elif t == "item.completed":
            it = o.get("item") or {}
            if it.get("type") == "agent_message" and (it.get("text") or "").strip():
                return [_ev_text(it["text"])]
            if it.get("type") in ("command_execution", "file_change", "mcp_tool_call"):
                return [_ev_tool(it.get("type"), {"command": it.get("command", "")})]
        elif t in ("turn.completed", "turn.failed"):
            if t == "turn.failed":
                st.error = json.dumps((o.get("error") or {}).get("message", ""))[:300]
            st.done = True
            return [END]
        elif t == "error":
            st.error = str(o.get("message", ""))[:300]
        return []

    def sessions(self, cwd=None, limit=50):
        root = Path.home() / ".codex" / "sessions"
        files = sorted(root.glob("*/*/*/rollout-*.jsonl"),
                       key=lambda f: f.stat().st_mtime, reverse=True)
        out = []
        for f in files:
            try:
                with f.open() as fh:
                    meta = json.loads(fh.readline()).get("payload") or {}
            except (OSError, ValueError):
                continue
            if meta.get("source") == "exec":
                continue                 # a program's call, not a conversation
            if cwd and not _same_dir(meta.get("cwd") or "", cwd):
                continue
            title = ""
            for role, text in self._turns(f):
                if role == "user":
                    title = text[:80]
                    break
            out.append({"id": meta.get("id") or meta.get("session_id", ""),
                        "title": title, "cwd": meta.get("cwd", ""),
                        "updated": f.stat().st_mtime, "agent": self.name,
                        "path": str(f)})
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _turns(f: Path):
        try:
            for line in f.open():
                o = json.loads(line)
                p = o.get("payload") or {}
                if o.get("type") == "event_msg" and p.get("type") == "user_message":
                    yield "user", (p.get("message") or "").strip()
                elif o.get("type") == "event_msg" and p.get("type") == "agent_message":
                    yield "assistant", (p.get("message") or "").strip()
        except (OSError, ValueError):
            return

    def read(self, session):
        for s in self.sessions(limit=10_000):
            if s["id"] == session:
                return [t for t in self._turns(Path(s["path"])) if t[1]]
        return []


# --------------------------------------------------------------------- Gemini

class Gemini(Agent):
    name, label, bin, rules = "gemini", "Gemini CLI", "gemini", "GEMINI.md"
    install = "npm i -g @google/gemini-cli"

    def term_argv(self, resume="", model=""):
        cmd = ["gemini"]
        if resume:
            cmd += ["--resume", resume]
        if model:
            cmd += ["-m", model]
        return cmd

    def headless_argv(self, prompt, session="", model="", auto=True):
        cmd = ["gemini", "-p", prompt, "--output-format", "stream-json"]
        if session:
            cmd += ["--resume", session]
        if model:
            cmd += ["-m", model]
        if auto:
            cmd.append("--yolo")
        return cmd

    def parse(self, line, st):
        try:
            o = json.loads(line)
        except ValueError:
            return []
        t = o.get("type")
        if t == "init":
            st.session = o.get("session_id") or st.session
        elif t == "message" and o.get("role") == "assistant" and (o.get("content") or "").strip():
            return [_ev_text(o["content"])]
        elif t == "tool_use":
            return [_ev_tool(o.get("tool_name", ""), o.get("parameters"))]
        elif t == "result":
            if o.get("status") not in (None, "success"):
                st.error = str(o.get("error") or o.get("status"))
            st.done = True
            return [END]
        return []


# --------------------------------------------------------------------- Cursor

class Cursor(Agent):
    name, label, bin = "cursor", "Cursor CLI", "cursor-agent"
    install = "curl https://cursor.com/install -fsS | bash"

    def term_argv(self, resume="", model=""):
        cmd = ["cursor-agent"]
        if resume:
            cmd += ["--resume", resume]
        if model:
            cmd += ["-m", model]
        return cmd

    def headless_argv(self, prompt, session="", model="", auto=True):
        cmd = ["cursor-agent", "-p", prompt, "--output-format", "stream-json"]
        if session:
            cmd += ["--resume", session]
        if model:
            cmd += ["-m", model]
        if auto:
            cmd.append("--force")
        return cmd

    def parse(self, line, st):
        return _parse_claude_stream(line, st)


AGENTS: dict[str, Agent] = {a.name: a for a in
                            (Claude(), OpenCode(), Codex(), Gemini(), Cursor())}


def get(name: str) -> Agent | None:
    return AGENTS.get(name)


def extractor() -> "Agent | None":
    """The agent memory extraction runs on: Claude Code if here, else the first
    installed agent whose one-shot mode has been verified (OpenCode, free)."""
    here = [a for a in installed() if a.extract_argv()]
    for a in here:
        if a.name == "claude":
            return a
    return here[0] if here else None


def installed() -> list[Agent]:
    return [a for a in AGENTS.values() if a.installed()]


def default_voice_agent() -> str:
    """Claude Code if it is here, else the first free agent, else anything."""
    here = installed()
    names = [a.name for a in here]
    if "claude" in names:
        return "claude"
    for a in here:
        if a.free:
            return a.name
    return names[0] if names else ""
