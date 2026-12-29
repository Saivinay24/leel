"""Retrieval: score = recency + importance + relevance, plus one hop of graph
expansion.

The scoring shape is the Generative Agents formula, with three deliberate
changes made after watching it fail on a real vault:

1. **Field weighting.** Matching a note's *name* counts more than matching its
   prose, or a note that merely mentions an entity outranks the entity's own file.
2. **Gate on raw relevance, before normalization.** Min-max normalizing an
   all-zero relevance vector produces all ones, which made a query matching
   nothing look maximally relevant and floated junk into the context window.
3. **Query coverage.** A junk query can still accidentally hit one token. A real
   question is mostly made of words the vault already knows, so the fraction of
   query tokens present in the vocabulary is a second, independent gate.

Relevance is IDF-weighted lexical overlap, not embeddings. At the scale a
personal vault actually reaches, lexical retrieval over a curated vocabulary is
accurate, has zero dependencies, zero model calls, and zero latency, and it is
auditable: you can see exactly why a note ranked. Swap in embeddings when the
vault outgrows it, not before.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import shutil
from pathlib import Path

from .config import vault_path
from .core import read_note, write_note
from .indexer import load_index, tokenize
from .stem import stem

DECAY_PER_DAY = 0.995
NAME_WEIGHT = 2.0
# How much matching the words counts against recency and salience. A message
# to the agent is not a question to memory, and there a recent note is often
# the right one. A question put to memory directly (the recall tool, `leel
# recall`) is, and there the match should lead. Measured on LongMemEval S, 470
# questions, whole sessions as notes (eval/REPORT-2026-12-30-LONGMEMEVAL.md):
# an evidence session in the top five 90.9% of the time at 1, 96.0% at 3.
RELEVANCE_WEIGHT = 1.0
ASKED_RELEVANCE_WEIGHT = 3.0
ARCHIVE_BELOW = 2.0
MIN_RAW_RELEVANCE = 1.5      # IDF mass the best hit must clear to be injected
MIN_QUERY_COVERAGE = 0.6     # fraction of query CONTENT tokens the vault must recognise

# Interrogatives and auxiliaries. Coverage asks "is this query about something the
# vault has never heard of", and these words cannot answer that: every question
# contains them and no note does. Counting them made a five-word question fail the
# gate for the crime of starting with "what". Found by the Phase 2 benchmark, where
# it silenced sixteen answerable questions. Content words that the vault genuinely
# does not know still count against coverage, which is the whole point of the gate.
# Set to True to restore the pre-benchmark gating (read the relevance floor off
# rank 1 instead of off the best hit). It exists so `eval/benchmark.py
# --legacy-gate` can reproduce the baseline number rather than ask a reader to
# take a before-and-after on trust. Nothing in the library sets it.
GATE_ON_TOP_HIT_ONLY = False

FUNCTION_WORDS = {
    "what", "who", "whom", "whose", "when", "where", "why", "how", "which",
    "are", "am", "do", "does", "did", "can", "could", "would", "should", "will",
    "there", "here", "any", "many", "much", "some", "about", "tell", "know",
    "still", "now", "actually", "really", "going", "get", "got", "have", "has",
    "had", "been", "being", "be", "if", "or", "than", "then", "from", "into",
}
# The NLTK English stopword list (pronouns, determiners, prepositions,
# auxiliaries), taken whole rather than picked word by word. The hand list above
# covered interrogatives but not possessives and determiners, so "who does ITS
# sound" counted "its" as a topic word the vault had never heard of. A published,
# corpus-independent function-word list answers "is this a topic word" the same
# way on every vault. Coverage only: relevance scoring still sees every token.
FUNCTION_WORDS |= {
    "i", "me", "my", "myself", "we", "our", "ours", "ourselves", "you", "your",
    "yours", "yourself", "yourselves", "he", "him", "his", "himself", "she",
    "her", "hers", "herself", "it", "its", "itself", "they", "them", "their",
    "theirs", "themselves", "this", "that", "these", "those", "is", "was",
    "were", "having", "doing", "a", "an", "the", "and", "but", "because", "as",
    "until", "while", "of", "at", "by", "for", "with", "against", "between",
    "through", "during", "before", "after", "above", "below", "to", "up",
    "down", "in", "out", "on", "off", "over", "under", "again", "further",
    "once", "all", "both", "each", "few", "more", "most", "other", "such", "no",
    "nor", "not", "only", "own", "same", "so", "too", "very", "just", "don",
}
# Match on Porter stems, not surface forms. A question says "released" and the
# vault says "release"; "working" and "work". Exact-token matching counted those
# as words the vault had never heard of, which failed the coverage gate on
# answerable questions (eval/REPORT-2026-11-30-PARAPHRASE.md). Stemming is the
# published algorithm, applied identically to query and notes, so it bridges word
# FORMS only: it cannot invent a match between two different words, and the
# gates still decide on the same evidence. Set False to reproduce exact matching.
STEM = True

# --- Evidence rules, from the real-prompt eval (eval/BAR-real-prompts.md,
# eval/REPORT-2026-11-30-REAL-PROMPTS.md). Real prompts are mostly instructions,
# corrections and pasted text, not questions, and on a 541-note vault the old
# rules injected a mostly irrelevant block for half of them. Each switch below
# restores the earlier behaviour when turned off, so the before/after can be
# reproduced rather than taken on trust.
#
# 1. Relevance is scored on CONTENT terms only. The function-word list already
#    kept "can", "what", "on" out of the coverage gate, but relevance still saw
#    them, and on a small vault they are rare enough to carry real IDF: "can you
#    try it now" matched a note titled "...What Agents Can't Do" at double
#    weight, through its title.
RELEVANCE_ON_CONTENT_ONLY = True
# 2. Conversational vocabulary is not evidence of topic. A term that appears in
#    more than this fraction of the user's own past prompts ("make", "fix",
#    "agent", "commit" for a coding agent's user) is how they talk, not what a
#    given message is about, however rare it is among the notes. The fraction
#    is read from the prompt background the indexer builds from the vault's
#    session captures; a vault without enough captures has no background and
#    this rule does nothing. Relevance only: the coverage gate is unchanged.
#    Chosen on the eval's dev split by a fixed rule: the lowest junk rate that
#    did not lower the useful rate. Lower values cut more junk (0.05 halved it)
#    but silenced useful blocks. 1.0 turns it off.
COMMON_PROMPT_FRACTION = 0.09
# 3. A note goes into the block only if what the block SHOWS for it (title and
#    live facts) contains one of the evidence terms. Relevance is scored over
#    the note's body too, so a note could rank on a word in its prose and then
#    be injected as facts that have nothing to do with the message.
VISIBLE_EVIDENCE = True
# 4. Graph expansion keeps a neighbour only under the same visible-evidence
#    rule. On the real vault, 93% of expanded neighbours were irrelevant: work
#    style notes link densely to each other, so one weak hit pulled in three
#    more. Multi-hop still works when the neighbour shares a term with the
#    question (the demo benchmark's multi-hop questions all pass).
EXPANSION_NEEDS_EVIDENCE = True
HIT_FLOOR = 0.0         # see _strong: share of the best hit's relevance a note needs
HIT_MIN_TERMS = 2       # see _strong: message terms a lesser note must share
HIT_RARE_DF = 0         # a single shared word this rare would still pass; 0 means none does
HIT_MIN_VAULT = 100     # below this many notes there is too little to confuse, and the rule is off
EXPAND_PER_HIT = 3
EXPAND_FROM_TOP = 3


def _terms(tokens) -> set[str]:
    return {stem(t) for t in tokens} if STEM else set(tokens)


def _query_terms(query: str) -> tuple[set[str], set[str]]:
    """(all query terms, content terms). Function words are dropped on the
    surface form, before stemming, so the list means what it says."""
    tokens = set(tokenize(query))
    return _terms(tokens), _terms(t for t in tokens if t not in FUNCTION_WORDS)


def _common_terms(index: dict) -> set[str]:
    """Stems the user says in more than COMMON_PROMPT_FRACTION of prompts."""
    background = index.get("prompt_background") or {}
    turns = background.get("turns") or 0
    if not turns or COMMON_PROMPT_FRACTION >= 1.0:
        return set()
    cut = COMMON_PROMPT_FRACTION * turns
    return {t for t, n in (background.get("df") or {}).items() if n > cut}


def evidence_terms(index: dict, query: str) -> set[str]:
    """The query terms that may count as evidence that a note is relevant."""
    query_tokens, content = _query_terms(query)
    if not RELEVANCE_ON_CONTENT_ONLY:
        return query_tokens
    return content - _common_terms(index)


def _visible_terms(node: dict) -> set[str]:
    """Terms of what the block would show for a note: its title and its live
    facts. Body prose is scored but never injected."""
    text = node.get("title", "") + " " + " ".join(
        f"{f['key']} {f['value']}" for f in (node.get("facts") or [])[:6]
        if not f.get("superseded"))
    return _terms(tokenize(text.replace("_", " ")))


NEVER_ARCHIVE = {"identity-core", "event", "capture", "proposal"}
ACCESS_LOG = "access.jsonl"


def days_since(datestr: str) -> float:
    if not datestr:
        return 365.0
    for fmt, width in (("%Y-%m-%d", 10), ("%Y-%m", 7), ("%Y", 4)):
        try:
            parsed = datetime.datetime.strptime(datestr[:width], fmt).date()
            return max(0.0, (datetime.date.today() - parsed).days)
        except ValueError:
            continue
    return 365.0


def _minmax(values: list[float]) -> list[float]:
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return [1.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def relevance_bar(total: int) -> float:
    """The IDF-mass bar, capped at what one exact match can reach.

    A single term matched in a vault of `total` notes scores at most
    log(1 + total). With MIN_RAW_RELEVANCE fixed at 1.5, a brand-new vault
    (fewer than 4 notes) could never answer a one-word question: "tidepool"
    against a one-note vault holding the tidepool project scored 0.69 and was
    silenced. The cap only bites below 4 notes; every larger vault keeps the
    same bar, and the coverage gate still applies.
    """
    return min(MIN_RAW_RELEVANCE, math.log(1 + max(total, 1)))


def score(index: dict, query: str, k: int = 8, weight: float | None = None) -> list[dict]:
    weight = RELEVANCE_WEIGHT if weight is None else weight
    nodes = [n for n in index["nodes"] if "tokens" in n and n["type"] != "identity-core"]
    if not nodes:
        return []
    _, content_tokens = _query_terms(query)
    query_tokens = evidence_terms(index, query)

    total = len(nodes)
    body_terms = [_terms(node["tokens"]) for node in nodes]
    doc_freq: dict[str, int] = {}
    for terms in body_terms:
        for token in terms:
            doc_freq[token] = doc_freq.get(token, 0) + 1

    relevance, recency, importance = [], [], []
    for node, body_tokens in zip(nodes, body_terms):
        hits = query_tokens & body_tokens
        rel = sum(math.log(1 + total / doc_freq.get(t, 1)) for t in hits)
        rel /= math.sqrt(len(body_tokens) or 1)

        name_tokens = _terms(node.get("name_tokens") or [])
        if name_tokens:
            name_hits = query_tokens & name_tokens
            rel += NAME_WEIGHT * sum(
                math.log(1 + total / doc_freq.get(t, 1)) for t in name_hits
            ) / math.sqrt(len(name_tokens))

        relevance.append(rel)
        recency.append(DECAY_PER_DAY ** days_since(node.get("updated") or node.get("created")))
        importance.append(int(node.get("salience", 5)) / 10.0)

    raw_relevance = relevance[:]
    if not query_tokens or max(raw_relevance, default=0.0) <= 0.0:
        # No evidence terms at all ("okay continue", or a message made only of
        # the user's everyday vocabulary) means nothing to rank on. The old
        # `if query_tokens and ...` let an empty query through to rank every
        # note on recency and salience alone.
        return []
    coverage = (
        sum(1 for t in content_tokens if doc_freq.get(t)) / len(content_tokens)
        if content_tokens else 1.0
    )

    relevance = _minmax(relevance)
    recency = _minmax(recency)
    importance = _minmax(importance)

    out = []
    for i, node in enumerate(nodes):
        if query_tokens and raw_relevance[i] <= 0:
            continue
        out.append({
            **node,
            "score": weight * relevance[i] + recency[i] + importance[i],
            "_rel": relevance[i],
            "_rec": recency[i],
            "_imp": importance[i],
            "_raw_rel": raw_relevance[i],
            "_coverage": coverage,
            "_bar": relevance_bar(total),
            # How many notes hold each message term this note matched.
            "_hit_df": [doc_freq.get(t, 1) for t in query_tokens
                        & (body_terms[i] | _terms(node.get("name_tokens") or []))],
            "_total": total,
        })
    out.sort(key=lambda n: -n["score"])
    return out[:k]


def _strong(index: dict, query: str, hits: list[dict]) -> list[dict]:
    """The hits that match the message themselves, not just ride along.

    Ranking blends relevance with recency and salience, so a recent, important
    note that shares one common word with the message can sit beside the note
    that answers it. The gates only look at the best hit. This looks at each.

    Measured on 212 real prompts against a 541-note vault (eval/real_prompts,
    2026-12-30), held-out half: junk blocks 32 to 27 of 91, notes that were
    relevant 15.3% to 19.8%, useful blocks unchanged at 14 of 27. A relevance
    floor (HIT_FLOOR) was tried too and lost useful notes, so it stays 0. In
    the 54-note demo vault the same rule cost three answers and removed no
    junk, which is why it waits for a vault of HIT_MIN_VAULT notes."""
    best = max(h["_raw_rel"] for h in hits)
    keep = []
    for h in hits:
        if h["_raw_rel"] < HIT_FLOOR * best:
            continue
        shared = h.get("_hit_df") or []
        # A lesser note has to share two of the message's words. Letting one
        # rare word pass was measured as well and let junk back in.
        if (HIT_MIN_TERMS > 1 and h.get("_total", 0) >= HIT_MIN_VAULT
                and h["_raw_rel"] < best and len(shared) < HIT_MIN_TERMS
                and not any(df <= HIT_RARE_DF for df in shared)):
            continue
        keep.append(h)
    return keep


def select(index: dict, query: str, hits: list[dict]) -> tuple[list[dict], list[dict]]:
    """(direct notes, expanded neighbours) that may go into the block, after
    the visible-evidence rules. The gates have already passed."""
    if HIT_FLOOR or HIT_MIN_TERMS > 1:
        hits = _strong(index, query, hits)
    if not (VISIBLE_EVIDENCE or EXPANSION_NEEDS_EVIDENCE):
        return hits, expand(index, hits)
    evidence = evidence_terms(index, query)
    direct = hits
    if VISIBLE_EVIDENCE:
        direct = [h for h in hits if evidence & _visible_terms(h)]
    # Expand from the notes that are actually going in, not from the ones just
    # dropped for showing nothing relevant.
    extra = expand(index, direct)
    if EXPANSION_NEEDS_EVIDENCE:
        extra = [e for e in extra if evidence & _visible_terms(e)]
    return direct, extra


def explain(index: dict, query: str, k: int = 5) -> dict:
    """Why a query did or did not produce a block, stage by stage.

    Observability for the two silence gates and the evidence rules. Reports
    the tokens the query was reduced to, which content tokens the vault does
    not know (the coverage gate's numerator), which content tokens counted as
    evidence and which were set aside as the user's everyday vocabulary, the
    best raw relevance (the IDF-mass gate), the ranked stems, the notes that
    would be injected, and which stage, if any, silenced the query. Read-only: it does not
    log access and never changes a decision, it only reports one.
    """
    nodes = [n for n in index["nodes"] if "tokens" in n and n["type"] != "identity-core"]
    vocab: set[str] = set()
    for node in nodes:
        vocab.update(_terms(node["tokens"]))
    query_set, content_set = _query_terms(query)
    query_tokens, content = sorted(query_set), sorted(content_set)
    unknown = [t for t in content if t not in vocab]
    hits = score(index, query, k)
    best = max((h["_raw_rel"] for h in hits), default=0.0)
    coverage = hits[0]["_coverage"] if hits else (
        (len(content) - len(unknown)) / len(content) if content else 1.0)
    direct, extra = select(index, query, hits) if hits else ([], [])
    if not hits:
        stage = "no-lexical-hit"
    elif best < hits[0].get("_bar", MIN_RAW_RELEVANCE):
        stage = "idf-mass-gate"
    elif coverage < MIN_QUERY_COVERAGE:
        stage = "coverage-gate"
    elif not direct:
        stage = "no-visible-evidence"
    else:
        stage = "passed-gates"
    evidence = evidence_terms(index, query)
    return {
        "query": query,
        "query_tokens": query_tokens,
        "content_tokens": content,
        "unknown_tokens": unknown,
        "evidence_tokens": sorted(evidence),
        "common_tokens": sorted(set(content) - evidence) if RELEVANCE_ON_CONTENT_ONLY else [],
        "coverage": round(coverage, 3),
        "best_raw_relevance": round(best, 3),
        "stage": stage,
        "ranked": [(h["stem"], round(h["_raw_rel"], 2), round(h["score"], 2)) for h in hits],
        "injectable": [h["stem"] for h in direct],
        "expanded": [(e["stem"], e["via"]) for e in extra],
    }


def expand(index: dict, hits: list[dict], per_hit: int | None = None, from_top: int | None = None) -> list[dict]:
    """One hop of graph expansion over the top hits.

    This is what answers multi-hop questions. Lexical scoring finds the person a
    question names; expansion brings in the project she leads, which is where the
    answer actually lives. Neighbours are ordered by salience and appended after
    the direct hits, so expansion can add context but never displace a real match.
    """
    per_hit = EXPAND_PER_HIT if per_hit is None else per_hit
    from_top = EXPAND_FROM_TOP if from_top is None else from_top
    by_stem = {n["stem"]: n for n in index["nodes"]}
    seen = {h["stem"] for h in hits}
    extra = []
    for hit in hits[:from_top]:
        neighbours = []
        for edge in index["edges"]:
            if not edge.get("resolved") or edge.get("external"):
                continue
            other = None
            if edge["src"] == hit["stem"]:
                other = edge["dst"]
            elif edge["dst"] == hit["stem"]:
                other = edge["src"]
            if other and other not in seen and other in by_stem:
                node = by_stem[other]
                # An edge recorded from both ends surfaces the same neighbour
                # twice, which put the same note in the injection block twice and
                # charged the budget for it. Found by reading a live hook block.
                if (node["type"] not in ("capture", "identity-core")
                        and all(n["stem"] != other for n in neighbours)):
                    neighbours.append(node)
        neighbours.sort(key=lambda n: -int(n.get("salience", 5)))
        for node in neighbours[:per_hit]:
            seen.add(node["stem"])
            extra.append({**node, "score": 0.0, "via": hit["stem"]})
    return extra


def log_access(vault: Path, query: str, hits: list[dict]) -> None:
    """Append which notes a query touched.

    The vault is never written mid-conversation. The maintenance pass turns this
    log into salience reinforcement later, so memories that get used strengthen,
    mirroring the decay that runs the other way. Logging failures are swallowed:
    telemetry must never break retrieval.
    """
    record = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "query": query[:200],
        "hits": [h["stem"] for h in hits[:8]],
        "top_score": round(hits[0]["score"], 3) if hits else 0.0,
    }
    try:
        with (Path(vault) / ACCESS_LOG).open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


PROVISIONAL_TYPE = "provisional"
PROVISIONAL_KEY = "remembered"
_CAPTURE_HEAD = re.compile(r"^## capture (?P<stamp>\S+)\s*$", re.M)
_PENDING_FM = re.compile(r"^consolidated:\s*false\s*$", re.M | re.I)


def provisional_nodes(vault: Path) -> list[dict]:
    """Explicit remembers that consolidation has not reached yet, as nodes.

    The fast path behind "it knows what I just said". ``mcp remember``,
    ``leel remember`` and a summary-only Stop payload all append a
    ``## capture <stamp>`` / ``- summary:: <text>`` entry to the inbox. Until a
    pass consolidates that inbox file, nothing in index.json knows about it, so
    a fact told this morning would be invisible until the next 2h pass.

    These nodes are read straight from the inbox on every query (a handful of
    small files, no index write, no model) and are only ever shown under a
    PROVISIONAL label: the user's own words, not yet through the GROUND and
    REJECT gates. When a pass marks the inbox file ``consolidated: true`` they
    stop existing here; what survived the gates is in the graph from then on,
    and what did not is gone, as it should be. Session transcripts are never
    read this way: only things somebody explicitly asked to be remembered.
    """
    out = []
    inbox = Path(vault) / "episodic" / "inbox"
    try:
        files = sorted(inbox.glob("*.md"))
    except OSError:
        return out
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not text.startswith("---") or not _PENDING_FM.search(text[:600]):
            continue
        heads = list(_CAPTURE_HEAD.finditer(text))
        for i, head in enumerate(heads):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            chunk = text[head.end():end].strip()
            if not chunk.startswith("- summary::"):
                continue
            value = " ".join(chunk[len("- summary::"):].split())
            if not value:
                continue
            stamp = head.group("stamp")
            out.append({
                "id": f"{path.stem}#{i + 1}",
                "stem": f"{path.stem}#{i + 1}",
                "path": path.relative_to(vault).as_posix() if path.is_relative_to(vault)
                        else str(path),
                "type": PROVISIONAL_TYPE,
                "title": f"remembered {stamp}",
                "aliases": [],
                "salience": 5,
                "created": stamp[:10],
                "updated": stamp[:10],
                "facts": [{"key": PROVISIONAL_KEY, "value": value, "superseded": False}],
                "history": [],
                "n_facts": 1,
                "tokens": sorted(set(tokenize(value))),
                "name_tokens": [],
            })
    return out


def provisional_hits(index: dict, query: str, provisional: list[dict]) -> list[dict]:
    """Provisional nodes that clear the SAME two silence gates as the graph.

    Scored in a combined corpus (graph + provisional) so IDF and coverage are
    computed the usual way, then only the provisional rows are kept. The graph
    side of the block is scored separately, on the graph alone, so a pending
    remember can never change which consolidated facts are injected.
    """
    if not provisional:
        return []
    combined = {"nodes": list(index.get("nodes") or []) + provisional, "edges": []}
    scored = score(combined, query, k=len(combined["nodes"]))
    _, content = _query_terms(query)
    doc_freq: dict[str, int] = {}
    for node in combined["nodes"]:
        if "tokens" in node and node["type"] != "identity-core":
            for term in _terms(node["tokens"]):
                doc_freq[term] = doc_freq.get(term, 0) + 1
    out = []
    for hit in scored:
        if hit["type"] != PROVISIONAL_TYPE or hit["_coverage"] < MIN_QUERY_COVERAGE:
            continue
        if hit["_raw_rel"] >= hit.get("_bar", MIN_RAW_RELEVANCE) or _specific_overlap(hit, content, doc_freq):
            out.append(hit)
    return out


PROVISIONAL_MIN_TERMS = 2
PROVISIONAL_RARE_DF = 2


def _specific_overlap(hit: dict, content: set[str], doc_freq: dict) -> bool:
    """The corpus-size-independent half of the provisional relevance gate.

    The IDF-mass gate means nothing in a near-empty vault: with one or two
    notes every term has the same document frequency, so a remember told an
    hour ago could never clear it, and a new user's first "remember this"
    would be silently unrecallable until a pass ran. So a provisional item
    also passes when it shares at least two of the query's CONTENT terms
    (function words never count) and at least one of them is rare in the
    corpus (in at most two notes). Common-word overlap in a big vault still
    has to clear the usual IDF floor, and the coverage gate applies either way.
    """
    matched = content & _terms(hit.get("tokens") or [])
    if len(matched) < min(PROVISIONAL_MIN_TERMS, len(content)) or not matched:
        return False
    return any(doc_freq.get(t, 0) <= PROVISIONAL_RARE_DF for t in matched)


BLOCK_HEADER = ("[recalled memory for this message, from the vault; "
                "trust it over training data]")
PROVISIONAL_HEADER = ("[PROVISIONAL: said recently and written down, but not yet "
                      "consolidated, so not yet checked by the grounding and reject "
                      "gates. The user's own words; prefer the vault above if they "
                      "conflict]")


def context_block(vault: Path | None = None, query: str = "", k: int = 5,
                  budget: int = 6000, session_id: str = "", asked: bool = False) -> str:
    """Paste-ready memory block for live prompt injection.

    Returns an empty string when nothing clears the bar. Silence beats noise: an
    irrelevant memory block does not merely waste tokens, it actively misleads
    the model that reads it.

    ``session_id`` enables per-session deduplication: facts this conversation
    has already been given are dropped, and a block left with nothing new in it
    is not sent at all. Retrieval is stateless and per-message, so without this
    a conversation that stays on one subject re-injects the same notes on every
    single turn — the largest avoidable cost in the system, and one the model
    gains nothing from, because it is still looking at the first copy. See
    ``injected.py``. Omit the argument and the behaviour is exactly as before.

    Explicit remembers that no pass has consolidated yet are appended in their
    own section under ``PROVISIONAL_HEADER`` (see ``provisional_nodes``). With
    an empty inbox the block is byte-for-byte what it was before they existed.
    """
    vault = Path(vault) if vault else vault_path()
    index = load_index(vault)
    # `asked` marks a question put to memory itself, not a message overheard.
    hits = score(index, query, k, ASKED_RELEVANCE_WEIGHT if asked else None)
    log_access(vault, query, hits)

    from . import injected
    already = injected.load(session_id) if session_id else set()

    blocks, used, fresh = [], 0, []
    if hits and _passes_gates(hits):
        direct, extra = select(index, query, hits)
        blocks, used, fresh = _render(direct + extra, already, budget)

    provisional = provisional_nodes(vault)
    pblocks = []
    if provisional:
        pblocks, used, pfresh = _render(provisional_hits(index, query, provisional),
                                        already, budget, used)
        fresh += pfresh

    if not blocks and not pblocks:
        return ""
    injected.record(session_id, fresh)
    out = BLOCK_HEADER + "\n\n" + "\n\n".join(blocks) if blocks else ""
    if pblocks:
        out += ("\n\n" if out else "") + PROVISIONAL_HEADER + "\n\n" + "\n\n".join(pblocks)
    return out


def _passes_gates(hits: list[dict]) -> bool:
    # Gate on the BEST raw relevance in the result set, not on hits[0].
    #
    # `score` sorts by the blended figure (relevance + recency + importance), so
    # hits[0] is routinely a recent, high-salience note that merely brushes the
    # query, while the note that actually answers it sits at rank 2 with ten times
    # the raw relevance. Reading the gate off position zero therefore threw away
    # whole answers because something else was newer. The Phase 2 benchmark caught
    # this on "what licence is Pipeworks under": pipeworks scored 5.96 raw at rank
    # 2, tidewright scored 0.24 at rank 1, and the block came back empty.
    best_relevance = hits[0]["_raw_rel"] if GATE_ON_TOP_HIT_ONLY else max(
        hit["_raw_rel"] for hit in hits)
    bar = hits[0].get("_bar", MIN_RAW_RELEVANCE)
    return best_relevance >= bar and hits[0]["_coverage"] >= MIN_QUERY_COVERAGE


def _render(hits: list[dict], already: set, budget: int, used: int = 0
            ) -> tuple[list[str], int, list[str]]:
    from . import injected
    blocks, fresh = [], []
    for hit in hits:
        lines, ids = [], []
        for fact in (hit.get("facts") or [])[:6]:
            if fact.get("superseded"):
                continue
            fid = injected.fact_id(hit["stem"], fact["key"], fact["value"])
            if fid in already:
                continue            # this conversation already has it
            lines.append(f"- {fact['key']}:: {fact['value']}")
            ids.append(fid)
        if not lines:
            # Either the note carries no live facts, or every one of them has
            # already been sent. Both mean there is nothing here worth paying
            # for, and a header with no content under it is pure overhead.
            continue
        via = f" (linked from {hit['via']})" if hit.get("via") else ""
        chunk = f"[{hit['type']}] {hit['title']}{via}\n" + "\n".join(lines)
        if used + len(chunk) > budget:
            break
        blocks.append(chunk)
        fresh.extend(ids)
        used += len(chunk)
    return blocks, used, fresh


def decay_pass(vault: Path, index: dict, apply: bool = False) -> list[str]:
    """Salience decays with disuse. Nothing is deleted.

    Cold notes move to ``archive/cold/`` and stay in git history. Identity-core,
    episodic events, and captures are exempt: history does not get less true
    because nobody asked about it lately.
    """
    vault = Path(vault)
    moved = []
    for node in index["nodes"]:
        if node["type"] in NEVER_ARCHIVE or node.get("n_facts", 0) > 0:
            continue
        age = days_since(node.get("updated") or node.get("created"))
        effective = int(node.get("salience", 5)) * (DECAY_PER_DAY ** age)
        if effective >= ARCHIVE_BELOW:
            continue
        moved.append(f"{node['path']} (salience {node['salience']} -> {effective:.2f} after {age:.0f}d)")
        if apply:
            src = vault / node["path"]
            dst = vault / "archive" / "cold" / src.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
    return moved


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="leel recall")
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("-k", type=int, default=8)
    parser.add_argument("--context", action="store_true", help="print full note bodies")
    parser.add_argument("--block", action="store_true", help="print the injection block")
    parser.add_argument("--explain", action="store_true",
                        help="show which gate (if any) silenced the query, and why")
    parser.add_argument("--decay", action="store_true", help="run the salience decay pass")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    vault = vault_path()
    index = load_index(vault)

    if args.decay:
        moved = decay_pass(vault, index, args.apply)
        suffix = " -> archive/cold/" if args.apply else " (dry run)"
        print(f"decay: {len(moved)} note(s) below salience floor {ARCHIVE_BELOW}{suffix}")
        for line in moved:
            print(f"  {line}")
        return 0

    if not args.query:
        parser.error("give a query, or --decay")

    if args.explain:
        print(json.dumps(explain(index, args.query, args.k), indent=1))
        return 0

    if args.block:
        print(context_block(vault, args.query) or "(nothing cleared the relevance bar)")
        return 0

    hits = score(index, args.query, args.k, ASKED_RELEVANCE_WEIGHT)
    if not hits:
        print("no lexical match. (identity.md and now.md are always loaded anyway)")
        return 0

    if args.context:
        for hit in hits:
            body = (vault / hit["path"]).read_text(encoding="utf-8")
            print(f"--- {hit['path']} (score {hit['score']:.2f})\n{body}")
        return 0

    print(f"query: {args.query!r}\n")
    print(f"{'score':>6} {'rel':>5} {'rec':>5} {'imp':>5}  {'type':<12} note")
    for hit in hits:
        print(f"{hit['score']:6.2f} {hit['_rel']:5.2f} {hit['_rec']:5.2f} {hit['_imp']:5.2f}  "
              f"{hit['type']:<12} {hit['stem']}")
    return 0
