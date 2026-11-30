"""Run the LongMemEval / LoCoMo style question set against the vault.

    python3 eval/benchmark.py                       # against vault/
    python3 eval/benchmark.py --vault /path/to/x    # against anything else
    python3 eval/benchmark.py --report              # also write a dated report

What is under test is `recall.context_block(vault, question)`: the literal string
an agent would receive before answering. Not the ranker, not the index, not the
notes. If a fact is in the vault but does not make it into that string, the agent
does not have it, and this harness scores it as a miss.

There is no model in the loop and no judge. A question passes when every required
evidence substring is present in the block and no forbidden one is. That measures
strictly less than the published benchmarks do (they score an LLM's final answer)
and it is stated that way in the report, because a retrieval number dressed up as
a QA number is exactly the kind of claim this repository exists to avoid.

The run copies the vault to a temp directory first. `context_block` appends to
`access.jsonl`, which the maintenance pass later turns into salience changes, so
benchmarking in place would let the measurement modify the thing measured.
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leel import indexer as ix          # noqa: E402
from leel import recall as rc           # noqa: E402
from leel.config import REPO_ROOT       # noqa: E402

HERE = Path(__file__).resolve().parent
EXAMPLE_VAULT = REPO_ROOT / "examples" / "vault"


def evaluate(block: str, question: dict) -> dict:
    lowered = block.lower()
    if question.get("expect") == "abstain":
        passed = block.strip() == ""
        return {"passed": passed, "found": [], "missing": [], "leaked": [],
                "n_required": 0, "n_found": 0}

    required = [s.lower() for s in question.get("must_include", [])]
    forbidden = [s.lower() for s in question.get("must_not_include", [])]
    found = [s for s in required if s in lowered]
    leaked = [s for s in forbidden if s in lowered]
    return {
        "passed": len(found) == len(required) and not leaked,
        "found": found,
        "missing": [s for s in required if s not in lowered],
        "leaked": leaked,
        "n_required": len(required),
        "n_found": len(found),
    }


def portable(path: Path) -> str:
    """A vault path fit to be committed.

    Results files are checked in, and an absolute path bakes the machine that ran
    the benchmark (and its user account) into a public artifact. Relative to the
    repository when it lives here, bare name otherwise.
    """
    try:
        return path.relative_to(HERE.parent).as_posix()
    except ValueError:
        return path.name


def corpus_size(vault: Path) -> int:
    """Characters an agent would carry if it simply pasted the whole graph in."""
    return sum(len(p.read_text(encoding="utf-8"))
               for p in vault.rglob("*.md") if "archive" not in p.parts)


def retrieved_notes(vault: Path, index: dict, question: str, k: int) -> str:
    """Full text of everything retrieval surfaced, block policy aside.

    Scored separately from the injection block so a failure can be attributed.
    If the evidence is missing from both, retrieval did not find it. If it is in
    the notes but not the block, retrieval worked and the injection policy chose
    not to show it, which is a different problem with a different fix.
    """
    hits = rc.score(index, question, k)
    if not hits:
        return ""
    seen, text = set(), []
    for hit in hits + rc.expand(index, hits):
        if hit["stem"] in seen:
            continue
        seen.add(hit["stem"])
        path = vault / hit["path"]
        if path.exists():
            text.append(path.read_text(encoding="utf-8"))
    return "\n".join(text)


def run(vault: Path, questions: list[dict], k: int = 5) -> dict:
    index = ix.load_index(vault)
    results = []
    for question in questions:
        block = rc.context_block(vault, question["question"], k=k)
        outcome = evaluate(block, question)
        notes = evaluate(retrieved_notes(vault, index, question["question"], k), question)
        results.append({
            **{key: question[key] for key in ("id", "type", "phrasing", "question")
               if key in question},
            **outcome,
            "notes_passed": notes["passed"],
            "notes_n_found": notes["n_found"],
            "block_chars": len(block),
            "empty_block": not block.strip(),
        })
    return {"results": results}


def group(results: list[dict], key: str) -> dict:
    out: dict[str, list[dict]] = {}
    for r in results:
        out.setdefault(r.get(key, "n/a"), []).append(r)
    return out


def rate(rows: list[dict]) -> float:
    return sum(1 for r in rows if r["passed"]) / len(rows) if rows else 0.0


def micro(rows: list[dict]) -> float:
    required = sum(r["n_required"] for r in rows)
    return sum(r["n_found"] for r in rows) / required if required else 0.0


def note_rate(rows: list[dict]) -> float:
    return sum(1 for r in rows if r["notes_passed"]) / len(rows) if rows else 0.0


def table(title: str, buckets: dict) -> list[str]:
    lines = [f"| {title} | n | strict pass (block) | evidence recall | present in retrieved notes |",
             "|---|---|---|---|---|"]
    for name in sorted(buckets):
        rows = buckets[name]
        lines.append(f"| {name} | {len(rows)} | {rate(rows):.1%} "
                     f"| {micro(rows):.1%} | {note_rate(rows):.1%} |")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="benchmark")
    parser.add_argument("--vault", default=str(EXAMPLE_VAULT),
                        help="vault to benchmark, defaults to examples/vault/")
    parser.add_argument("--questions", default=str(HERE / "questions.json"))
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--report", action="store_true", help="write a dated markdown report")
    parser.add_argument("--verbose", action="store_true", help="print every failing question")
    parser.add_argument("--legacy-gate", action="store_true",
                        help="reproduce the pre-fix baseline: gate on rank 1, count "
                             "question words against coverage")
    args = parser.parse_args(argv)

    if args.legacy_gate:
        rc.GATE_ON_TOP_HIT_ONLY = True
        rc.FUNCTION_WORDS = frozenset()
        print("[legacy gate: pre-fix behaviour]")

    source = Path(args.vault).expanduser().resolve()
    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))["questions"]

    tmp = Path(tempfile.mkdtemp()) / "vault"
    shutil.copytree(source, tmp)
    ix.write_index(tmp)

    out = run(tmp, questions, k=args.k)
    results = out["results"]
    answerable = [r for r in results if r["n_required"]]
    abstain = [r for r in results if not r["n_required"]]
    injected = [r["block_chars"] for r in answerable if not r["empty_block"]]

    by_type = group(results, "type")
    by_phrasing = group([r for r in answerable if r.get("phrasing") in ("lexical", "paraphrase")],
                        "phrasing")

    print(f"vault: {source}")
    print(f"questions: {len(results)} ({len(answerable)} answerable, {len(abstain)} abstention)\n")
    print(f"OVERALL strict pass   : {rate(results):.1%} ({sum(1 for r in results if r['passed'])}/{len(results)})")
    print(f"answerable strict pass: {rate(answerable):.1%}")
    print(f"evidence recall micro : {micro(answerable):.1%}")
    print(f"abstention correct    : {rate(abstain):.1%}")
    print(f"stale value leaked    : {sum(1 for r in results if r['leaked'])} of "
          f"{sum(1 for r in results if r.get('type') == 'knowledge-update')} knowledge-update questions")
    print(f"silent on answerable  : {sum(1 for r in answerable if r['empty_block'])}")
    print(f"evidence in the notes : {note_rate(answerable):.1%}  "
          f"(retrieval found it; the block may still have withheld it)")
    withheld = [r for r in answerable if r["notes_passed"] and not r["passed"]]
    print(f"  of which withheld   : {len(withheld)} "
          f"({', '.join(sorted({r['type'] for r in withheld})) or 'none'})")
    print()
    for line in table("type", by_type):
        print(line)
    print()
    for line in table("phrasing", by_phrasing):
        print(line)
    print()
    mean_block = sum(injected) / len(injected) if injected else 0
    full = corpus_size(tmp)
    print(f"mean injected block: {mean_block:.0f} chars (~{mean_block / 4:.0f} tokens)")
    print(f"whole corpus       : {full} chars (~{full / 4:.0f} tokens)")
    print(f"context reduction  : {1 - (mean_block / full):.1%}")

    if args.verbose:
        print("\nfailures:")
        for r in results:
            if not r["passed"]:
                why = ("returned nothing" if r["empty_block"]
                       else f"missing {r['missing']}" + (f", leaked {r['leaked']}" if r["leaked"] else ""))
                print(f"  {r['id']:<8} {r['type']:<17} {why}")

    if args.report:
        suffix = "-legacy" if args.legacy_gate else ""
        path = HERE / f"RESULTS-{datetime.date.today().isoformat()}{suffix}.json"
        path.write_text(json.dumps({
            "date": datetime.date.today().isoformat(),
            "vault": portable(source),
            "k": args.k,
            "legacy_gate": args.legacy_gate,
            "summary": {
                "questions": len(results),
                "strict_pass_overall": rate(results),
                "strict_pass_answerable": rate(answerable),
                "evidence_recall_micro": micro(answerable),
                "abstention_correct": rate(abstain),
                "silent_on_answerable": sum(1 for r in answerable if r["empty_block"]),
                "stale_leaks": sum(1 for r in results if r["leaked"]),
                "evidence_in_retrieved_notes": note_rate(answerable),
                "by_type": {t: {"n": len(rows), "strict": rate(rows), "micro": micro(rows),
                                "in_notes": note_rate(rows)}
                            for t, rows in by_type.items()},
                "by_phrasing": {p: {"n": len(rows), "strict": rate(rows), "micro": micro(rows),
                                    "in_notes": note_rate(rows)}
                                for p, rows in by_phrasing.items()},
                "mean_block_chars": mean_block,
                "corpus_chars": full,
            },
            "results": results,
        }, indent=1) + "\n", encoding="utf-8")
        print(f"\nwrote {path.relative_to(HERE.parent)}")

    shutil.rmtree(tmp.parent, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
