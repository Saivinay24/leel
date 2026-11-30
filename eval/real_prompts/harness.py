"""Real-prompt eval: is the live injection block relevant, or silent?

    python3 eval/real_prompts/harness.py run    --data DIR [--tag NAME]
    python3 eval/real_prompts/harness.py judge  --data DIR [--batch 5] [--max-calls N]
    python3 eval/real_prompts/harness.py score  --data DIR --tag NAME [--split test|dev|all]
    python3 eval/real_prompts/harness.py gold   --data DIR            # agreement vs hand labels

The demo benchmark (eval/benchmark.py) asks clean questions. Real prompts are
mostly instructions, corrections, acknowledgements, pasted logs and harness
notifications, and the demo set never sees any of them. This harness runs the
LIVE path (`hooks.prompt_submit`, the exact string a user-level hook would
print) over a sample of real prompts and scores the block against blind
relevance labels.

PRIVACY. The prompts and the vault are personal. Nothing under DIR is ever
committed. DIR holds:

    sample.json          [{"id", "text", "class"}]          the prompts
    vault/               a COPY of the real vault (never the original)
    labels.json          {"<id>": {"should_speak": bool, "notes": {"<note path>": bool}}}
    gold.json            same shape, hand labels for a subset
    runs/<tag>.json      per-prompt injected note paths for one system variant

Only aggregate numbers leave DIR (the `score` output, pasted into a report).

Labels come from a blind judge: a separate `claude -p` call that sees the
prompt and a shuffled list of candidate notes, nothing about which system or
variant produced them. Candidates for a prompt are the union of every note any
run has injected for it, plus what the live path would inject with both
silence gates switched off (so "should it have spoken" is judged against what
the vault could actually offer). Labels are cached per (prompt, note) and only
missing pairs are sent, so measuring a new variant costs calls only for notes
it newly surfaces.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from leel import hooks                      # noqa: E402
from leel import indexer as ix              # noqa: E402
from leel import recall as rc               # noqa: E402

HEADER = re.compile(r"^\[(?P<type>[^\]]+)\] (?P<title>.*?)(?: \(linked from (?P<via>[^)]+)\))?$")
PROMPT_CHARS = 1500     # what the judge sees of a long paste
FACT_CHARS = 220


def split_of(pid: str) -> str:
    """Stable dev/test split by hash. Diagnosis looks at dev only; the bar is
    judged on test, so a fix tuned to the prompts it was diagnosed on shows up
    as a dev/test gap instead of a headline number."""
    return "dev" if int(hashlib.sha1(pid.encode()).hexdigest(), 16) % 2 == 0 else "test"


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def block_notes(block: str, index: dict) -> list[str]:
    """Map an injected block back to notes via its chunk headers.

    Notes are keyed by vault-relative PATH, not stem: a real vault can hold the
    same stem in two folders (a person and a project both called "me"), and
    keying by stem silently merged their labels."""
    by_title: dict[tuple[str, str], str] = {}
    for node in index["nodes"]:
        by_title.setdefault((node["type"], node["title"]), node["path"])
    stems = []
    for line in block.splitlines():
        m = HEADER.match(line)
        if m and (m["type"], m["title"]) in by_title:
            stems.append(by_title[(m["type"], m["title"])])
    return stems


def temp_vault(data: Path) -> Path:
    """Fresh temp copy per run (context_block appends to access.jsonl), indexed
    by the CURRENT indexer, with the sampled prompts held out of the prompt
    background.

    The background counts, per term, how many of the user's past prompts
    contain it, and the sampled prompts are themselves user turns of the
    captures. Left in, each sampled prompt would count towards its own
    terms. At prompt time the live prompt is never in the captures yet, so the
    eval removes each sampled prompt's terms from the counts (exact: the
    counts are per turn). Prompts sampled from the recall logs were never
    captured and are not subtracted."""
    tmp = Path(tempfile.mkdtemp(prefix="mem-real-")) / "vault"
    shutil.copytree(data / "vault", tmp)
    index = ix.write_index(tmp)
    background = index.get("prompt_background")
    if background:
        from leel.stem import stem
        df = background["df"]
        for item in load(data / "sample.json", []):
            if not item.get("src", "").endswith(".md"):
                continue
            words = {stem(t) for t in ix.tokenize(item["text"])}
            if not words:
                continue
            background["turns"] -= 1
            for w in words:
                if w in df:
                    df[w] -= 1
        (tmp / "index.json").write_text(json.dumps(index, ensure_ascii=False),
                                        encoding="utf-8")
    return tmp


def run(data: Path, tag: str) -> dict:
    sample = load(data / "sample.json", [])
    vault = temp_vault(data)
    index = ix.load_index(vault)
    out = {}
    for item in sample:
        block = hooks.prompt_submit(item["text"], vault)
        out[item["id"]] = block_notes(block, index)
    save(data / "runs" / f"{tag}.json", out)
    shutil.rmtree(vault.parent, ignore_errors=True)
    return out


def ungated_candidates(data: Path) -> dict:
    """What the vault would offer each prompt with both silence gates off and
    no hook-level skipping. Used only to give the judge a fair 'should it have
    spoken' question; never a system under test."""
    vault = temp_vault(data)
    index = ix.load_index(vault)
    saved = rc.MIN_RAW_RELEVANCE, rc.MIN_QUERY_COVERAGE
    rc.MIN_RAW_RELEVANCE, rc.MIN_QUERY_COVERAGE = 0.0, -1.0
    try:
        out = {}
        for item in load(data / "sample.json", []):
            block = rc.context_block(vault, item["text"])
            out[item["id"]] = block_notes(block, index)
    finally:
        rc.MIN_RAW_RELEVANCE, rc.MIN_QUERY_COVERAGE = saved
        shutil.rmtree(vault.parent, ignore_errors=True)
    return out


def note_card(node: dict) -> str:
    lines = [f"- {f['key']}:: {f['value'][:FACT_CHARS]}"
             for f in (node.get("facts") or [])[:6] if not f.get("superseded")]
    return f"({node['type']}) {node['title']}\n" + "\n".join(lines)


JUDGE_PROMPT = """You are labelling a memory system for a coding assistant. Before the assistant answers a user message, the memory system may paste a few notes from the user's personal knowledge vault into the context. A note is RELEVANT only if having it in context would concretely help the assistant respond to THIS message (it is about the project, person, tool, decision, or preference the message is about, or a rule the assistant must follow for this exact request). Generic personality or work-style notes that would apply to any message are NOT relevant unless the message is specifically about that. A note that merely shares a common word with the message is NOT relevant.

For each item below you get the user message (possibly truncated) and candidate notes labelled n1, n2, ... Label every note, and say whether an ideal memory system should inject ANYTHING for this message (true only if at least one candidate is relevant AND injecting it would help; acknowledgements, harness/system notifications, scripted test prompts, and messages fully self-contained in the conversation usually need nothing).

Output STRICT JSON only, no prose, exactly this shape:
{"items":[{"id":"<item id>","should_speak":true|false,"relevant":["n1",...]}, ...]}

"""


def judge_batch(items: list[dict], model: str) -> dict:
    text = JUDGE_PROMPT
    for it in items:
        text += f"=== ITEM {it['id']} ===\nUSER MESSAGE:\n{it['prompt']}\n\nCANDIDATE NOTES:\n"
        text += "\n\n".join(f"[{k}] {card}" for k, card in it["cards"]) or "(none)"
        text += "\n\n"
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["MEM_SKIP_HOOKS"] = "1"
    # --setting-sources project: user-level hooks (session capture into the
    # real vault) must not see the judge's sessions. No tools, no persistence.
    proc = subprocess.run(
        ["claude", "-p", "--model", model, "--setting-sources", "project",
         "--no-session-persistence", "--tools", "", "--output-format", "json"],
        input=text, capture_output=True, text=True, env=env,
        cwd=tempfile.gettempdir(), timeout=600)
    result = json.loads(proc.stdout)["result"]
    m = re.search(r"\{.*\}", result, re.S)
    return json.loads(m.group(0))


def judge(data: Path, batch: int, max_calls: int, model: str, seed: int = 7) -> int:
    sample = {s["id"]: s for s in load(data / "sample.json", [])}
    labels = load(data / "labels.json", {})
    vault = data / "vault"
    index = ix.load_index(vault)
    nodes = {n["path"]: n for n in index["nodes"]}

    cands_path = data / "ungated.json"
    if not cands_path.exists():
        save(cands_path, ungated_candidates(data))
    pool = {pid: list(v) for pid, v in load(cands_path, {}).items()}
    for run_file in sorted((data / "runs").glob("*.json")):
        for pid, stems in load(run_file, {}).items():
            pool.setdefault(pid, [])
            pool[pid] += [s for s in stems if s not in pool[pid]]

    rng = random.Random(seed)
    todo = []
    for pid, item in sample.items():
        have = labels.get(pid, {}).get("notes", {})
        missing = [s for s in pool.get(pid, []) if s not in have and s in nodes]
        if pid not in labels or missing:
            # A prompt being relabelled gets all its notes re-shown, so the
            # should_speak judgement sees the full candidate set.
            stems = [s for s in pool.get(pid, []) if s in nodes]
            rng.shuffle(stems)
            todo.append((pid, stems, missing if pid in labels else stems))

    chunks = [todo[i:i + batch] for i in range(0, len(todo), batch)][:max_calls]

    def build(chunk):
        items = []
        for pid, stems, _ in chunk:
            cards = [(f"n{j}", note_card(nodes[s])) for j, s in enumerate(stems, 1)]
            items.append({"id": pid, "prompt": sample[pid]["text"][:PROMPT_CHARS],
                          "cards": cards})
        try:
            return chunk, judge_batch(items, model)
        except Exception as exc:                                    # noqa: BLE001
            print(f"judge call failed: {exc}", file=sys.stderr)
            return chunk, {}

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool_ex:
        for n_done, (chunk, res) in enumerate(pool_ex.map(build, chunks), 1):
            for row in res.get("items", []):
                entry = next((c for c in chunk if c[0] == row.get("id")), None)
                if not entry:
                    continue
                pid, shown, new = entry
                rel = set(row.get("relevant") or [])
                rec = labels.setdefault(pid, {"notes": {}})
                # First labelling sets should_speak. A relabel (a variant
                # surfaced new notes) can only turn it on: if a newly shown
                # note is relevant, the vault did have something to say.
                rec["should_speak"] = bool(rec.get("should_speak")) or bool(row.get("should_speak"))
                for j, s in enumerate(shown, 1):
                    if s in new or s not in rec["notes"]:
                        rec["notes"][s] = f"n{j}" in rel
            save(data / "labels.json", labels)
            print(f"call {n_done}/{len(chunks)}: {len(chunk)} prompts", file=sys.stderr)
    return len(chunks)


def score(data: Path, tag: str, split: str = "test", labels_file: str = "labels.json") -> dict:
    """Aggregate numbers only. Definitions are fixed in eval/BAR-real-prompts.md."""
    sample = load(data / "sample.json", [])
    labels = load(data / labels_file, {})
    runs = load(data / "runs" / f"{tag}.json", {})
    rows = [s for s in sample if split == "all" or split_of(s["id"]) == split]
    n = blocks = junk = useful = speak = silent = false_speak = speak_useful = 0
    inj_notes = rel_notes = unlabelled = 0
    by_class: dict[str, list[int]] = {}
    for s in rows:
        lab = labels.get(s["id"])
        if lab is None:
            unlabelled += 1
            continue
        n += 1
        stems = runs.get(s["id"], [])
        rels = [lab["notes"].get(st) for st in stems]
        unlabelled += sum(1 for r in rels if r is None)
        nrel = sum(1 for r in rels if r)
        c = by_class.setdefault(s["class"], [0, 0, 0])
        c[0] += 1
        if stems:
            blocks += 1
            c[1] += 1
            inj_notes += len(stems)
            rel_notes += nrel
            if nrel * 2 < len(stems):
                junk += 1
                c[2] += 1
            if nrel:
                useful += 1
        if lab.get("should_speak"):
            speak += 1
            if stems and nrel:
                speak_useful += 1
        else:
            silent += 1
            if stems:
                false_speak += 1
    pct = lambda a, b: round(100.0 * a / b, 1) if b else 0.0      # noqa: E731
    return {
        "tag": tag, "split": split, "prompts": n, "unlabelled": unlabelled,
        "blocks": blocks,
        "junk_blocks": junk, "junk_rate_pct": pct(junk, n),
        "should_silent": silent, "false_speak": false_speak,
        "false_speak_pct": pct(false_speak, silent),
        "should_speak": speak, "useful_on_should_speak": speak_useful,
        "useful_rate_pct": pct(speak_useful, speak),
        "useful_blocks": useful,
        "note_precision_pct": pct(rel_notes, inj_notes),
        "by_class": {k: {"prompts": v[0], "blocks": v[1], "junk": v[2]}
                     for k, v in sorted(by_class.items())},
    }


def gold_agreement(data: Path) -> dict:
    gold = load(data / "gold.json", {})
    labels = load(data / "labels.json", {})
    speak_agree = speak_n = note_agree = note_n = 0
    tp = fp = fn = 0
    for pid, g in gold.items():
        j = labels.get(pid)
        if not j:
            continue
        speak_n += 1
        speak_agree += bool(g["should_speak"]) == bool(j.get("should_speak"))
        for stem, rel in g["notes"].items():
            if stem in j["notes"]:
                note_n += 1
                note_agree += bool(rel) == bool(j["notes"][stem])
                tp += rel and j["notes"][stem]
                fp += (not rel) and j["notes"][stem]
                fn += rel and not j["notes"][stem]
    tn = note_agree - tp
    kappa = None
    if note_n:
        po = note_agree / note_n
        g_pos, j_pos = (tp + fn) / note_n, (tp + fp) / note_n
        pe = g_pos * j_pos + (1 - g_pos) * (1 - j_pos)
        kappa = round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0
    return {"prompts": speak_n, "should_speak_agreement": f"{speak_agree}/{speak_n}",
            "note_agreement": f"{note_agree}/{note_n}", "note_kappa": kappa,
            "judge_says_relevant_gold_agrees": tp, "judge_relevant_gold_irrelevant": fp,
            "judge_irrelevant_gold_relevant": fn, "both_irrelevant": tn}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "judge", "score", "gold"])
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--tag", default="baseline")
    ap.add_argument("--split", default="test", choices=["test", "dev", "all"])
    ap.add_argument("--batch", type=int, default=5)
    ap.add_argument("--max-calls", type=int, default=60)
    ap.add_argument("--model", default="opus")
    args = ap.parse_args(argv)
    if args.cmd == "run":
        out = run(args.data, args.tag)
        print(f"{args.tag}: {sum(1 for v in out.values() if v)} blocks over {len(out)} prompts")
    elif args.cmd == "judge":
        print(f"judge calls: {judge(args.data, args.batch, args.max_calls, args.model)}")
    elif args.cmd == "score":
        print(json.dumps(score(args.data, args.tag, args.split), indent=1))
    else:
        print(json.dumps(gold_agreement(args.data), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
