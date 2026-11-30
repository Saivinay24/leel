"""Score agentcairn with Leel's evaluate() (evidence substrings in the block handed to the agent).
Surfaces: hook = UserPromptSubmit auto-recall block (the live path, defaults k=3, scope=project);
mcp = the MCP `recall` tool (k=5 default), notes serialized with their validity status.
usage: eval_cairn.py WORKTREE ARMDIR"""
import json, statistics, sys, time
from pathlib import Path
WT, ARM = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(WT / "eval")); sys.path.insert(0, str(WT))
from benchmark import evaluate
from cairn import recall_hook, paths
from cairn.mcp import tools
vault = ARM / "vault"
idx = str(paths.index_for(None, vault))
qs = json.loads((WT / "eval/questions.json").read_text())["questions"]
rows = []
for q in qs:
    t0 = time.perf_counter()
    out = recall_hook.run(json.dumps({"prompt": q["question"], "cwd": "/work/nadia"}), vault=vault)
    t_hook = time.perf_counter() - t0
    block = json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""
    t0 = time.perf_counter()
    res = tools.recall_tool(idx, q["question"], k=5, project="nadia")
    t_mcp = time.perf_counter() - t0
    notes = res["notes"]
    mcp_block = "\n\n".join(f"[{n['validity'].get('status') if isinstance(n.get('validity'), dict) else n.get('validity')}] {n.get('title')}\n{n.get('text') or ''}" for n in notes)
    current_text = "\n".join((n.get("text") or "") for n in notes
                             if (n["validity"].get("status") if isinstance(n.get("validity"), dict) else n.get("validity")) == "current").lower()
    eh, em = evaluate(block, q), evaluate(mcp_block, q)
    rows.append({"id": q["id"], "type": q["type"], "phrasing": q.get("phrasing", "n/a"),
                 "hook": eh["passed"], "hook_leak": eh["leaked"], "hook_chars": len(block), "hook_empty": not block,
                 "mcp": em["passed"], "mcp_leak": em["leaked"],
                 "mcp_leak_as_current": [s for s in em["leaked"] if s in current_text],
                 "t_hook_ms": t_hook * 1000, "t_mcp_ms": t_mcp * 1000})
(ARM / "eval.json").write_text(json.dumps(rows, indent=1))
def rate(rs, key): return f"{sum(r[key] for r in rs)}/{len(rs)}"
groups = {}
for r in rows:
    groups.setdefault(r["type"], []).append(r)
    if r["phrasing"] in ("lexical", "paraphrase"):
        groups.setdefault("phr:" + r["phrasing"], []).append(r)
print("overall hook", rate(rows, "hook"), " mcp", rate(rows, "mcp"))
ans = [r for r in rows if r["type"] != "abstention"]
print("answerable hook", rate(ans, "hook"), " mcp", rate(ans, "mcp"))
for g in sorted(groups):
    print(f"  {g:<18} hook {rate(groups[g],'hook'):>6}  mcp {rate(groups[g],'mcp'):>6}")
ku = groups.get("knowledge-update", [])
print("stale leaks (hook, unlabeled):", sum(1 for r in ku if r["hook_leak"]), "/", len(ku))
print("stale leaks (mcp, any):", sum(1 for r in ku if r["mcp_leak"]), " (mcp, in a note labeled current):", sum(1 for r in ku if r["mcp_leak_as_current"]))
print("silent on answerable (hook):", sum(1 for r in ans if r["hook_empty"]))
th = [r["t_hook_ms"] for r in rows[1:]]; tm = [r["t_mcp_ms"] for r in rows[1:]]
print(f"latency in-process warm: hook median {statistics.median(th):.0f} ms p95 {sorted(th)[int(.95*len(th))]:.0f}; mcp median {statistics.median(tm):.0f} ms p95 {sorted(tm)[int(.95*len(tm))]:.0f}; first(cold) hook {rows[0]['t_hook_ms']:.0f} ms")
nb = [r["hook_chars"] for r in rows if r["hook_chars"]]
print(f"mean hook block chars {statistics.mean(nb):.0f}")
