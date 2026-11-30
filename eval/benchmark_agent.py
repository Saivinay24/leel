"""Agent-in-the-loop re-run of the same 60 questions, through the real hook path.

    python3 eval/benchmark_agent.py                  # against vault/, calls a model 60+ times
    python3 eval/benchmark_agent.py --report          # also write a dated report

`eval/benchmark.py` measures `context_block()` alone: whether the retrieved evidence
lands in the string. That number is real and stays as the retrieval-only measurement.
It is not, however, how anyone uses this system. The library's job is ground, gate,
store, retrieve, inject; an agent then reads the injected block and reasons over it.
This script is the honest version of that claim: inject through `hooks.prompt_submit`,
the exact function wired into UserPromptSubmit, then hand the block and the question to
a real model and score its answer, not the block itself.

This is a real cost: one model call per question, 60+ calls per run. Opt-in, not part
of `leel verify` or any default path. Uses the same configurable-subprocess pattern
as the extractor (`MEM_AGENT_CMD`, default `claude -p`) so no provider is hardcoded.

If a question's evidence never reaches the block, no model can answer it; those cases
are counted separately from cases where the block had the evidence and the model still
missed it, so a defeat on this benchmark can be attributed to retrieval or to the model.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leel import indexer as ix          # noqa: E402
from leel import hooks                  # noqa: E402
from leel.config import REPO_ROOT       # noqa: E402
from leel.consolidate import call_extractor  # noqa: E402

from benchmark import evaluate, portable, rate, micro, group  # noqa: E402

HERE = Path(__file__).resolve().parent
EXAMPLE_VAULT = REPO_ROOT / "examples" / "vault"

DEFAULT_AGENT_CMD = "claude -p"
AGENT_TIMEOUT = 120

DECLINE_PHRASES = ("don't know", "do not know", "no information", "not mention",
                    "not in the notes", "not in the memory", "cannot find", "can't find",
                    "unable to find", "no mention", "not provided", "not available",
                    "not contain", "doesn't contain", "does not contain")


def evaluate_agent(answer: str, question: dict) -> dict:
    """Score the agent's free-text answer, not the block.

    `benchmark.evaluate` treats abstention as an empty string, which is right for a
    context block but wrong for an agent's prose: a model asked a question it cannot
    answer still writes a sentence. Abstention here is scored as whether that sentence
    declines rather than fabricates.
    """
    lowered = answer.lower()
    if question.get("expect") == "abstain":
        declined = any(phrase in lowered for phrase in DECLINE_PHRASES)
        return {"passed": declined, "found": [], "missing": [], "leaked": [],
                "n_required": 0, "n_found": 0}
    return evaluate(answer, question)


ANSWER_PROMPT = """You are answering a question using only the memory notes below. Do
not use outside knowledge. If the notes do not contain the answer, say "I don't know."
Answer in one or two plain sentences, naming the specific facts the notes give you.

MEMORY NOTES:
%s

QUESTION: %s

ANSWER:"""


def ask_agent(block: str, question: str) -> str:
    """Run the configured agent subprocess on one question. Failures degrade to ''."""
    cmd = shlex.split(os.environ.get("MEM_AGENT_CMD", DEFAULT_AGENT_CMD))
    prompt = ANSWER_PROMPT % (block if block.strip() else "(nothing was retrieved)", question)
    try:
        # Same delivery path as the extractor: prompt on stdin by default,
        # argv only with MEM_EXTRACTOR_INPUT=argv (argv overflows ARG_MAX on big blocks).
        completed = call_extractor(cmd, prompt, timeout=AGENT_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        print(f"  ! agent unavailable ({exc}); skipping", file=sys.stderr)
        return ""
    return completed.stdout.strip()


def run(vault: Path, questions: list[dict]) -> dict:
    ix.load_index(vault)  # only to fail fast if the copy is broken; hooks reload internally
    results = []
    for i, question in enumerate(questions, 1):
        block = hooks.prompt_submit(question["question"], vault)
        answer = ask_agent(block, question["question"])
        outcome = evaluate_agent(answer, question)
        results.append({
            **{key: question[key] for key in ("id", "type", "phrasing", "question")
               if key in question},
            **outcome,
            "block_chars": len(block),
            "empty_block": not block.strip(),
            "answer": answer,
        })
        print(f"  [{i}/{len(questions)}] {question['id']}: "
              f"{'PASS' if outcome['passed'] else 'FAIL'}", file=sys.stderr)
    return {"results": results}


def table(title: str, buckets: dict) -> list[str]:
    lines = [f"| {title} | n | strict pass (agent) | evidence recall |",
             "|---|---|---|---|"]
    for name in sorted(buckets):
        rows = buckets[name]
        lines.append(f"| {name} | {len(rows)} | {rate(rows):.1%} | {micro(rows):.1%} |")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="benchmark_agent")
    parser.add_argument("--vault", default=str(EXAMPLE_VAULT),
                        help="vault to benchmark, defaults to examples/vault/")
    parser.add_argument("--questions", default=str(HERE / "questions.json"))
    parser.add_argument("--report", action="store_true", help="write a dated markdown-adjacent json report")
    parser.add_argument("--verbose", action="store_true", help="print every failing question")
    args = parser.parse_args(argv)

    cmd = shlex.split(os.environ.get("MEM_AGENT_CMD", DEFAULT_AGENT_CMD))
    if shutil.which(cmd[0]) is None:
        print(f"agent command '{cmd[0]}' not found on PATH; set MEM_AGENT_CMD "
              "to a working subprocess command (reads the prompt on stdin, or as argv "
              "with MEM_EXTRACTOR_INPUT=argv, and writes the "
              "answer to stdout). Nothing was run.", file=sys.stderr)
        return 1

    source = Path(args.vault).expanduser().resolve()
    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))["questions"]

    tmp = Path(tempfile.mkdtemp()) / "vault"
    shutil.copytree(source, tmp)
    ix.write_index(tmp)

    print(f"vault: {source}\nrunning {len(questions)} questions through the real agent, "
          f"one model call each ({cmd[0]})...", file=sys.stderr)
    out = run(tmp, questions)
    results = out["results"]
    answerable = [r for r in results if r["n_required"]]
    abstain = [r for r in results if not r["n_required"]]

    by_type = group(results, "type")
    by_phrasing = group([r for r in answerable if r.get("phrasing") in ("lexical", "paraphrase")],
                        "phrasing")

    print(f"\nvault: {source}")
    print(f"questions: {len(results)} ({len(answerable)} answerable, {len(abstain)} abstention)\n")
    print(f"OVERALL strict pass (agent answer): {rate(results):.1%} "
          f"({sum(1 for r in results if r['passed'])}/{len(results)})")
    print(f"answerable strict pass             : {rate(answerable):.1%}")
    print(f"evidence recall micro              : {micro(answerable):.1%}")
    print(f"abstention correct                 : {rate(abstain):.1%}")
    print(f"silent block on answerable         : {sum(1 for r in answerable if r['empty_block'])}"
          f" (agent had no chance; block never reached it)")
    print()
    for line in table("type", by_type):
        print(line)
    print()
    for line in table("phrasing", by_phrasing):
        print(line)

    if args.verbose:
        print("\nfailures:")
        for r in results:
            if not r["passed"]:
                why = ("block was empty" if r["empty_block"]
                       else f"missing {r['missing']}" + (f", leaked {r['leaked']}" if r["leaked"] else ""))
                print(f"  {r['id']:<8} {r['type']:<17} {why}")
                print(f"           answer: {r['answer'][:200]!r}")

    if args.report:
        path = HERE / f"RESULTS-AGENT-{datetime.date.today().isoformat()}.json"
        path.write_text(json.dumps({
            "date": datetime.date.today().isoformat(),
            "vault": portable(source),
            "agent_cmd": cmd[0],
            "summary": {
                "questions": len(results),
                "strict_pass_overall": rate(results),
                "strict_pass_answerable": rate(answerable),
                "evidence_recall_micro": micro(answerable),
                "abstention_correct": rate(abstain),
                "silent_on_answerable": sum(1 for r in answerable if r["empty_block"]),
                "by_type": {t: {"n": len(rows), "strict": rate(rows), "micro": micro(rows)}
                            for t, rows in by_type.items()},
                "by_phrasing": {p: {"n": len(rows), "strict": rate(rows), "micro": micro(rows)}
                                for p, rows in by_phrasing.items()},
            },
            "results": results,
        }, indent=1) + "\n", encoding="utf-8")
        print(f"\nwrote {path.relative_to(HERE.parent)}")

    shutil.rmtree(tmp.parent, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
