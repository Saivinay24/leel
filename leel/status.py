"""``leel status``, ``leel remember`` and ``leel why``: the plugin's slash commands.

Each one is a thin, model-free CLI so the slash command in ``commands/`` can
stay a one-liner and the same answer is available from a terminal:

    /leel:status    -> leel status      last pass, pending, failures, switch, vault
    /leel:remember  -> leel remember    append to the inbox; recallable next prompt
    /leel:why       -> leel why         why the last prompt did or did not get a block
    /leel:off, /leel:on -> leel memory off|on
"""
from __future__ import annotations

import datetime
import json
import sys
import time
from pathlib import Path

from .config import vault_path


def _ago(ts) -> str:
    if not ts:
        return "never"
    from .autopass import human, iso
    delta = max(0, time.time() - float(ts))
    return f"{iso(ts)} ({human(delta) if delta >= 60 else f'{int(delta)}s'} ago)"


def render_status(snap: dict) -> str:
    from .autopass import human
    lines = [f"vault        {snap['vault']}",
             f"memory       {snap['switch']}",
             f"auto pass    every {human(snap['interval'])}"
             + ("" if snap["interval"] else " (set one: leel autopass every 2h)")]
    pending = snap["pending"]
    lines.append(f"pending      {pending} capture(s) waiting for consolidation"
                 + (f", {snap['provisional']} remembered item(s) recallable now as provisional"
                    if snap.get("provisional") else ""))
    run = snap.get("running")
    if run:
        lines.append(f"running      yes, pid {run.get('pid')} since {_ago(run.get('started'))}"
                     f" ({run.get('trigger') or 'unknown trigger'})")
    last = snap.get("last") or {}
    if last:
        verdict = "ok" if last.get("ok") else "FAILED"
        lines.append(f"last pass    {_ago(last.get('finished'))}, {verdict}, "
                     f"by {last.get('trigger') or '?'}: kept {last.get('kept', 0)}, "
                     f"rejected {last.get('rejected', 0)}, ungrounded {last.get('ungrounded', 0)}, "
                     f"failed sources {len(last.get('failed_sources') or [])}")
        for item in (last.get("failed_sources") or [])[:5]:
            lines.append(f"               FAILED {item.get('source')}: {str(item.get('reason'))[:120]}")
        if last.get("error"):
            lines.append(f"               error: {str(last['error'])[:200]}")
    else:
        lines.append("last pass    none recorded yet")
    lines.append(f"last success {_ago(snap.get('last_success'))}")
    lines.append(f"next         {'due now (starts at the next session start)' if snap['due'] else snap['due_reason']}")
    lines.append(f"log          {snap['log']}")
    problems = snap.get("problems") or []
    if problems:
        lines.append("")
        for p in problems:
            lines.append(f"{'FAIL' if p['level'] == 'bad' else 'WARN'} {p['name']}: {p['detail']}")
            lines.append(f"     -> {p['fix']}")
    else:
        lines.append("\nno problems")
    return "\n".join(lines)


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        prog="leel status",
        description="the consolidation loop at a glance: last pass, pending, failures")
    parser.add_argument("--json", action="store_true", help="print the raw snapshot")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    from .autopass import snapshot
    snap = snapshot(vault_path())
    if args.json:
        print(json.dumps(snap, indent=1, default=str))
    else:
        print(render_status(snap))
    # Informational, so always 0: `leel doctor` is the command with a verdict,
    # and a slash command's `!` line should never look like it crashed.
    return 0


# ------------------------------------------------------------------ remember

def main_remember(argv=None) -> int:
    """``leel remember <text>`` (or the text on stdin). Same path as MCP remember."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print("usage: leel remember <text>      (or pipe the text on stdin)\n\n"
              "Writes it to the vault inbox. It is recallable from the next prompt\n"
              "as PROVISIONAL, and becomes a lasting fact only if the next\n"
              "consolidation pass grounds it and the reject gate keeps it.")
        return 0
    if args and args[0] == "--":
        args = args[1:]
    text = " ".join(args).strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("nothing to remember (give the text as arguments or on stdin)", file=sys.stderr)
        return 2
    from .capture import write_manual_summary
    vault = vault_path()
    path = write_manual_summary(vault, text)
    print(f"noted in {path.relative_to(vault) if path.is_relative_to(vault) else path}. "
          "Recallable now as provisional; it becomes lasting memory only if the next "
          "consolidation pass grounds it and the reject gate keeps it.")
    return 0


# ----------------------------------------------------------------------- why

def why(record: dict | None = None) -> str:
    from .autopass import state_root
    from .hooks import LAST_PROMPT
    if record is None:
        try:
            record = json.loads((state_root() / LAST_PROMPT).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ("No prompt recorded yet. Send a normal message (not a slash command) "
                    "in a session with Leel on, then ask again.")
    prompt = str(record.get("prompt") or "")
    when = datetime.datetime.fromtimestamp(float(record.get("ts") or 0)).strftime("%Y-%m-%d %H:%M:%S")
    out = [f"last prompt ({when}, session {str(record.get('session_id') or '?')[:8]}):",
           f"  {prompt[:300]!r}"]
    decision = str(record.get("decision") or "")
    if decision != "retrieval":
        out.append(f"no recall block: {decision}.")
        return "\n".join(out)

    from .indexer import load_index
    from .recall import (MIN_QUERY_COVERAGE, MIN_RAW_RELEVANCE, explain, provisional_hits,
                         provisional_nodes)
    vault = Path(record.get("vault") or vault_path())
    index = load_index(vault)
    report = explain(index, prompt)
    injected = int(record.get("injected") or 0)
    out.append(f"block injected: {'yes, ' + str(injected) + ' chars' if injected else 'no'}"
               + (" (included provisional items)" if record.get("provisional") else ""))
    stage = report["stage"]
    reason = {
        "no-lexical-hit": "no note in the vault shares a word with it",
        "idf-mass-gate": f"best match too weak (raw relevance {report['best_raw_relevance']} "
                         f"< {MIN_RAW_RELEVANCE})",
        "coverage-gate": f"too many of its topic words are unknown to the vault (coverage "
                         f"{report['coverage']} < {MIN_QUERY_COVERAGE}; unknown: "
                         f"{', '.join(report['unknown_tokens'][:8])})",
        "passed-gates": "passed both silence gates",
    }[stage]
    out.append(f"graph: {stage}: {reason}")
    if stage == "passed-gates" and not injected:
        out.append("  every matching fact had already been sent earlier in this session "
                   "(per-session dedup), so nothing new was worth sending")
    if report["ranked"]:
        out.append("  ranked: " + ", ".join(f"{s} ({r})" for s, r, _ in report["ranked"][:5]))
    prov = provisional_nodes(vault)
    if prov:
        hits = provisional_hits(index, prompt, prov)
        out.append(f"provisional: {len(prov)} unconsolidated remember(s); "
                   f"{len(hits)} cleared the gates"
                   + (": " + ", ".join(h["stem"] for h in hits[:3]) if hits else ""))
    out.append("(note: the vault may have changed since that prompt; this re-scores it now)")
    out.append("raw detail: leel recall --explain " + json.dumps(prompt[:200]))
    return "\n".join(out)


def main_why(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print("usage: leel why\n\nExplain why the last prompt did or did not get a "
              "recall block (which gate, which notes).")
        return 0
    print(why())
    return 0
