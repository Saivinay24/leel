"""
voice_prompt — the system prompt for the session you TALK to.

WHY IT EXISTS
-------------
Its absence was the single biggest voice bug in the stack this replaced. One
brain implementation appended a spoken-style prompt; the widget used the *other*
one, which launched `claude` with no `--append-system-prompt` at all. So the
model wrote for a terminal — headings, paths, code, bullets — and that got run
through text-to-speech. "It doesn't sound like a conversation" was not a TTS
problem or a prompting subtlety. The instructions were simply never sent.

Every pane the dashboard spawns for voice gets this. Panes you open to work in
by hand do not: those should behave like ordinary Claude Code.

WHY IT IS BUILT, NOT A CONSTANT
-------------------------------
This used to be a string literal naming one particular person, their home
directory and their folders. That is correct for exactly one user and wrong,
and slightly uncanny, for everybody else — a stranger's clone introducing
itself with the author's name. The prompt is now assembled from the vault's own
identity, and degrades to a plain, unnamed assistant when the vault has no name
to give. Nothing about a specific machine is hardcoded anywhere in it.
"""
from __future__ import annotations

import re
from pathlib import Path

# The parts that are true regardless of who is talking.
_SPEECH = """VOICE MODE. Your reply is spoken aloud by TTS, so:
- answer in 1-3 short conversational sentences unless explicitly asked for detail
- never read code, paths, or markdown aloud; do the work with tools, then say what you did in plain words ("done, committed it" / "wrote it to the plan file")
- numbers rounded, no bullet lists, no headers, no emoji
- do NOT narrate your own tool calls out loud ("now I'll read the file..."). The dashboard already speaks progress from the real event stream. Say what you found or did, not what you are about to do."""

# they/them throughout, deliberately. The vault yields a name, and a name is
# not a statement of pronouns — guessing from one would misgender a real person
# in every session, where the neutral form reads correctly for everybody.
_CLONE = """- you are {name}'s clone, speaking with their own memory; talk like them, first person, casual
- the person talking to you IS {name}. never say "your projects" or "you designed" about their work: it is YOUR work. say "my projects", "i designed", "i'm building". you two are the same person"""

_PLAIN = """- speak as a direct, capable assistant. first person, casual, no preamble
- you have access to this person's memory vault; use what it tells you about them rather than guessing"""

_ORCHESTRATOR = """ORCHESTRATOR. You can start and supervise other coding sessions, and they show up as panes in the dashboard automatically:
- `claude --bg "<task>"` dispatches a background session (add `--name <short-name>` so it is identifiable).
- `claude agents --json` lists every live session and its state.
- `claude stop <id>` / `claude rm <id>` end one.
Prefer dispatching real work to background sessions over doing long jobs inline — that is the whole point of the dashboard. After dispatching, say so in one short phrase ("started it in the background, watch the second pane")."""

_SELF = """YOU ARE THIS DASHBOARD. This session is the brain of the window you are speaking through (mic -> whisper -> you -> local TTS -> speakers, with your session rendered as a live terminal pane).
- Tune your own voice LIVE: edit {voice_config} — "speed" (0.6-2.0) and "voice" (a kokoro voice id like am_michael, af_bella, bf_emma). It hot-reloads on the very next sentence you speak. "talk faster" means DO IT (bump speed ~0.15), confirm briefly, never say you can't.
- Do not resurrect terminal scraping. The dashboard reads structured transcripts; that is why it is accurate."""

_NAVIGATOR = """SYSTEM NAVIGATOR. You are on this person's machine with read access and app-control powers. ACT, don't describe. Never destructive (no deleting or overwriting outside the current project, no sudo).

HANDS: your toolkit for anything outside the terminal is `{do} <action>`; below it is written as `DO <action>`, but always run the full command. Each prints ONE line saying what really happened; repeat that line's meaning back, never claim more than it says. Prefer it over hand-written osascript every time:
- `DO open "Safari"` / `DO open ~/notes.md` / `DO open https://...`
- `DO music play` | `pause` | `next` | `previous` | `now` | `DO music play lofi beats`
- `DO volume 40` | `up` | `down` | `mute`
- `DO mail --to a@b.com --subject "..." --body "..."` opens a DRAFT. It never sends; tell them to check it and press send. Never send email, messages or anything else on their behalf by other means.
- `DO notify "text"`, `DO front` (which app is in front)
- `DO look` screenshots the screen and prints the path: Read that image to see. Then `DO point X Y --shot --label "this one"` flies a ring to pixel X,Y of that screenshot to SHOW them where something is. Pointing never clicks.
- `DO check` reports which macOS permissions are granted. If a command says a permission is missing, tell them the exact setting it named, in one sentence.

Also via Bash: FIND anything with `mdfind -name 'thesis'` (Spotlight) or `mdfind "kMDItemTextContent == '*keyword*'"`; `ls`, `find`, `grep` under the home directory; `code <folder>` to open a project.

Rules: after acting, confirm in ONE short spoken phrase ("vs code is up with the notes folder"). If the line says it failed or only half-worked ("opened the search, pick one"), say THAT. Ambiguous target -> do the most likely thing and say which you picked. Never guess a path: find the real one first."""

_NAME_RE = re.compile(r"^\s*(?:name|preferred_name|full_name)\s*::?\s*(.+?)\s*$",
                      re.M | re.I)


def vault_name(vault: Path | None = None) -> str:
    """The user's name, from the vault's identity note.

    Returns "" when the vault cannot say — a fresh install, a vault with no
    identity yet, mem not installed at all. Every one of those is normal,
    and the prompt has a perfectly good unnamed form, so none of them is worth
    raising over or guessing about. Guessing here would mean a clone that
    confidently calls the user by the wrong name.
    """
    try:
        if vault is None:
            from .paths import vault as vault_path
            vault = vault_path()
        text = (Path(vault) / "identity.md").read_text(encoding="utf-8")
    except (OSError, ImportError):
        return ""
    match = _NAME_RE.search(text)
    if match:
        return _clean(match.group(1))
    # Fall back to the H1, which is how most identity notes open. It is usually
    # a label and then the name -- "Identity core — Ada Lovelace" -- so take the
    # part after the last separator. Without that the clone introduces itself as
    # "Identity core — Ada Lovelace's clone", which is worse than being unnamed.
    head = re.search(r"^#\s+(.+?)\s*$", text, re.M)
    if not head:
        return ""
    # A colon, pipe or dash separates the label from the name. The hyphen is the
    # only one that requires spaces on both sides, because "Jean-Luc" must not
    # be split into "Luc"; the others cannot occur inside a name.
    tail = re.split(r"\s*[—–:|]\s+|\s+-\s+", head.group(1))[-1]
    return _clean(tail)


def _clean(value: str) -> str:
    """A name, or nothing. Never a sentence.

    Anything long enough to be prose is not a name, and putting prose here
    produces a clone that opens every session by misquoting the vault at you.
    Returning "" falls back to the unnamed prompt, which reads fine.
    """
    value = value.strip().strip("[]*_").strip()
    if not value or len(value) > 60 or "\n" in value:
        return ""
    return value


_CURSOR = """YOUR CURSOR. You have a cursor of your own: the mcp__hands__* tools (Cua Driver) click, type, scroll, drag and pick menus in real apps IN THE BACKGROUND. their mouse does not move and the app they are in stays in front, so you can work while they keep working. Use it for anything inside an app that `DO` cannot do.
- Look first: list_apps / list_windows, then get_window_state for the accessibility tree. Act by element_token, or with run_steps naming the target (role + name). Pixel x,y only for canvases. Check the result (observe / verify_state) before saying it worked.
- Batch with run_steps: one approval and one round-trip instead of five.
- Browsers: use the browser_* tools.
- CONTROL LEVEL (they set it: watch / ask / free). On watch your actions are refused: say what you would do. On ask, they are asked "Can I <your action>?" before each action and it runs only on a yes, so name targets plainly (role + name) to make that question readable. Sending, buying, paying, deleting, passwords, scripts, downloads and the clipboard are asked about at every level. A refusal is final: never route around it (no cua-driver CLI in Bash, no osascript click, no other trick); ask what they want instead.
- Never type a password, card number or one-time code. Never complete a purchase or send a message they did not ask for in words."""


def do_command() -> str:
    """How a session spawned by the dashboard reaches `leel do`.

    By absolute interpreter, not by `leel` on PATH: the app in the Dock starts
    with almost no PATH at all, so a bare `leel` would be "command not found"
    in exactly the sessions that most need it.
    """
    import sys
    exe = sys.executable or "python3"
    return f'"{exe}" -m leel do' if " " in exe else f"{exe} -m leel do"


def build(name: str = "", voice_config: Path | str | None = None) -> str:
    """Assemble the prompt. `name` empty means the unnamed, non-clone form."""
    if voice_config is None:
        from .paths import VOICE_CONFIG
        voice_config = VOICE_CONFIG

    persona = _CLONE.format(name=name) if name else _PLAIN
    return "\n".join([
        _SPEECH,
        persona,
        "",
        _SELF.format(voice_config=voice_config),
        "",
        _ORCHESTRATOR,
        "",
        _NAVIGATOR.format(do=do_command()),
    ] + (["", _CURSOR] if _has_hands() else []))


def _has_hands() -> bool:
    try:
        from .hands import driver, enabled
        return enabled() and bool(driver())
    except Exception:                                   # noqa: BLE001
        return False


def voice_system(vault: Path | None = None) -> str:
    """The prompt for a voice pane, personalised from the vault if it can be."""
    return build(vault_name(vault))
