#!/usr/bin/env python3
"""Thin claude -p wrapper used by BOTH systems in the head-to-head.
Logs every call (who, model, tokens, cost) to $H2H_LOG; prints the model text on stdout.
usage: llm.py [--model M] [--system S] [--tag T] PROMPT   (or PROMPT on stdin)"""
import json, os, subprocess, sys, time, argparse
ap = argparse.ArgumentParser()
ap.add_argument("--model"); ap.add_argument("--system"); ap.add_argument("--tag", default="mem")
ap.add_argument("prompt", nargs="?")
a = ap.parse_args()
prompt = a.prompt if a.prompt is not None else sys.stdin.read()
cap = int(os.environ.get("H2H_CAP", "60"))
log = os.environ.get("H2H_LOG", "/dev/null")
n = sum(1 for _ in open(log)) if os.path.exists(log) else 0
if n >= cap:
    sys.stderr.write(f"H2H cap {cap} reached\n"); sys.exit(3)
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
if os.environ.get("REAL_HOME"): env["HOME"] = os.environ["REAL_HOME"]  # auth only; hooks off, no session saved
cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", "--output-format", "json", "--no-session-persistence",
       "--settings", '{"disableAllHooks":true}', "--strict-mcp-config", "--tools", ""]
if a.model: cmd += ["--model", a.model]
if a.system: cmd += ["--system-prompt", a.system]
t0 = time.time()
p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=env,
                   cwd=os.environ.get("H2H_CWD", "/tmp"), timeout=300)
dt = time.time() - t0
try:
    d = json.loads(p.stdout)
except Exception:
    sys.stderr.write(p.stdout[:500] + p.stderr[:500]); sys.exit(2)
u = d.get("usage", {})
with open(log, "a") as f:
    f.write(json.dumps({"tag": a.tag, "models": list(d.get("modelUsage", {}).keys()),
        "in": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
        "out": u.get("output_tokens", 0), "cost": d.get("total_cost_usd", 0), "s": round(dt, 1),
        "err": d.get("is_error")}) + "\n")
if d.get("is_error"):
    sys.stderr.write(str(d.get("result"))); sys.exit(4)
print(d.get("result", ""))
