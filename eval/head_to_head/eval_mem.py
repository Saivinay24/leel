"""Per-question Leel scoring (same evaluate()), on a temp copy, plus live-path latency.
usage: eval_mem.py WORKTREE VAULT OUT.json"""
import json, shutil, statistics, sys, tempfile, time
from pathlib import Path
WT, SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(WT / "eval")); sys.path.insert(0, str(WT))
from benchmark import evaluate
from leel import indexer as ix, recall as rc
tmp = Path(tempfile.mkdtemp()) / "vault"; shutil.copytree(SRC, tmp); ix.write_index(tmp)
qs = json.loads((WT / "eval/questions.json").read_text())["questions"]
rows = []
for q in qs:
    t0 = time.perf_counter(); block = rc.context_block(tmp, q["question"], k=5); t = time.perf_counter() - t0
    e = evaluate(block, q)
    rows.append({"id": q["id"], "type": q["type"], "phrasing": q.get("phrasing", "n/a"), "pass": e["passed"],
                 "leak": e["leaked"], "empty": not block, "chars": len(block), "t_ms": t * 1000})
OUT.write_text(json.dumps(rows, indent=1))
ts = [r["t_ms"] for r in rows]
print(f"pass {sum(r['pass'] for r in rows)}/{len(rows)}; latency median {statistics.median(ts):.1f} ms p95 {sorted(ts)[int(.95*len(ts))]:.1f}")
shutil.rmtree(tmp.parent)
