#!/usr/bin/env python3
"""End-to-end benchmark: raw sessions -> real write path -> the same scorer.

    python3 eval/benchmark_e2e.py              # cached extractor outputs, calls only on a miss
    python3 eval/benchmark_e2e.py --offline    # never call the model; a miss fails that source
    python3 eval/benchmark_e2e.py --fresh      # re-extract every session (about 15 claude -p calls)

`eval/benchmark.py` scores `examples/vault`, which the seeder builds from
hand-written candidates. That measures retrieval on a curated graph. This
script measures the product: what a user gets when the extractor, not a person,
turns their sessions into memory.

Pipeline, all real code, nothing hand-placed:

  1. the 15 raw demo sessions (`tools/seed_persona.py` SESSIONS, turns only; its
     hand-written `candidates` are never read) are written as Claude Code JSONL
     transcripts, one per session, with their real dates;
  2. each is captured with `leel.capture.write_session` (the Stop-hook code);
  3. `python3 -m leel consolidate` runs once per session in date order (the
     scheduled pass, with its lock, GROUND, REJECT and supersession), with the
     extractor command pointed at `eval/e2e_extractor.py`, a caching wrapper
     around `claude -p`;
  4. the vault is indexed and scored with `eval/benchmark.py`'s `run()` and
     `evaluate()`, unchanged.

Two numbers are reported. The full set (60) and the raw-evidence subset: every
abstention question plus every answerable question whose evidence strings all
appear in the raw session text after normalization (lowercase, whitespace
collapsed). The subset is computed here, by that rule, never by hand. The rest
carry wording the seeder's author wrote, which no write path is obliged to echo.

Model calls happen only in step 3 and only on a cache miss. Each call runs with
`ANTHROPIC_API_KEY` unset, `MEM_SKIP_HOOKS=1`, hooks disabled, and `HOME` set to
a temp directory that holds nothing but the Claude OAuth credential copied from
the login keychain (or from `~/.claude/.credentials.json`). The temp directory
is removed at the end with `shutil.rmtree`.

The extractor is a sampled model: a `--fresh` run is a new sample and can score
differently with no code change. To measure a consolidation or retrieval change,
re-run against the cache (`--offline`), which replays identical extractor output.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(HERE))

from benchmark import run as score_vault           # noqa: E402
from leel import capture, indexer                     # noqa: E402
from seed_persona import SESSIONS                    # noqa: E402

DEFAULT_CACHE = HERE / "e2e_cache"
DEFAULT_MODEL = "claude-opus-5-5"
CWD = "/work/nadia"
REPLACED = re.compile(r"\b(replac\w*|instead of|no longer|rather than|not|"
                      r"(?:down|up|dropped|fell|rose|moved|slipped|changed|went|shifted) from|"
                      r"from\b.*\bto)\b")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def raw_text() -> str:
    """Normalized text of every raw turn, the only thing a write path ever sees."""
    return norm(" ".join(text for s in SESSIONS for _, text in s["turns"]))


def raw_grounded(question: dict, raw: str) -> bool:
    """The subset rule. Abstentions are always in; an answerable question is in
    only when every must_include string is present in the raw text."""
    if question.get("expect") == "abstain":
        return True
    return all(norm(m) in raw for m in question.get("must_include", []))


def write_transcript(directory: Path, session: dict) -> Path:
    """One Claude Code JSONL transcript per session, same turns, same date."""
    sid = str(uuid.UUID(session["id"] + "0" * 24))
    rows, parent = [], None
    for i, (role, text) in enumerate(session["turns"]):
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{sid}/{i}"))
        content = text if role == "user" else [{"type": "text", "text": text}]
        rows.append({"type": role, "uuid": u, "parentUuid": parent, "sessionId": sid,
                     "cwd": CWD, "timestamp": f"{session['date']}T12:{i:02d}:00.000Z",
                     "message": {"role": role, "content": content}})
        parent = u
    path = directory / f"{sid}.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def install_credential(home: Path) -> bool:
    """Copy the Claude OAuth credential into the temp HOME. Read-only on the source."""
    target = home / ".claude" / ".credentials.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    secret = ""
    try:
        secret = subprocess.run(
            ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
            capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    if not secret:
        real = Path.home() / ".claude" / ".credentials.json"
        if real.exists():
            secret = real.read_text(encoding="utf-8").strip()
    if not secret:
        return False
    target.write_text(secret, encoding="utf-8")
    os.chmod(target, 0o600)
    return True


def classify(question: dict, result: dict, raw: str, notes: str) -> str:
    """Failure cause, same buckets as eval/head_to_head/diag.py."""
    if question.get("expect") == "abstain":
        return "abstention: spoke when it should be silent"
    if result["leaked"]:
        return "stale value in block"
    musts = [m.lower() for m in question["must_include"]]
    if not all(norm(m) in raw for m in musts):
        return "wording: evidence not verbatim in raw sessions"
    if not all(m in notes for m in musts):
        return "extraction: evidence never written to a note"
    return "retrieval/gate: in notes, not in block" + (
        " (silent)" if result["empty_block"] else " (wrong notes)")


def summarize(rows: list[dict]) -> dict:
    passed = sum(1 for r in rows if r["passed"])
    return {"n": len(rows), "passed": passed}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="benchmark_e2e", description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--fresh", action="store_true", help="re-extract every session (model calls)")
    mode.add_argument("--offline", action="store_true", help="never call the model; a cache miss fails that source")
    mode.add_argument("--replay", action="store_true",
                      help="like --offline, but a prompt that changed only in its entity catalog "
                           "replays the cached output for the same source and chunk (labeled)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"extractor model (default {DEFAULT_MODEL})")
    ap.add_argument("--cache", default=str(DEFAULT_CACHE), help="cache directory (gitignored)")
    ap.add_argument("--max-calls", type=int, default=20, help="hard cap on model calls this run")
    ap.add_argument("--questions", default=str(HERE / "questions.json"))
    ap.add_argument("--keep", help="copy the built vault here for inspection")
    ap.add_argument("--json", help="write per-question results here")
    ap.add_argument("--verbose", action="store_true", help="print every failure with its cause")
    args = ap.parse_args(argv)

    run_mode = "fresh" if args.fresh else "offline" if args.offline else \
        "replay" if args.replay else "cached"
    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))["questions"]
    raw = raw_text()

    tmp = Path(tempfile.mkdtemp(prefix="mem-e2e-"))
    try:
        home, vault, transcripts = tmp / "home", tmp / "vault", tmp / "transcripts"
        for d in (home, vault, transcripts):
            d.mkdir(parents=True)
        for name in ("identity.md", "now.md"):
            shutil.copy2(REPO / "examples" / "vault" / name, vault / name)
        if run_mode in ("fresh", "cached") and not install_credential(home):
            print("! no Claude credential found; cache misses will fail", file=sys.stderr)

        calls_log = tmp / "calls.jsonl"
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        env.update({
            "HOME": str(home), "MEM_DIR": str(vault), "MEM_SKIP_HOOKS": "1",
            "MEM_PASS_TRIGGER": "e2e", "PYTHONPATH": str(REPO),
            "MEM_EXTRACTOR_CMD": f"{shlex.quote(sys.executable)} {shlex.quote(str(HERE / 'e2e_extractor.py'))}",
            "MEM_E2E_CACHE": str(Path(args.cache).resolve()), "MEM_E2E_MODEL": args.model,
            "MEM_E2E_LOG": str(calls_log), "MEM_E2E_MODE": run_mode, "MEM_E2E_HOME": str(home),
            "MEM_E2E_MAX_CALLS": str(args.max_calls),
        })
        totals = {"kept": 0, "rejected": 0, "ungrounded": 0, "failed": []}
        for session in sorted(SESSIONS, key=lambda s: (s["date"], s["id"])):
            transcript = write_transcript(transcripts, session)
            captured = capture.write_session(vault, str(transcript), session["project"], session["id"])
            p = subprocess.run([sys.executable, "-m", "leel", "consolidate"], env=env,
                               capture_output=True, text=True, cwd=str(tmp), timeout=900)
            out = p.stdout + p.stderr
            m = re.search(r"kept (\d+), rejected (\d+), ungrounded (\d+)", out)
            if m:
                for k, v in zip(("kept", "rejected", "ungrounded"), m.groups()):
                    totals[k] += int(v)
            failed = re.findall(r"FAILED: (\S+):", out)
            print(f"  {captured.name if captured else session['id']}: "
                  + (m.group(0) if m else "no summary") + (f"  FAILED {failed}" if failed else ""))
            if args.verbose:
                for line in out.splitlines():
                    if any(w in line for w in ("UNGROUNDED", "REJECT", "superseded", "stale across")):
                        print("     " + line.strip())

        # Failed sources stay unconsolidated and are retried by the next pass,
        # exactly like the real loop; what counts is what is still pending at the end.
        from leel import consolidate as cons
        totals["failed"] = [path.stem for path, _ in cons.pending_sources(vault)]
        indexer.write_index(vault)
        results = score_vault(vault, questions)["results"]
        notes = " ".join(p.read_text(encoding="utf-8").lower() for p in vault.rglob("*.md")
                         if "sessions" not in p.parts and p.name not in ("identity.md", "now.md"))
        by_id = {q["id"]: q for q in questions}
        for r in results:
            q = by_id[r["id"]]
            r["raw_grounded"] = raw_grounded(q, raw)
            r["cause"] = None if r["passed"] else classify(q, r, raw, notes)

        # Diagnostic only (the score above is untouched): where does a leaked
        # string sit? A block line that names the old value AS replaced ("tide
        # track, replacing the old flood every three turns") is not a stale value
        # presented as current, but evaluate() counts it the same way.
        from leel import recall as rc
        for r in results:
            if not r["leaked"]:
                continue
            block = rc.context_block(vault, by_id[r["id"]]["question"], k=5)
            lines = [ln.strip() for ln in block.splitlines()
                     if any(x in ln.lower() for x in r["leaked"])]
            r["leak_lines"] = lines
            r["leak_kind"] = ("current fact names the old value as replaced"
                              if lines and all(REPLACED.search(ln.lower()) for ln in lines)
                              else "stale value shown as current")

        subset = [r for r in results if r["raw_grounded"]]
        leaks = [r["id"] for r in results if r["leaked"]]
        n_ku = sum(1 for r in results if r.get("type") == "knowledge-update")
        abst = [r for r in results if not r["n_required"]]
        answerable = [r for r in results if r["n_required"]]

        events = [json.loads(line) for line in calls_log.read_text().splitlines()] \
            if calls_log.exists() else []
        count = {e: sum(1 for x in events if x["event"] == e)
                 for e in ("hit", "call", "replay", "miss", "error", "capped")}
        cost = sum(x.get("cost", 0) for x in events if x["event"] == "call")

        f, s = summarize(results), summarize(subset)
        print(f"\nmode {run_mode}, model {args.model}")
        print(f"extractor: {count['hit']} cache hits, {count['call']} model calls (${cost:.3f}), "
              f"{count['replay']} replayed against a changed catalog, {count['miss']} misses, "
              f"{count['error']} errors, {count['capped']} capped")
        print(f"write path: kept {totals['kept']}, rejected {totals['rejected']}, "
              f"ungrounded {totals['ungrounded']}, failed sources {len(totals['failed'])}")
        print(f"\nFULL SET             : {f['passed']}/{f['n']}")
        print(f"RAW-EVIDENCE SUBSET  : {s['passed']}/{s['n']}  "
              f"(abstentions + answerable questions whose evidence is verbatim in the raw sessions)")
        print(f"stale value leaked   : {len(leaks)} of {n_ku} knowledge-update questions"
              + (f" ({', '.join(leaks)})" if leaks else ""))
        for r in results:
            if r["leaked"]:
                print(f"  {r['id']}: {r['leak_kind']}")
                if args.verbose:
                    for ln in r["leak_lines"]:
                        print(f"      {ln[:200]}")
        print(f"abstention correct   : {sum(r['passed'] for r in abst)}/{len(abst)}")
        print(f"silent on answerable : {sum(1 for r in answerable if r['empty_block'])}")
        for ph in ("lexical", "paraphrase"):
            rows = [r for r in results if r.get("phrasing") == ph]
            print(f"{ph:<21}: {sum(r['passed'] for r in rows)}/{len(rows)}")
        causes: dict[str, list[str]] = {}
        for r in results:
            if r["cause"]:
                causes.setdefault(r["cause"], []).append(r["id"])
        print("\nfailures by cause:")
        for c, ids in sorted(causes.items()):
            print(f"  {len(ids):>2} {c}: {' '.join(ids)}")

        if args.keep:
            dest = Path(args.keep).expanduser().resolve()
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(vault, dest)
            print(f"\nvault kept at {dest}")
        if args.json:
            Path(args.json).write_text(json.dumps({
                "mode": run_mode, "model": args.model, "extractor": count, "cost_usd": cost,
                "write_path": totals, "full": f, "subset": s, "leaks": leaks,
                "results": results}, indent=1) + "\n", encoding="utf-8")
        failed_any = bool(totals["failed"])
        if failed_any:
            print(f"\n! {len(totals['failed'])} source(s) failed extraction; the score above "
                  f"is for a partial vault", file=sys.stderr)
        return 2 if failed_any else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
