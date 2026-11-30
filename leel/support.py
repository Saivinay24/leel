"""Support check: does the quote actually back the candidate?

The GROUND check proves a candidate's quote exists in the source. That alone
lets through a real quote carrying a false value ("we moved the launch to
April 2" filed as "launch is March 14") or a real quote about somebody else
filed under the wrong entity. This module closes those two holes
deterministically, stdlib only, no model call:

* **value**: every value-bearing token in the candidate's claim (dates and
  months, weekdays, numbers in digits or words, ordinals, and capitalized
  names) must appear in the quote or its immediate context window in the
  source. Values are normalized first, so "April 2", "2 April", "Apr 2nd" and
  "2026-04-02" are one date and "ten" and "10" are one number.
* **entity**: when the quote names another known entity of the same type
  and does not name the candidate's entity, the quote is about someone else,
  unless that other entity is plainly the object of the claim: the claim
  mentions it AND the candidate's own entity is named in the context window
  ("it pays for Tidewright" filed under Harbourlight, in a passage about the
  Harbourlight contract).

What is checked: a fact's ``content`` and an event's ``title``. An event's
``rationale`` (the why) and ``outcome`` (what came of it, often written with
hindsight: "still dormant as of July") routinely draw on the rest of the
session or later ones, so they are not held to the window.

What this does NOT catch (documented, not hidden): a false value that happens
to appear elsewhere in the same window, a wrong lowercase common word ("chose"
vs "rejected"), and negation flips. Those need semantics, not lexical support.
"""
from __future__ import annotations

import re

from .stem import stem

# Characters of source text on each side of the quote that count as its
# immediate context. Chosen on the dev sets (seeding path, onboarding fixture,
# verify fixtures): wide enough to cover the neighbouring turn of a short
# exchange, narrow enough that a value from an unrelated part of a long
# capture does not count.
WINDOW_CHARS = 400

REASON_VALUE = "quote does not support value"
# Words that never identify an entity on their own, even inside a name.
_NAME_STOP = {"the", "and", "for", "with", "from", "into", "our", "its", "his", "her"}
REASON_ENTITY = "quote does not support entity"

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}
# Abbreviations only count as a month next to a day number ("Mar 14"): alone,
# "mar", "jan" and friends are ordinary words or names.
_MONTH_ABBR = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_WEEKDAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "dozen": 12,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11,
    "twelfth": 12,
}

_WORD = re.compile(r"[A-Za-z][A-Za-z']*|\d+(?:[.,]\d+)*(?:st|nd|rd|th|am|pm|k|m)?", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_SLASH_ISO = re.compile(r"\b(\d{4})/(\d{1,2})/(\d{1,2})\b")
_CAP = re.compile(r"(?<![\w'])([A-Z][\w]*(?:'[\w]+)*)")
_SENTENCE_END = re.compile(r"[.!?:;(\[\"]\s*$")


# --------------------------------------------------------------------------- #
# normalization
# --------------------------------------------------------------------------- #

def _num(token: str):
    """Digits token -> number, else None. '2am', '10k', '1,200', '2nd' handled."""
    t = token.lower()
    mult = 1
    if t.endswith(("st", "nd", "rd", "th", "am", "pm")):
        t = t[:-2]
    elif t.endswith("k"):
        t, mult = t[:-1], 1000
    elif t.endswith("m"):
        t, mult = t[:-1], 1_000_000
    t = t.replace(",", "")
    try:
        value = float(t) * mult
    except ValueError:
        return None
    return int(value) if value == int(value) else value


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text or "")


def analyze(text: str) -> dict:
    """Value-bearing content of ``text``: dates, months, weekdays, numbers.

    Returns ``{"dates": [(y, m, d)...], "numbers": set, "date_numbers": set,
    "weekdays": set}``. ``numbers`` is every number in the text, including the
    ones inside dates; ``date_numbers`` are the ones a date consumed, so a
    claim's numbers can be checked without double-counting its date.
    """
    text = text or ""
    dates: list[tuple] = []
    numbers: set = set()
    date_numbers: set = set()

    for pattern in (_ISO, _SLASH_ISO):
        for match in pattern.finditer(text):
            y, m, d = (int(g) for g in match.groups())
            if 1 <= m <= 12 and 1 <= d <= 31:
                dates.append((y, m, d))
                numbers.update((y, m, d))
                date_numbers.update((y, m, d))
        text = pattern.sub(" ", text)

    toks = _tokens(text)
    low = [t.lower() for t in toks]
    used = [False] * len(toks)

    # spelled-out numbers, including compounds ("twenty six", "twenty-six",
    # "two hundred"). Hyphens were split by the tokenizer already.
    i = 0
    while i < len(low):
        w = low[i]
        if w in _UNITS or w in _TENS:
            value = _UNITS.get(w, _TENS.get(w))
            j = i + 1
            if w in _TENS and j < len(low) and low[j] in _UNITS and _UNITS[low[j]] < 10:
                value += _UNITS[low[j]]
                j += 1
            while j < len(low) and low[j] in _SCALES:
                value *= _SCALES[low[j]]
                j += 1
            numbers.add(value)
            for k in range(i, j):
                used[k] = True
            i = j
            continue
        if w in _ORDINALS:
            numbers.add(_ORDINALS[w])
            used[i] = True
        i += 1

    weekdays = {w for w in low if w in _WEEKDAYS}

    # month-anchored dates: "April 2", "2 April", "April 2nd, 2026",
    # "2nd of April", "April 2026", "April".
    for i, w in enumerate(low):
        month = _MONTHS.get(w)
        abbr = month is None and w.rstrip(".") in _MONTH_ABBR
        if abbr:
            month = _MONTH_ABBR[w.rstrip(".")]
        if month is None:
            continue
        day = year = None
        nxt = _num(toks[i + 1]) if i + 1 < len(toks) else None
        prev = _num(toks[i - 1]) if i >= 1 else None
        prev2 = _num(toks[i - 2]) if i >= 2 and low[i - 1] == "of" else None
        if isinstance(nxt, int) and 1 <= nxt <= 31:
            day = nxt
            used[i + 1] = True
            after = _num(toks[i + 2]) if i + 2 < len(toks) else None
            if isinstance(after, int) and 1900 <= after <= 2100:
                year = after
                used[i + 2] = True
        elif isinstance(nxt, int) and 1900 <= nxt <= 2100:
            year = nxt
            used[i + 1] = True
        elif isinstance(prev, int) and 1 <= prev <= 31:
            day = prev
            used[i - 1] = True
        elif isinstance(prev2, int) and 1 <= prev2 <= 31:
            day = prev2
            used[i - 2] = True
        if abbr and day is None:
            continue  # "mar" alone is not a month
        if day is None and year is None and w == "may":
            # "may" alone is far more often the verb; it still counts as a
            # month for the window side (lenient), never as a claim to check.
            dates.append((None, 5, None, "weak"))
            continue
        dates.append((year, month, day))
        for value in (day, year):
            if value is not None:
                date_numbers.add(value)

    for k, tok in enumerate(toks):
        value = _num(tok)
        if value is not None:
            numbers.add(value)
    return {"dates": dates, "numbers": numbers, "date_numbers": date_numbers,
            "weekdays": weekdays}


def _stems(text: str) -> set:
    out = set()
    for tok in _tokens(text):
        low = tok.lower()
        if low.endswith("'s"):
            low = low[:-2]
        low = low.strip("'")
        if low:
            out.add(stem(low))
            out.add(low)
    return out


def _flat(text: str) -> str:
    """Lowercase alphanumerics only, for compound names ('GDScript', 'Full-Time')."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _mentions(window_flat: str, name: str) -> bool:
    flat = _flat(name)
    return bool(flat) and re.search(rf"(?<![a-z0-9]){re.escape(flat)}(?![a-z0-9])",
                                    window_flat) is not None


def _names_of(entity: dict) -> list[str]:
    names = [entity.get("name") or ""] + [str(a) for a in (entity.get("aliases") or [])]
    return [n for n in names if n and n.strip()]


# --------------------------------------------------------------------------- #
# the check
# --------------------------------------------------------------------------- #

def claim_text(cand: dict) -> str:
    """The part of a candidate that asserts something checkable."""
    if cand.get("kind") == "event":
        return str(cand.get("title") or "")
    return str(cand.get("content") or "")


def prepare(source: str) -> tuple[str, str]:
    """Whitespace-collapsed source and its lowercase form, computed once per
    source rather than once per candidate (captures run to megabytes)."""
    src = re.sub(r"\s+", " ", source or "").strip()
    return src, src.lower()


def window_of(source: str, quote: str, prepared: tuple[str, str] | None = None) -> str | None:
    """The quote plus WINDOW_CHARS of source on each side, matched the same
    whitespace- and case-insensitive way the GROUND check matches. Returns the
    window in the source's normalized form, or None if the quote is absent."""
    src, low = prepared or prepare(source)
    q = re.sub(r"\s+", " ", quote or "").strip().lower()
    if not q:
        return None
    pos = low.find(q)
    if pos < 0:
        return None
    return src[max(0, pos - WINDOW_CHARS): pos + len(q) + WINDOW_CHARS]


def _date_supported(claim_date: tuple, window_dates: list[tuple]) -> bool:
    cy, cm, cd = claim_date[:3]
    for wd in window_dates:
        wy, wm, wdd = wd[:3]
        if cm != wm:
            continue
        if cd is not None and wdd != cd:
            continue
        if cy is not None and wy is not None and wy != cy:
            continue
        return True
    return False


def _capitalized(claim: str) -> list[str]:
    """Capitalized tokens that are not sentence-initial: names, products, acronyms."""
    out = []
    for match in _CAP.finditer(claim):
        before = claim[: match.start()]
        if not before.strip() or _SENTENCE_END.search(before):
            continue
        word = match.group(1)
        if word.lower().endswith("'s"):
            word = word[:-2]
        if word == "I" or word.startswith("I'"):
            continue
        low = word.lower().rstrip(".")
        if (low in _MONTHS or low in _MONTH_ABBR or low in _WEEKDAYS or low in _UNITS
                or low in _TENS or low in _ORDINALS or low in _SCALES):
            continue  # dates and numbers are checked by value, not as names
        out.append(word)
    return out


def check(cand: dict, source: str, known: list[dict],
          prepared: tuple[str, str] | None = None) -> tuple[bool, str, str]:
    """Return ``(supported, reason, detail)`` for a candidate whose quote is
    already known to exist in ``source``. ``prepared`` is ``prepare(source)``,
    passed in by a caller checking many candidates against one source."""
    quote = str(cand.get("quote") or "")
    window = window_of(source, quote, prepared)
    if window is None:  # caller only sends grounded candidates; be safe anyway
        return True, "", ""
    claim = claim_text(cand)
    if not claim.strip():
        return True, "", ""

    w = analyze(window)
    c = analyze(claim)
    missing: list[str] = []

    # dates and months
    for date in c["dates"]:
        if len(date) > 3:  # bare "may": too ambiguous to hold a claim to
            continue
        if not _date_supported(date, w["dates"]):
            y, m, d = date
            name = next(k for k, v in _MONTHS.items() if v == m)
            missing.append(" ".join(str(p) for p in (name, d, y) if p is not None))
    # weekdays
    for day in sorted(c["weekdays"] - w["weekdays"]):
        missing.append(day)
    # numbers not already consumed by a date in the claim
    for value in sorted(c["numbers"] - c["date_numbers"], key=str):
        if value not in w["numbers"]:
            missing.append(f"number {value}")

    # capitalized names
    window_flat = _flat(window)
    window_stems = _stems(window)
    own = " ".join(_names_of({"name": cand.get("entity"), "aliases": cand.get("aliases")})
                   + [str(e) for e in (cand.get("entities") or [])])
    own_flat = set(_flat(own).split())
    for word in _capitalized(claim):
        flat = _flat(word)
        parts = flat.split()
        if not parts:
            continue
        if all(p in own_flat for p in parts):
            continue
        if _mentions(window_flat, word) or flat.replace(" ", "") in window_flat.replace(" ", ""):
            continue
        if all(stem(p) in window_stems or p in window_stems for p in parts):
            continue
        entailed = False
        for ent in known:
            names = _names_of(ent)
            canonical = set(_flat(ent.get("name") or "").split())
            if not set(parts) <= set(_flat(" ".join(names)).split()):
                continue
            # A cross-reference to an entity this same extraction names (a
            # fact's subject or an event's linked entity) is not a free value:
            # "shelved to protect Tidewright" next to an event linking
            # Tidewright. Names only the vault catalog knows get no such pass.
            if ent.get("batch") and set(parts) <= canonical:
                entailed = True
                break
            # Entailed by another of its names in the window: "Coldwater
            # Interactive" in the claim, "coldwater" in the source. Only whole
            # names, aliases, or other words of the canonical name count, never
            # a word broken out of an alias phrase ("the" from "the game").
            if any(_mentions(window_flat, n) for n in names) or any(
                    len(p) > 2 and p not in _NAME_STOP and _mentions(window_flat, p)
                    for p in canonical - set(parts)):
                entailed = True
                break
        if not entailed:
            missing.append(word)

    if missing:
        return False, REASON_VALUE, "not in or near the quote: " + ", ".join(missing)

    # The quote is the evidence. When the quote itself states a date and the
    # claim states a date, at least one of the claim's must be one the quote
    # states; same for numbers. Without this, a false value that happens to
    # sit elsewhere in the window passes ("as of october" next to a quote
    # that says "as of july"). A claim may still add a value from the
    # context ("five months, down from nine" from a quote saying only "five").
    q = analyze(quote)
    claim_dates = [d for d in c["dates"] if len(d) == 3]
    quote_dates = [d for d in q["dates"] if len(d) == 3]
    if claim_dates and quote_dates and not any(
            _date_supported(d, quote_dates) or any(_date_supported(qd, [d]) for qd in quote_dates)
            for d in claim_dates):
        return False, REASON_VALUE, "the quote states a different date"
    claim_nums = c["numbers"] - c["date_numbers"]
    quote_nums = q["numbers"] - q["date_numbers"]
    if claim_nums and quote_nums and not (claim_nums & quote_nums):
        return False, REASON_VALUE, "the quote states a different number"

    # entity: the quote names another known entity of the same type, not this one
    etype = str(cand.get("entity_type") or "").lower()
    entity = cand.get("entity")
    if cand.get("kind", "fact") == "fact" and entity and etype:
        quote_flat = _flat(quote)
        own_names = _names_of({"name": entity, "aliases": cand.get("aliases")})
        own_names += [n for e in known if _flat(e.get("name") or "") == _flat(entity)
                      for n in _names_of(e)]
        if not any(_mentions(quote_flat, n) for n in own_names):
            claim_flat = _flat(claim)
            own_nearby = any(_mentions(window_flat, n) for n in own_names)
            for ent in known:
                if str(ent.get("type") or "").lower() != etype:
                    continue
                if _flat(ent.get("name") or "") == _flat(entity):
                    continue
                names = _names_of(ent)
                if not any(_mentions(quote_flat, n) for n in names):
                    continue
                is_object = own_nearby and any(_mentions(claim_flat, n) for n in names)
                if not is_object:
                    return (False, REASON_ENTITY,
                            f"the quote is about {ent.get('name')}, not {entity}")
    return True, "", ""


def batch_entities(candidates: list[dict]) -> list[dict]:
    """Entities a batch of candidates names: each fact's subject (with its type
    and aliases) and each event's linked entities (type unknown). Marked
    ``batch`` so the name check can tell them from catalog-only names."""
    out: dict[str, dict] = {}

    def add(name, etype="", aliases=()):
        key = _flat(str(name))
        if not key:
            return
        ent = out.setdefault(key, {"name": str(name), "type": etype, "aliases": [],
                                   "batch": True})
        if etype and not ent["type"]:
            ent["type"] = etype
        for alias in aliases or []:
            if alias not in ent["aliases"]:
                ent["aliases"].append(alias)

    for cand in candidates:
        if cand.get("kind", "fact") == "fact" and cand.get("entity"):
            add(cand["entity"], str(cand.get("entity_type") or ""), cand.get("aliases"))
        elif cand.get("kind") == "event":
            for name in cand.get("entities") or []:
                add(name)
    return list(out.values())
