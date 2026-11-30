#!/bin/bash
# Leel live arm: one `leel consolidate` per session, in date order (mirrors the scheduled loop).
# usage: SB=<sandbox> WT=<repo> run_mem_live.sh
# expects $SB/corpus/mem/*.md (from build_corpus.py) and $SB/run/mem-live/vault with identity.md + now.md
set -u
V=$SB/run/mem-live/vault
mkdir -p "$V/episodic/sessions" "$SB/memhome"
for f in $(ls "$SB"/corpus/mem/*.md | sort); do
  cp "$f" "$V/episodic/sessions/"
  echo "== $(basename "$f")"
  env HOME="$SB/memhome" REAL_HOME="$HOME" MEM_DIR="$V" MEM_MEMORY=on PYTHONPATH="$WT" \
    H2H_LOG="$SB/run/calls.jsonl" \
    MEM_EXTRACTOR_CMD="/usr/bin/python3 $WT/eval/head_to_head/llm.py --tag mem" \
    python3 -m leel consolidate 2>&1 | grep -v "^  wrote:"
done
