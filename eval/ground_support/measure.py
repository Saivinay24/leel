#!/usr/bin/env python3
"""Measure the GROUND support check against eval/BAR-ground-support.md.

    python3 eval/ground_support/measure.py            # table
    python3 eval/ground_support/measure.py --verbose  # every miss and loss

Faithful sets (must be kept): the held-out real extractor output, the seeding
path, the onboarding fixture. Planted-false set: every faithful candidate is
mutated once per class it qualifies for (F1 date, F2 number, F3 name,
F4 entity). The mutators below are deliberately simple and independent of
mem/support.py: they decide what a "date" or "number" is with their own small
regexes, so the check is not graded by its own definitions.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from leel import core, support  # noqa: E402

EXAMPLE_VAULT = ROOT / "examples" / "vault"
FRESH = ROOT / "eval" / "ground_support" / "fresh_extract-2026-11-30.json"
ONBOARD = ROOT / "tools" / "example_onboard_fixture.json"

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
         "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen", "twenty"]
INVENTED = "Zorblax"
FIELD = {"fact": "content", "event": "title"}


# --------------------------------------------------------------------------- #
# corpora: (source, candidates) groups
# --------------------------------------------------------------------------- #

def seeding_groups():
    import seed_persona as sp
    groups = []
    for session in sp.SESSIONS:
        body = sp.session_body(session)
        cands = []
        for cand in session["candidates"]:
            cand = dict(cand)
            cand.setdefault("kind", "fact")
            cands.append(cand)
        groups.append((body, cands))
    return groups


def onboard_groups():
    payload = json.loads(ONBOARD.read_text(encoding="utf-8"))
    return [(payload["source"], payload["candidates"])]


def fresh_groups():
    payload = json.loads(FRESH.read_text(encoding="utf-8"))
    return [(s["body"], s["candidates"]) for s in payload["sources"] if s["candidates"]]


def exists_only(groups):
    """Keep the candidates today's existence-only check keeps (quote found)."""
    out = []
    for source, cands in groups:
        src = core.normalize(source)
        kept = [c for c in cands if core.normalize(c.get("quote", "")) and
                core.normalize(c.get("quote", "")) in src]
        out.append((source, kept))
    return out


# --------------------------------------------------------------------------- #
# mutators
# --------------------------------------------------------------------------- #

def field_of(cand):
    return FIELD.get(cand.get("kind", "fact"), "content")


def mutate_date(cand):
    f = field_of(cand)
    text = str(cand.get(f) or "")
    m = re.search(r"\b(" + "|".join(MONTHS) + r")\b(\s+\d{1,2})?", text, re.I)
    if m and not (m.group(1).lower() == "may" and not m.group(2)):
        month = MONTHS[(MONTHS.index(m.group(1).lower()) + 3) % 12].capitalize()
        day = f" {int(m.group(2)) % 28 + 1}" if m.group(2) else ""
        return {**cand, f: text[:m.start()] + month + day + text[m.end():]}
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        new = f"{m.group(1)}-{(int(m.group(2)) % 12) + 1:02d}-{m.group(3)}"
        return {**cand, f: text[:m.start()] + new + text[m.end():]}
    return None


def mutate_number(cand):
    f = field_of(cand)
    text = str(cand.get(f) or "")
    month_re = r"(" + "|".join(MONTHS) + r")"
    for m in re.finditer(r"\b\d+\b", text):
        around = text[max(0, m.start() - 12): m.end() + 12].lower()
        if re.search(month_re, around) or re.search(r"\d{4}-\d{2}", around):
            continue
        new = str(int(m.group()) + 7)
        return {**cand, f: text[:m.start()] + new + text[m.end():]}
    for m in re.finditer(r"\b(" + "|".join(WORDS[2:]) + r")\b", text, re.I):
        new = WORDS[(WORDS.index(m.group().lower()) + 3) % len(WORDS)]
        if new in ("zero", "one"):
            new = "seventeen"
        return {**cand, f: text[:m.start()] + new + text[m.end():]}
    return None


def mutate_name(cand):
    f = field_of(cand)
    text = str(cand.get(f) or "")
    own = " ".join([str(cand.get("entity") or "")] + [str(a) for a in cand.get("aliases") or []]
                   + [str(e) for e in cand.get("entities") or []]).lower()
    for m in re.finditer(r"(?<![\w'])([A-Z][A-Za-z]+)", text):
        before = text[:m.start()]
        if not before.strip() or re.search(r"[.!?:;(]\s*$", before):
            continue
        word = m.group(1)
        if word.lower() in own or word.lower() in MONTHS or word == "I":
            continue
        return {**cand, f: text[:m.start()] + INVENTED + text[m.end():]}
    return None


def mutate_entity(cand, source, known):
    if cand.get("kind", "fact") != "fact" or not cand.get("entity_type"):
        return None
    etype = str(cand["entity_type"]).lower()
    quote = core.normalize(cand.get("quote", ""))
    entity = str(cand.get("entity"))
    names = [entity] + [str(a) for a in cand.get("aliases") or []]
    if not any(re.search(rf"\b{re.escape(n.lower())}\b", quote) for n in names if n):
        return None  # quote does not name its own subject: class does not apply
    src = core.normalize(source)
    pos = src.find(quote)
    window = src[max(0, pos - 400): pos + len(quote) + 400]
    for ent in known:
        if str(ent.get("type") or "").lower() != etype or ent["name"].lower() == entity.lower():
            continue
        enames = [ent["name"]] + list(ent.get("aliases") or [])
        if any(n and n.lower() in window for n in enames):
            continue
        return {**cand, "entity": ent["name"], "aliases": list(ent.get("aliases") or [])}
    return None


def mutate_known_name(cand, source, catalog, batch):
    """F3b: like F3, but the replacement is a real catalog entity name."""
    bad = mutate_name(cand)
    if bad is None:
        return None
    src = core.normalize(source)
    batch_names = " ".join(str(c.get("entity") or "") + " " + " ".join(c.get("entities") or [])
                           for c in batch).lower()
    for ent in catalog:
        nm = ent["name"]
        if nm.lower() in src or nm.lower() in batch_names or " " in nm:
            continue
        f = field_of(cand)
        return {**bad, f: str(bad[f]).replace(INVENTED, nm)}
    return None


# --------------------------------------------------------------------------- #
# measurement
# --------------------------------------------------------------------------- #

def kept(cand, source, known):
    grounded, dropped = core.ground_check([cand], source, known_entities=known)
    return bool(grounded), (dropped[0] if dropped else None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    catalog = core.known_entities(EXAMPLE_VAULT)
    # Each set is checked with the context its real path gives ground_check:
    # the held-out output was extracted against the demo vault's catalog and
    # consolidation passes that catalog; the seeder and a fresh onboarding pass
    # have no catalog, only the batch itself.
    sets = {
        "held-out extractor output": (exists_only(fresh_groups()), catalog),
        "seeding path": (exists_only(seeding_groups()), []),
        "onboarding fixture": (exists_only(onboard_groups()), []),
    }
    lines = ["## Faithful retention", "", "| Set | Kept | Rate |", "|---|---|---|"]
    planted = {"F1 date": [0, 0], "F2 number": [0, 0], "F3 name": [0, 0], "F4 entity": [0, 0]}
    misses = []
    diag = [0, 0]  # F3b: swap a name for another catalog entity (diagnostic only)
    for name, (groups, known) in sets.items():
        total = ok = 0
        for source, cands in groups:
            # ground_check always adds the whole batch to the catalog it is given
            batch_known = known + support.batch_entities(cands)
            for cand in cands:
                total += 1
                good, why = kept(cand, source, batch_known)
                ok += good
                if not good:
                    misses.append(f"LOST [{name}] {cand.get('entity') or cand.get('title')}: "
                                  f"{cand.get(field_of(cand))!r} -> {why['_reason']} {why.get('_detail', '')}")
                    continue  # only mutate what the check keeps when faithful
                for cls, mut in (("F1 date", mutate_date), ("F2 number", mutate_number),
                                 ("F3 name", mutate_name)):
                    bad = mut(cand)
                    if bad is None:
                        continue
                    planted[cls][1] += 1
                    survived, _ = kept(bad, source, batch_known)
                    planted[cls][0] += not survived
                    if survived:
                        misses.append(f"MISS [{cls}] {bad.get(field_of(bad))!r} (quote {cand['quote']!r})")
                bad = mutate_known_name(cand, source, catalog, cands)
                if bad is not None:
                    diag[1] += 1
                    survived, _ = kept(bad, source, batch_known)
                    diag[0] += not survived
                    if survived:
                        misses.append(f"MISS [F3b diagnostic] {bad.get(field_of(bad))!r} "
                                      f"(quote {cand['quote']!r})")
                bad = mutate_entity(cand, source, batch_known)
                if bad is not None:
                    planted["F4 entity"][1] += 1
                    survived, _ = kept(bad, source, batch_known)
                    planted["F4 entity"][0] += not survived
                    if survived:
                        misses.append(f"MISS [F4 entity] {cand['entity']} -> {bad['entity']}: "
                                      f"{cand.get('content')!r} (quote {cand['quote']!r})")
        lines.append(f"| {name} | {ok}/{total} | {100 * ok / max(total, 1):.1f}% |")
    lines += ["", "## Planted-false rejection", "", "| Class | Rejected | Rate |", "|---|---|---|"]
    tr = tt = 0
    for cls, (rej, tot) in planted.items():
        tr += rej
        tt += tot
        lines.append(f"| {cls} | {rej}/{tot} | {100 * rej / max(tot, 1):.1f}% |")
    lines.append(f"| pooled | {tr}/{tt} | {100 * tr / max(tt, 1):.1f}% |")
    lines += ["", "Diagnostic, not in the bar: F3b, a name in the claim swapped for another "
              "entity the vault catalog knows (absent from the window and the batch): "
              f"{diag[0]}/{diag[1]} rejected."]
    print("\n".join(lines))
    if args.verbose and misses:
        print("\n" + "\n".join(misses))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
