"""Write Leel's 15 synthetic sessions (tools/seed_persona.py SESSIONS) in two native formats:
  * Claude Code JSONL transcripts (agentcairn's real ingestion input), one per session
  * Leel session captures (episodic/sessions/<date>-<id>.md, consolidated: false)
Same turns, same dates, nothing added or removed."""
import json, sys, uuid
from pathlib import Path
WT, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(WT)); sys.path.insert(0, str(WT / "tools"))
from seed_persona import SESSIONS, session_body
CWD = "/work/nadia"
for s in SESSIONS:
    sid = str(uuid.UUID(s["id"] + "0" * 24))
    rows, parent = [], None
    for i, (role, text) in enumerate(s["turns"]):
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{sid}/{i}"))
        ts = f"{s['date']}T09:{i:02d}:00.000Z"
        content = text if role == "user" else [{"type": "text", "text": text}]
        rows.append({"type": role, "uuid": u, "parentUuid": parent, "sessionId": sid, "cwd": CWD,
                     "timestamp": ts, "message": {"role": role, "content": content}})
        parent = u
    d = OUT / "cc" / f"{s['date']}-{s['id']}"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sid}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    m = OUT / "mem" / f"{s['date']}-{s['id']}.md"
    m.parent.mkdir(parents=True, exist_ok=True)
    fm = ["---", "type: session", f"date: {s['date']}", f"session_id: {s['id']}",
          f"project: {s['project']}", f"turns: {len(s['turns'])}", "consolidated: false", "---", ""]
    m.write_text("\n".join(fm) + session_body(s), encoding="utf-8")
print(len(SESSIONS), "sessions;", sum(1 for s in SESSIONS for r, _ in s["turns"] if r == "user"), "user turns")
