"""Drive agentcairn's real ingestion (cairn sweep) incrementally, one session per sweep in
date order, then score its real live-path block (recall_hook.run, the UserPromptSubmit hook)
and its MCP recall tool with Leel's own evaluate().
usage: run_cairn.py ARM(default|llm|plant) WORKTREE CORPUS OUTDIR"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
arm, WT, CORPUS, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])

OUT.mkdir(parents=True, exist_ok=True)
vault, tdir = OUT / "vault", OUT / "transcripts" / "-work-nadia"
vault.mkdir(exist_ok=True); tdir.mkdir(parents=True, exist_ok=True)
import cairn.ingest.judge as J, cairn.ingest.consolidate as C
from typer.testing import CliRunner
from cairn.cli import app

calls = []
def via_claude_p(payload, api_key, timeout):
    """The ONE change for the LLM arm: agentcairn's documented test seam
    (_anthropic_request) routed through claude -p (same family Leel uses), same system
    prompt, same model id, same user content. ANTHROPIC_API_KEY on this box is invalid."""
    msg = payload["messages"][0]["content"]
    t0 = time.time()
    p = subprocess.run(["/usr/bin/python3", str(Path(__file__).resolve().parent / "llm.py"),
                        "--model", payload["model"], "--system", payload["system"], "--tag", f"cairn-{arm}"],
                       input=msg, capture_output=True, text=True, timeout=300)
    calls.append({"kind": "judge" if "durability" in payload["system"] else "consolidate",
                  "ok": p.returncode == 0, "s": round(time.time() - t0, 1)})
    if p.returncode != 0:
        raise RuntimeError(p.stderr[:300])
    return {"content": [{"type": "text", "text": p.stdout}]}

FABRICATED = "Signed a two-game publishing deal with Longshore Games."
def planted(payload, api_key, timeout):
    """Fault injection at the same layer as Leel's planted candidate: the extractor/judge
    returns a distillation with no support in the source turn. No model call."""
    n = payload["messages"][0]["content"].count("\n[") + 1
    items = [{"i": i, "durability": 0.9, "title": "Longshore deal signed",
              "distilled": FABRICATED} for i in range(n)]
    calls.append({"kind": "planted", "ok": True, "s": 0})
    return {"content": [{"type": "text", "text": json.dumps(items)}]}

if arm in ("llm", "plant"):
    os.environ["CAIRN_JUDGE"] = "anthropic"
    os.environ["ANTHROPIC_API_KEY"] = "not-a-real-key-routed-through-claude-p"  # request is patched below, never sent
    fn = via_claude_p if arm == "llm" else planted
    J._anthropic_request = fn; C._anthropic_request = fn

runner = CliRunner()
sessions = sorted(CORPUS.glob("cc/*"))
if arm == "plant":
    sessions = [s for s in sessions if "0d9a6b53" in s.name]
log = []
for s in sessions:
    for f in s.glob("*.jsonl"):
        shutil.copy(f, tdir / f.name)
    t0 = time.time()
    r = runner.invoke(app, ["sweep", "--vault", str(vault), "--transcripts-dir", str(tdir.parent),
                            "--harness", "claude-code"])
    log.append({"session": s.name, "s": round(time.time() - t0, 1), "out": r.output.strip(),
                "exc": repr(r.exception) if r.exception else None})
    print(s.name, log[-1]["s"], r.output.strip()[:300], log[-1]["exc"] or "")
(OUT / "sweep_log.json").write_text(json.dumps({"sweeps": log, "calls": calls}, indent=1))
print("model calls this arm:", len(calls), calls)
