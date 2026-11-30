import json, sys
from pathlib import Path
WT, SB = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(WT/'tools')); sys.path.insert(0, str(WT))
from seed_persona import SESSIONS, session_body
raw = ' '.join(session_body(s) for s in SESSIONS).lower()
qs = {q['id']: q for q in json.load(open(WT/'eval/questions.json'))['questions']}
for arm, vault in (("mem-shipped", WT/'examples/vault'), ("mem-live", SB/'run/mem-live/vault')):
    notes = ' '.join(p.read_text().lower() for p in vault.rglob('*.md') if 'sessions' not in p.parts and p.name not in ('identity.md','now.md'))
    rows = json.load(open(SB/f'run/{arm}.json'))
    cats = {}
    for r in rows:
        if r['pass']: continue
        q = qs[r['id']]
        if q.get('expect') == 'abstain': c = 'abstention: spoke when it should be silent'
        elif r['leak']: c = 'stale value in block'
        elif not all(m.lower() in raw for m in q['must_include']): c = 'wording: evidence string not verbatim in raw sessions'
        elif not all(m.lower() in notes for m in q['must_include']): c = 'extraction: evidence never written to an entity/event note'
        else: c = 'retrieval/gate: in notes, not in block' + (' (silent)' if r['empty'] else ' (wrong notes)')
        cats.setdefault(c, []).append(r['id'])
    print(arm, sum(not r['pass'] for r in rows), 'failures')
    for c, ids in sorted(cats.items()): print(f'  {len(ids):>2} {c}: {" ".join(ids)}')
