#!/usr/bin/env python3
"""Caching extractor for eval/benchmark_e2e.py. Plugged in as MEM_EXTRACTOR_CMD,
so consolidation runs its real code path and only the model call is cached.

Reads the extraction prompt on stdin (the default extractor contract), prints
the model's text on stdout. The cache key is sha256(model + NUL + prompt), so a
change to consolidation, recall or scoring that leaves the prompt identical
costs zero model calls on a re-run.

Environment (set by benchmark_e2e.py, not by hand):
  MEM_E2E_CACHE    cache directory (gitignored)
  MEM_E2E_MODEL    model id passed to claude -p, part of the key
  MEM_E2E_LOG      jsonl log of every lookup (hit, miss, replay, call)
  MEM_E2E_MODE     "cached" (default: hit or call), "fresh" (always call),
                   "offline" (hit or fail, never call), "replay" (hit, else the
                   cached output for the same source id and chunk, else fail)
  MEM_E2E_HOME     HOME for claude -p (a temp dir holding only the copied
                   OAuth credential)
  CLAUDE_BIN       claude binary (default: claude on PATH)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SOURCE_RE = re.compile(r"^SOURCE_ID: (.+)$", re.M)


def log(event: dict) -> None:
    path = os.environ.get("MEM_E2E_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")


def chunk_tag(prompt: str) -> str:
    """Source id plus a hash of the conversation part of the prompt (everything
    after the catalog), so replay never hands one chunk's output to another."""
    m = SOURCE_RE.search(prompt)
    source = m.group(1).strip() if m else "?"
    log_part = prompt.split("CONVERSATION LOG:", 1)[-1]
    return f"{source}:{hashlib.sha256(log_part.encode()).hexdigest()[:16]}"


def call_claude(prompt: str, model: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["MEM_SKIP_HOOKS"] = "1"
    if os.environ.get("MEM_E2E_HOME"):
        env["HOME"] = os.environ["MEM_E2E_HOME"]
    cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", "--output-format", "json",
           "--no-session-persistence", "--settings", '{"disableAllHooks":true}',
           "--strict-mcp-config", "--tools", "", "--model", model]
    t0 = time.time()
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=env,
                       cwd=os.environ.get("MEM_E2E_HOME") or None, timeout=300)
    data = json.loads(p.stdout)
    if data.get("is_error"):
        raise RuntimeError(str(data.get("result"))[:300])
    usage = data.get("usage", {})
    return {"result": data.get("result", ""), "models": list(data.get("modelUsage", {})),
            "in": usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0),
            "out": usage.get("output_tokens", 0), "cost": data.get("total_cost_usd", 0),
            "s": round(time.time() - t0, 1)}


def main() -> int:
    prompt = sys.stdin.read()
    model = os.environ.get("MEM_E2E_MODEL", "claude-opus-5-5")
    mode = os.environ.get("MEM_E2E_MODE", "cached")
    cache = Path(os.environ["MEM_E2E_CACHE"])
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"{model}\0{prompt}".encode()).hexdigest()
    tag = chunk_tag(prompt)
    entry_path = cache / f"{key}.json"

    if mode != "fresh" and entry_path.exists():
        entry = json.loads(entry_path.read_text(encoding="utf-8"))
        log({"event": "hit", "key": key[:12], "tag": tag})
        print(entry["result"])
        return 0
    if mode == "replay":
        same = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(cache.glob("*.json"))]
        same = [e for e in same if e.get("tag") == tag and e.get("model") == model]
        if same:
            entry = max(same, key=lambda e: e.get("created", ""))
            log({"event": "replay", "key": key[:12], "tag": tag, "from": entry["key"][:12]})
            print(entry["result"])
            return 0
    if mode in ("offline", "replay"):
        log({"event": "miss", "key": key[:12], "tag": tag})
        sys.stderr.write(f"e2e cache miss for {tag} in {mode} mode; no model call made\n")
        return 5

    cap = int(os.environ.get("MEM_E2E_MAX_CALLS", "20"))
    logpath = os.environ.get("MEM_E2E_LOG")
    made = 0
    if logpath and os.path.exists(logpath):
        with open(logpath, encoding="utf-8") as f:
            made = sum(1 for line in f if '"event": "call"' in line)
    if made >= cap:
        log({"event": "capped", "key": key[:12], "tag": tag})
        sys.stderr.write(f"e2e model-call cap {cap} reached; no call made for {tag}\n")
        return 6

    try:
        got = call_claude(prompt, model)
    except Exception as exc:  # reported to consolidation as a failed source
        log({"event": "error", "key": key[:12], "tag": tag, "error": str(exc)[:300]})
        sys.stderr.write(f"claude -p failed: {exc}\n")
        return 4
    entry = {"key": key, "model": model, "tag": tag,
             "created": time.strftime("%Y-%m-%dT%H:%M:%S"), **got}
    entry_path.write_text(json.dumps(entry, indent=1), encoding="utf-8")
    log({"event": "call", "key": key[:12], "tag": tag, **{k: got[k] for k in
         ("models", "in", "out", "cost", "s")}})
    print(got["result"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
