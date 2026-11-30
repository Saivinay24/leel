"""Cross-entity supersession: an explicit update closes a stale value that was
filed on a different entity.

Supersession in ``core.apply_fact`` compares keys inside one entity. That stops
working when the extractor files the same real-world slot on two entities, which
a real extractor does: "nine months of runway" went onto a project as
``funding`` in April, and in July "runway is five months now, not nine" went onto
a ``Financial runway`` goal as ``status``. The July fact was written, the April
fact stayed under Current facts, and recall showed both as true.

This module fires only on explicit evidence, all of which must hold:

1. **The new fact's quote states an update.** The quote (verbatim and already
   GROUND-checked, never the model's own content) names a replaced value with a
   marker: "five months now, not nine", "down from nine", "from June to
   October", "no longer nine", "instead of nine", "rather than nine". The value
   after the marker is the OLD value. Only quantities (numbers in digits or
   words) and month names count; free-form states are out of scope, because a
   bare word after "not" is far too often not a replaced value.
2. **The old value is in the old fact, in the same slot.** A live fact on
   another entity states that old value, with the same unit when the quote
   gives one ("nine months", not "nine cards"), and does not already state the
   new value.
3. **The two entities are linked.** The old fact's text names the new fact's
   entity (by name or alias: "Runway is nine months of savings" names the
   ``runway`` goal), or the new fact's quote names the old fact's entity. Two
   unrelated entities that happen to hold the same number never touch.
4. **The old fact is not newer** than the update.

When all four hold, the old bullet is closed exactly like a within-entity
supersession: ``valid_to`` set to the update's ``valid_from``, moved to
``## History`` with ``[superseded]``, plus ``superseded_by`` naming the entity
and key that replaced it and ``superseded_in`` naming the source. Nothing is
deleted. Deterministic, stdlib only, no model call.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import support

# Markers whose next value token is the value being replaced.
_MARKERS = (
    r"\bnot\b", r"\bno longer\b", r"\binstead of\b", r"\brather than\b",
    r"\b(?:down|up|dropped|fell|rose|moved|slipped|changed|went|pushed|shifted)\s+from\b",
    r"\bfrom\b(?=[^.;!?]*\bto\b)",
)
_MARKER_RE = re.compile("|".join(f"(?:{m})" for m in _MARKERS))
_TOKEN = re.compile(r"[a-z]+|\d+(?:[.,]\d+)*")
_FILLER = {"the", "a", "an", "about", "around", "roughly", "only", "just", "even",
           "anymore", "any", "more", "than", "at", "of", "in", "on", "by", "my", "our"}
_UNIT_STOP = {"now", "and", "but", "or", "not", "to", "from", "anymore", "any", "more",
              "is", "are", "was", "were", "the", "a", "an", "it", "that", "this", "so",
              "than", "then", "of", "in", "on", "at", "by", "for", "with"}


def _value(token: str):
    """('num', n) for a number word or digits, ('month', m) for a month name."""
    t = token.lower()
    if t in support._MONTHS:
        return ("month", support._MONTHS[t])
    if t in support._UNITS:
        return ("num", support._UNITS[t])
    if t in support._TENS:
        return ("num", support._TENS[t])
    if t[:1].isdigit():
        n = support._num(t)
        if n is not None:
            return ("num", n)
    return None


def _unit_word(tokens: list[str], i: int) -> str | None:
    """The noun right after a value token ("nine months" -> "months")."""
    if i + 1 < len(tokens) and tokens[i + 1].isalpha() and tokens[i + 1] not in _UNIT_STOP:
        return tokens[i + 1]
    return None


def _unit_stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def updates_in(quote: str) -> list[dict]:
    """Replaced values the quote states explicitly.

    Returns ``[{"old": value, "unit": str|None, "new": [values]}]``. ``unit``
    is the noun after the old value, else after the first other value in the
    quote ("five months now, not nine" -> unit "months"). ``new`` is every other
    value in the quote, used to skip an old fact that already says the new one.
    """
    text = (quote or "").lower()
    tokens = [m.group(0) for m in _TOKEN.finditer(text)]
    starts = [m.start() for m in _TOKEN.finditer(text)]
    values = [(i, _value(t)) for i, t in enumerate(tokens)]
    values = [(i, v) for i, v in values if v is not None]
    out = []
    for marker in _MARKER_RE.finditer(text):
        # the first token after the marker, skipping filler words
        j = next((k for k, s in enumerate(starts) if s >= marker.end()), None)
        while j is not None and j < len(tokens) and tokens[j] in _FILLER:
            j += 1
        if j is None or j >= len(tokens):
            continue
        old = _value(tokens[j])
        if old is None:
            continue
        others = [(i, v) for i, v in values if i != j and v != old]
        unit = _unit_word(tokens, j)
        if unit is None and old[0] == "num":
            unit = next((u for i, _ in others if (u := _unit_word(tokens, i))), None)
        out.append({"old": old, "unit": unit, "new": [v for _, v in others]})
    return out


def _states(text: str, value: tuple, unit: str | None) -> bool:
    """Does ``text`` state ``value`` (with ``unit`` right after it, if given)?"""
    tokens = [m.group(0) for m in _TOKEN.finditer((text or "").lower())]
    for i, t in enumerate(tokens):
        if _value(t) != value:
            continue
        if value[0] == "month" or unit is None:
            return True
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if nxt and _unit_stem(nxt) == _unit_stem(unit):
            return True
    return False


def _names(path: Path, frontmatter: dict, body: str) -> list[str]:
    title = body.splitlines()[0].lstrip("# ").strip() if body.strip() else path.stem
    aliases = frontmatter.get("aliases") or []
    if not isinstance(aliases, list):
        aliases = [aliases]
    return [n for n in [title] + [str(a) for a in aliases] if n and n.strip()]


def _mentions_any(text: str, names: list[str]) -> bool:
    flat = support._flat(text)
    return any(support._mentions(flat, n) for n in names)


def apply(vault: Path, entity_path: Path, candidate: dict) -> list[str]:
    """Close stale values on OTHER entities that ``candidate`` explicitly updates.

    Called by ``core.apply_fact`` after the candidate is written. Returns one
    log line per closed bullet (empty when nothing qualified).
    """
    from . import core
    from .config import ENTITY_FOLDERS

    updates = updates_in(candidate.get("quote", ""))
    if not updates:
        return []
    vault = Path(vault)
    entity_path = Path(entity_path)
    fm_new, body_new = core.read_note(entity_path)
    new_names = _names(entity_path, fm_new, body_new)
    quote = candidate.get("quote", "")
    valid_from = candidate.get("valid_from") or core.today()
    key = candidate.get("key") or ""
    provenance = candidate.get("provenance", "")

    log = []
    for folder in ENTITY_FOLDERS:
        directory = vault / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if path.resolve() == entity_path.resolve():
                continue
            frontmatter, body = core.read_note(path)
            other_names = _names(path, frontmatter, body)
            quote_names_other = _mentions_any(quote, other_names)
            current, cstart, cend = core.section(body, "## Current facts")
            if cstart == -1:
                continue
            closing = []
            for line in current:
                match = core.FACT_RE.match(line.strip())
                if not match:
                    continue
                text = match.group("rest")
                old_from = re.search(r"valid_from: ([\d-]+)", text)
                if old_from and old_from.group(1) > valid_from:
                    continue                                       # rule 4
                if not (quote_names_other or _mentions_any(text, new_names)):
                    continue                                       # rule 3
                for update in updates:
                    if not _states(text, update["old"], update["unit"]):
                        continue                                   # rule 2
                    if any(_states(text, v, update["unit"]) for v in update["new"]):
                        continue
                    closing.append(line)
                    break
            if not closing:
                continue
            kept = [l for l in current if l.strip() and l not in closing]
            body = core._splice(body, cstart, cend, kept)
            history, hstart, hend = core.section(body, "## History")
            closed = []
            for line in closing:
                by = f", superseded_by: [[{core.link_target(entity_path)}]] {key}"
                if provenance:
                    by += f", superseded_in: [[{provenance}]]"
                bullet = line.strip().replace("(valid_from:", f"(valid_to: {valid_from}, valid_from:", 1)
                if bullet.endswith(")"):
                    bullet = bullet[:-1] + by + ")"
                closed.append(bullet + " [superseded]")
                log.append(f"closed {path.name}[{core.FACT_RE.match(line.strip()).group('key')}] "
                           f"(stale across entities, updated on {entity_path.name}[{key}])")
            if hstart == -1:
                body = body.rstrip("\n") + "\n\n## History\n\n" + "\n".join(closed) + "\n"
            else:
                body = core._splice(body, hstart, hend, [h for h in history if h.strip()] + closed)
            frontmatter["updated"] = core.today()
            core.write_note(path, frontmatter, body)
    return log
