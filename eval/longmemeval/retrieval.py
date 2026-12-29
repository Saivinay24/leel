"""LongMemEval (S, cleaned), retrieval stage only: does Leel's scorer rank an
evidence session in the top k of each question's ~50-session haystack?

    curl -L -o longmemeval_s_cleaned.json \\
      https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json
    python3 eval/longmemeval/retrieval.py longmemeval_s_cleaned.json

The file is 277 MB and is not committed. Each session becomes one note, built
the way the indexer builds one. No model is called and nothing is extracted,
so this measures the scorer, not Leel's write path and not final answers."""
import json, sys, time
from collections import defaultdict
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
from leel import recall as rc, indexer as ix

data = json.load(open(sys.argv[1]))
KS = (1, 3, 5, 10)

def nodes(q, roles):
    out = []
    for sid, date, turns in zip(q["haystack_session_ids"], q["haystack_dates"], q["haystack_sessions"]):
        text = "\n".join(t["content"] for t in turns if t["role"] in roles)
        out.append({"stem": sid, "type": "event", "tokens": sorted(set(ix.tokenize(text))),
                    "name_tokens": [], "updated": date[:10].replace("/", "-"), "salience": 5})
    return out

def run(roles, weight):
    any_, all_, n = defaultdict(lambda: defaultdict(int)), defaultdict(lambda: defaultdict(int)), defaultdict(int)
    took = 0.0
    for q in data:
        if q["question_id"].endswith("_abs"):
            continue                      # nothing to retrieve, as in the paper
        index = {"nodes": nodes(q, roles), "edges": []}
        t = time.perf_counter()
        hits = rc.score(index, q["question"], k=max(KS), weight=weight)
        took += time.perf_counter() - t
        ranked, gold = [h["stem"] for h in hits], set(q["answer_session_ids"])
        for kind in (q["question_type"], "ALL"):
            n[kind] += 1
            for k in KS:
                got = gold & set(ranked[:k])
                any_[kind][k] += bool(got)
                all_[kind][k] += got == gold
    return any_, all_, n, took

for roles, label in ((("user", "assistant"), "whole session"), (("user",), "user turns only")):
    for weight, name in ((rc.RELEVANCE_WEIGHT, "as the per-message hook ranks"),
                         (rc.ASKED_RELEVANCE_WEIGHT, "as the recall tool ranks")):
        any_, all_, n, took = run(roles, weight)
        print(f"\n== {label}, {name} (relevance weight {weight})"
              f"  ({1000 * took / n['ALL']:.1f} ms a question)")
        for kind in sorted(n):
            print(f"{kind:28s} n={n[kind]:3d}  any@k " + " ".join(f"{k}:{100*any_[kind][k]/n[kind]:5.1f}" for k in KS)
                  + "   all@k " + " ".join(f"{k}:{100*all_[kind][k]/n[kind]:5.1f}" for k in KS))
