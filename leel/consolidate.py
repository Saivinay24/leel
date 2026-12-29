"""Consolidation: the scheduled "sleep" pass.

Runs off the live path, on a timer or by hand, never during a conversation.

    inbox + unconsolidated sessions
      -> extract candidates (model, prompted with the entity catalog)
      -> GROUND check   (quote must exist verbatim in the source AND support
                         the claim: its dates, numbers and names near the quote,
                         not a quote about a different entity)
      -> REJECT gate    (junk, low salience, no durable subject)
      -> deterministic write with bi-temporal supersession
      -> mark sources consolidated
      -> git commit

The model's only job is proposing candidates. It never writes. Both checkers run
inside the write path, so an extractor that ignores every instruction in its
prompt still cannot put junk or fiction into the vault.

The extractor is invoked as a subprocess so Leel stays dependency-free and
provider-agnostic. Set ``LEEL_EXTRACTOR_CMD`` to any command that reads a
prompt on stdin and prints JSON on stdout. A command that can only take the
prompt as its final argument still works with ``LEEL_EXTRACTOR_INPUT=argv``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import core
from .config import REPO_ROOT, vault_path
from .config import env as config_env

DEFAULT_EXTRACTOR_CMD = "claude -p"
EXTRACTOR_TIMEOUT = 240

# How the prompt reaches the extractor. stdin is the default because argv is
# bounded by ARG_MAX (about 1MB on macOS, environment included): a multi-MB
# capture in argv makes execve fail with E2BIG before the extractor even
# starts. stdin has no such limit and is not visible in `ps`. "argv" keeps the
# old contract (prompt as the final argument) for custom commands that never
# read stdin; it has to be asked for explicitly.
EXTRACTOR_INPUT_MODES = ("stdin", "argv")

# Per-call input bound. One giant transcript must not blow the model's context
# or the timeout, so a capture longer than CHUNK_CHARS is split into ordered
# pieces on line boundaries and each piece gets the same extraction prompt.
# At most MAX_CHUNKS calls are spent on one source; past that, chunks are
# picked evenly across the whole capture (first and last always included) and
# the skip is logged. Both are overridable: LEEL_EXTRACTOR_CHUNK_CHARS,
# LEEL_EXTRACTOR_MAX_CHUNKS. 150k chars is roughly 40k tokens; 12 chunks
# (1.8MB) covered every real capture seen so far (largest 1.35MB).
EXTRACTOR_CHUNK_CHARS = 150_000
EXTRACTOR_MAX_CHUNKS = 12
MIN_CHUNK_CHARS = 1_000

# One message, three call sites (extract() failure log, the loud end-of-run
# error, and `check-extractor`), so a user never sees three different stories
# about the same broken command.
EXTRACTOR_FIX_MSG = (
    "extractor command {cmd!r} is unavailable ({reason}).\n"
    "  Fix: install/authenticate it (the default is the Claude Code CLI, "
    "`claude -p`), or point LEEL_EXTRACTOR_CMD at your own extractor -- "
    "any command that reads a prompt on stdin and prints JSON with a "
    "\"candidates\" key on stdout (set LEEL_EXTRACTOR_INPUT=argv if yours "
    "takes the prompt as its final argument instead):\n"
    "    export LEEL_EXTRACTOR_CMD=\"my-llm-cli --json\"\n"
    "  Check it before onboarding with: python3 -m leel check-extractor\n"
    "  See docs/HOOKS.md#extractor-configuration."
)

EXTRACT_PROMPT = """You extract durable memory from a conversation log for a personal knowledge graph. Output STRICT JSON only, no prose.

Return: {"candidates": [ ... ]}. Each candidate is either

  a FACT:  {"kind":"fact","entity_type":"person|project|concept|artifact|skill|goal","entity":"<name>","aliases":[...],"key":"<short_stable_key>","content":"<the fact>","salience":1-10,"category":"decision|fact|preference|state|relationship","valid_from":"YYYY-MM-DD","provenance":"<source id>","quote":"<verbatim words from the log that state this>"}

  an EVENT: {"kind":"event","subtype":"decision|milestone|note","title":"<title>","entities":["<name>",...],"rationale":"<why>","outcome":"<optional>","salience":1-10,"category":"decision|milestone","date":"YYYY-MM-DD","provenance":"<source id>","quote":"<verbatim words from the log>"}

GROUNDING (non-negotiable): every candidate carries "quote", a short VERBATIM span copied character for character out of the log below. A checker searches the source for that quote; a candidate whose quote is not found is discarded. Never paraphrase inside "quote". Watch polarity: if the user REJECTED an idea, the fact is that they rejected it, not that they chose it.

REJECT (do not emit) anything mundane or transient: meals, greetings, weather, smalltalk, or anything with salience below 3. Only durable facts about people, projects, concepts, goals, decisions, and lasting preferences. A smaller true set beats a bigger noisy one.

KEY DISCIPLINE (this is what stops duplicate memory):
- Reuse canonical short keys. A person's relation is "relationship". A project's state is "status". A ship date is "target". The entity is already the subject, so never prefix the entity name into the key.
- CRITICAL: if an entity below lists [existing keys: ...] and your fact updates one of those slots, reuse that EXACT key. Emitting a new key for an existing slot reads as a new fact instead of a correction, and leaves two contradictory current truths in the graph. Only invent a key for a genuinely new attribute.
- Do not create nodes for tooling, meta-work, or documents. Only real people, projects, concepts, and goals in the user's life.
- Set every provenance to SOURCE_ID below.
- EVENTS: only for something that happened or was decided in THIS session. Do not create events for past milestones being recounted from memory.

SOURCE_ID: %s

EXISTING ENTITIES (if something matches one of these, use its EXACT name as "entity"; only emit a new entity if it is genuinely absent):
%s

CONVERSATION LOG:
%s
"""

KEY_IN_BULLET = re.compile(r"^- ([\w-]+)::")


def build_catalog(vault: Path) -> str:
    """Compact catalog of existing entities and their fact keys.

    Showing the keys is the upstream fix for key drift. If a project already
    carries a ``target`` fact, the extractor must reuse ``target`` rather than
    inventing ``launch_target``. Fixing drift at generation time is safe; fixing
    it afterwards by merging similar-looking keys is not, because two keys that
    look alike are not reliably the same slot.
    """
    from .config import ENTITY_FOLDERS

    lines = []
    for folder in ENTITY_FOLDERS:
        directory = Path(vault) / folder
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.md")):
            frontmatter, body = core.read_note(path)
            name = body.splitlines()[0].lstrip("# ").strip() if body.strip() else path.stem
            aliases = ", ".join(str(a) for a in (frontmatter.get("aliases") or []))
            current, _, _ = core.section(body, "## Current facts")
            keys: list[str] = []
            for bullet in current:
                match = KEY_IN_BULLET.match(bullet.strip())
                if match and match.group(1) not in keys:
                    keys.append(match.group(1))
            line = f"- {name}" + (f" (aka: {aliases})" if aliases else "")
            if keys:
                line += f" [existing keys: {', '.join(keys[:12])}]"
            lines.append(line)
    return "\n".join(lines) or "(vault is empty)"


def extractor_cmd() -> list[str]:
    """LEEL_EXTRACTOR_CMD if set; otherwise whichever agent is installed.

    `claude -p` when Claude Code is here, else a free agent (OpenCode on a
    free model), so a machine with no paid subscription still distils memory.
    """
    explicit = config_env("EXTRACTOR_CMD", "")
    if explicit:
        return shlex.split(explicit)
    from . import adapters
    a = adapters.extractor()
    return a.extract_argv() if a else shlex.split(DEFAULT_EXTRACTOR_CMD)


def _extract_cwd(cmd: list[str]) -> str | None:
    """Agents that file every run as a session (OpenCode) run in Leel's own
    folder, so extraction calls never show up among your sessions."""
    if cmd and Path(cmd[0]).name == "opencode":
        from .adapters import EXTRACT_DIR
        EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
        return str(EXTRACT_DIR)
    return None


def extractor_input_mode() -> str:
    """``stdin`` (default) or ``argv``. Anything else raises ValueError."""
    mode = (config_env("EXTRACTOR_INPUT") or "stdin").strip().lower()
    if mode not in EXTRACTOR_INPUT_MODES:
        raise ValueError(
            f"LEEL_EXTRACTOR_INPUT={mode!r} is not one of {', '.join(EXTRACTOR_INPUT_MODES)}")
    return mode


def call_extractor(cmd: list[str], prompt: str, timeout: int = EXTRACTOR_TIMEOUT
                   ) -> subprocess.CompletedProcess:
    """The one place the extractor is executed, so `extract()` and
    `check_extractor()` can never disagree about how the prompt is delivered.

    Raises ValueError (bad LEEL_EXTRACTOR_INPUT), OSError (missing binary,
    E2BIG in argv mode, permission), or subprocess.TimeoutExpired.
    """
    from .hooks import mark_skip_hooks
    env = dict(os.environ)
    mark_skip_hooks(env)  # our own model call: hooks must not capture or inject it
    cwd = _extract_cwd(cmd)
    if extractor_input_mode() == "argv":
        return subprocess.run(cmd + [prompt], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL, env=env, cwd=cwd)
    return subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                          timeout=timeout, env=env, cwd=cwd)


def _env_int(name: str, default: int, floor: int) -> int:
    try:
        return max(floor, int(config_env(name, default)))
    except ValueError:
        return default


def chunk_text(text: str, size: int) -> list[str]:
    """Split ``text`` into ordered pieces of at most ``size`` chars.

    Cuts prefer a blank line, then a newline, inside the back half of the
    window, so a message (and any quote inside it) is rarely split; a single
    line longer than ``size`` is hard-cut. Concatenating the pieces gives back
    ``text`` exactly.
    """
    chunks = []
    start = 0
    while len(text) - start > size:
        window_end = start + size
        cut = -1
        for sep in ("\n\n", "\n"):
            pos = text.rfind(sep, start + size // 2, window_end)
            if pos != -1:
                cut = pos + len(sep)
                break
        if cut == -1:
            cut = window_end
        chunks.append(text[start:cut])
        start = cut
    if start < len(text) or not chunks:
        chunks.append(text[start:])
    return chunks


def select_chunks(chunks: list[str], cap: int) -> list[int]:
    """Indices of the chunks to extract: all of them, or ``cap`` spread evenly
    from first to last (in order) when there are more than ``cap``."""
    n = len(chunks)
    if n <= cap:
        return list(range(n))
    if cap == 1:
        return [0]
    return sorted({round(i * (n - 1) / (cap - 1)) for i in range(cap)})


def extract(text: str, source_id: str, catalog: str) -> tuple[list[dict], bool]:
    """``extract_reason`` with the failure collapsed to a bool."""
    candidates, reason = extract_reason(text, source_id, catalog)
    return candidates, reason is not None


def extract_reason(text: str, source_id: str, catalog: str) -> tuple[list[dict], str | None]:
    """Ask the configured extractor for candidates. Failures degrade to [].

    A consolidation run that finds no extractor should be a no-op, not a crash:
    the captures stay marked unconsolidated and the next run picks them up.

    Returns ``(candidates, reason)``. ``reason`` is a short string only when
    the extractor itself is broken (missing binary, timeout, no JSON, malformed
    JSON) -- never when it ran fine and genuinely found nothing durable. That
    distinction is what lets the caller fail loud on "the extractor never ran"
    without also failing loud on "this session had nothing worth keeping".

    Long text is split into ordered chunks (see ``EXTRACTOR_CHUNK_CHARS``)
    and the candidates from every chunk are returned together. The caller
    still runs the GROUND check against the ORIGINAL full text, never against
    a chunk.
    """
    cmd = extractor_cmd()
    size = _env_int("EXTRACTOR_CHUNK_CHARS", EXTRACTOR_CHUNK_CHARS, MIN_CHUNK_CHARS)
    cap = _env_int("EXTRACTOR_MAX_CHUNKS", EXTRACTOR_MAX_CHUNKS, 1)
    chunks = chunk_text(text, size)
    picked = select_chunks(chunks, cap)
    if len(picked) < len(chunks):
        skipped = sum(len(chunks[i]) for i in range(len(chunks)) if i not in picked)
        print(f"  note: {source_id} is {len(text):,} chars ({len(chunks)} chunks of "
              f"<= {size:,}); capped at {cap} chunks spread across the capture, "
              f"{skipped:,} chars not sent to the extractor "
              f"(raise LEEL_EXTRACTOR_MAX_CHUNKS to cover more)", file=sys.stderr)
    elif len(chunks) > 1:
        print(f"  {source_id}: {len(text):,} chars in {len(chunks)} chunks", file=sys.stderr)

    # A source is all-or-nothing: if any chunk fails, its candidates from the
    # other chunks are dropped too and the source stays unconsolidated, so the
    # retry on the next pass starts clean instead of re-writing half of it.
    candidates: list[dict] = []
    for n, index in enumerate(picked, 1):
        label = source_id if len(picked) == 1 else f"{source_id} (chunk {n}/{len(picked)})"
        got, reason = _extract_one(cmd, EXTRACT_PROMPT % (source_id, catalog, chunks[index]), label)
        if reason is not None:
            return [], reason
        candidates += got
    for candidate in candidates:
        # The capture we actually read owns the evidence link.
        candidate["provenance"] = source_id
    return candidates, None


def _extract_one(cmd: list[str], prompt: str, label: str) -> tuple[list[dict], str | None]:
    def fail(reason: str, line: str):
        print(f"  ! {line}", file=sys.stderr)
        return [], reason

    try:
        completed = call_extractor(cmd, prompt)
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        return fail(f"extractor unavailable ({exc})",
                    f"extractor unavailable ({exc}); skipping {label}")

    out = completed.stdout
    start, end = out.find("{"), out.rfind("}")
    if start == -1 or end == -1:
        return fail("extractor returned no JSON", f"extractor returned no JSON for {label}")
    try:
        candidates = json.loads(out[start:end + 1]).get("candidates", [])
    except (json.JSONDecodeError, AttributeError):
        return fail("extractor JSON malformed", f"extractor JSON malformed for {label}")
    if not isinstance(candidates, list) or not all(isinstance(c, dict) for c in candidates):
        return fail("extractor JSON malformed (candidates is not a list of objects)",
                    f"extractor JSON malformed for {label} (candidates is not a list "
                    f"of objects)")
    return candidates, None


# The preflight prompt. A module constant so `backfill` can recognise the
# transcript this call leaves behind in ~/.claude/projects (see
# backfill.is_mem_own).
PROBE_PROMPT = 'Reply with exactly this JSON and nothing else: {"candidates": []}'


def check_extractor(cmd: list[str] | None = None, timeout: int = EXTRACTOR_TIMEOUT) -> tuple[bool, str]:
    """Preflight: does the configured extractor actually run?

    Used both by `python3 -m leel check-extractor` (run before onboarding)
    and by the loud end-of-run failure in `run()` (run after the fact, once a
    whole pass has come back with zero facts). Same probe, same message, so
    the two surfaces never disagree about what is wrong.
    """
    cmd = cmd or extractor_cmd()
    if not cmd:
        return False, "LEEL_EXTRACTOR_CMD is set to an empty command."
    try:
        extractor_input_mode()
    except ValueError as exc:
        return False, str(exc)
    if shutil.which(cmd[0]) is None:
        return False, EXTRACTOR_FIX_MSG.format(
            cmd=" ".join(cmd), reason=f"{cmd[0]!r} not found on PATH")

    try:
        completed = call_extractor(cmd, PROBE_PROMPT, timeout)
    except subprocess.TimeoutExpired:
        return False, EXTRACTOR_FIX_MSG.format(
            cmd=" ".join(cmd), reason=f"timed out after {timeout}s")
    except OSError as exc:
        return False, EXTRACTOR_FIX_MSG.format(cmd=" ".join(cmd), reason=str(exc))

    out = completed.stdout
    if "{" not in out or "}" not in out:
        detail = (completed.stderr or out or "no output").strip()[:200]
        return False, EXTRACTOR_FIX_MSG.format(
            cmd=" ".join(cmd), reason=f"ran but produced no JSON ({detail!r})")
    return True, f"extractor {' '.join(cmd)!r} is configured and responds with JSON."


def main_check_extractor(argv=None) -> int:
    ok, message = check_extractor()
    print(("OK: " if ok else "FAIL: ") + message)
    return 0 if ok else 1


def pending_sources(vault: Path) -> list[tuple[Path, str]]:
    vault = Path(vault)
    sources = sorted((vault / "episodic" / "inbox").glob("*.md"))
    sources += sorted((vault / "episodic" / "sessions").glob("*.md"))
    out = []
    for path in sources:
        frontmatter, body = core.read_note(path)
        if frontmatter.get("consolidated") is True:
            continue
        out.append((path, body))
    return out


def mark_consolidated(path: Path, expected_body: str | None = None) -> bool:
    """Flip a source to ``consolidated: true``. Returns whether it did.

    With ``expected_body``, only if the source still says what was extracted.
    Passes now run in the background while sessions continue, so a remember
    can append to the inbox file, or a Stop hook can rewrite a session capture
    with more turns, between extraction and this call. Marking it anyway would
    retire text no extractor ever saw. Left unmarked, the next pass reads it
    whole; the already-written facts are re-proposed and supersession makes
    that idempotent.
    """
    try:
        frontmatter, body = core.read_note(path)
    except OSError:
        return False
    if frontmatter.get("consolidated") is True:
        return False
    if expected_body is not None and body != expected_body:
        print(f"  {path.name} changed during the pass; left for the next one",
              file=sys.stderr)
        return False
    frontmatter["consolidated"] = True
    lines = ["---"] + [f"{k}: {core._dump_scalar(v)}" for k, v in frontmatter.items()] + ["---", ""]
    path.write_text("\n".join(lines) + body.rstrip("\n") + "\n", encoding="utf-8")
    return True


def git_commit(message: str, root: Path = REPO_ROOT) -> None:
    if not (Path(root) / ".git").exists():
        return
    subprocess.run(["git", "-C", str(root), "add", "vault"], capture_output=True)
    subprocess.run(["git", "-C", str(root), "commit", "-m", message], capture_output=True)


def process_source(path: Path, body: str, catalog: str, indent: str = "  ",
                   known: list[dict] | None = None
                   ) -> tuple[list[dict], list[dict], str | None]:
    """Extract and ground one source, isolated from every other source.

    Returns ``(grounded, dropped, error)``. ``error`` is None on success
    (including "ran fine, nothing durable"). Any failure, an extractor problem
    or an unexpected exception anywhere in extraction or grounding, comes back
    as an error string with no candidates, so one poison source can never
    take the rest of the pass down with it. The GROUND check always runs
    against ``body``, the original full source text, never a chunk of it.
    ``known`` is the vault's entity list (``core.known_entities``), so the
    support half of the check can tell a quote about somebody else.
    """
    try:
        raw, reason = extract_reason(body, path.stem, catalog)
        if reason is not None:
            return [], [], reason
        grounded, dropped = core.ground_check(raw, body, known)
    except Exception as exc:  # isolation boundary: report, never propagate
        reason = f"{type(exc).__name__}: {exc}"
        print(f"{indent}! extractor failed on {path.stem}: {reason}", file=sys.stderr)
        return [], [], reason
    for item in dropped:
        detail = f" [{item['_detail']}]" if item.get("_detail") else ""
        print(f"{indent}UNGROUNDED ({item['_reason']}): "
              f"{str(item.get('content') or item.get('title'))[:70]!r}{detail}", file=sys.stderr)
    return grounded, dropped, None


def failure_message(failed_sources: list[dict]) -> str:
    """The loud end-of-run message. Asks check_extractor() what is wrong; if
    the extractor itself answers fine, the problem is in those sources, so say
    which ones and why instead of a contradictory "FAIL: ... responds"."""
    ok, message = check_extractor()
    if not ok:
        return message
    names = ", ".join(f["source"] for f in failed_sources)
    reasons = "; ".join(sorted({f["reason"] for f in failed_sources}))
    return (f"the extractor responds to a probe, but {len(failed_sources)} source(s) "
            f"failed ({names}: {reasons}) and nothing was extracted from the rest. "
            f"The failed ones stay unconsolidated and are retried next pass.")


def run(vault: Path, fixture: Path | None = None, dry_run: bool = False, commit: bool = False) -> dict:
    vault = Path(vault)
    candidates: list[dict] = []
    discarded: list[dict] = []
    sources: list[tuple[Path, str]] = []

    if fixture:
        payload = json.loads(Path(fixture).read_text(encoding="utf-8"))
        raw = payload.get("candidates", [])
        source_text = payload.get("source")
        if source_text:
            raw, dropped = core.ground_check(raw, source_text, core.known_entities(vault))
            discarded += dropped
            for item in dropped:
                detail = f" [{item['_detail']}]" if item.get("_detail") else ""
                print(f"  UNGROUNDED ({item['_reason']}): "
                      f"{str(item.get('content') or item.get('title'))[:70]!r}{detail}",
                      file=sys.stderr)
        candidates = raw
    any_processed = False
    failed_sources: list[dict] = []
    if not fixture:
        catalog = build_catalog(vault)
        known = core.known_entities(vault)
        for path, body in pending_sources(vault):
            print(f"extracting: {path.name}")
            grounded, dropped, error = process_source(path, body, catalog, known=known)
            any_processed = True
            candidates += grounded
            discarded += dropped
            # Only a source the extractor actually ran on gets marked
            # consolidated. One that failed (missing binary, timeout, E2BIG,
            # bad output, any exception) stays unconsolidated so a fixed
            # extractor picks it up on the next run instead of it being
            # silently lost the moment the dependency comes back.
            if error is None:
                sources.append((path, body))
            else:
                failed_sources.append({"source": path.stem, "reason": error})

    report = core.apply_candidates(vault, candidates) if not dry_run else {
        "kept": [], "rejected": [], "log": ["(dry run: nothing written)"]
    }
    report["ungrounded"] = discarded
    report["failed_sources"] = failed_sources

    # Loud failure: sources were actually processed, at least one extraction
    # call failed (missing binary, timeout, unparsable output), and NOTHING
    # came out of the extraction step at all -- not one grounded candidate,
    # not one ungrounded drop. That combination can only mean the extractor
    # never produced usable output; it is not the "this session had nothing
    # durable" case, since a working extractor that legitimately finds nothing
    # still returns a clean `candidates: []` without ever setting `failed`.
    # (Checked against raw extraction output, not `report["kept"]`/
    # `"rejected"`, because those are hardcoded empty on --dry-run.)
    # A partial failure (some sources failed, others produced output) is not
    # this case: it exits 0 and lists the failed sources in the summary.
    report["extractor_failed"] = False
    if any_processed and failed_sources and not candidates and not discarded:
        report["extractor_failed"] = True
        report["extractor_message"] = failure_message(failed_sources)

    if not dry_run:
        for path, body in sources:
            mark_consolidated(path, body)
        if commit:
            git_commit(
                f"memory: consolidate: +{len(report['kept'])} facts, "
                f"{len(report['rejected'])} rejected, {len(discarded)} ungrounded"
            )
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="leel consolidate")
    parser.add_argument("--fixture", help="JSON file of candidates; skips the model")
    parser.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    parser.add_argument("--commit", action="store_true", help="git commit the vault afterwards")
    args = parser.parse_args(argv)

    if args.fixture or args.dry_run:
        report = run(vault_path(), Path(args.fixture) if args.fixture else None,
                     dry_run=args.dry_run, commit=args.commit)
    else:
        # A real pass takes the vault lock and records its outcome, whoever runs
        # it (a person, the window, cron, or the SessionStart background pass),
        # so `leel status` / `leel doctor` see every pass and two never overlap.
        from . import autopass
        report, holder = autopass.consolidate_locked(
            vault_path(), config_env("PASS_TRIGGER", "manual"), commit=args.commit)
        if report is None:
            holder = holder or {}
            print(f"a consolidation pass is already running on this vault "
                  f"(pid {holder.get('pid')}, started {autopass.iso(holder.get('started'))}); "
                  f"not starting a second one. Watch it: {autopass.log_path(vault_path())}")
            return 0

    print(f"\nkept {len(report['kept'])}, rejected {len(report['rejected'])}, "
          f"ungrounded {len(report['ungrounded'])}")
    failed_sources = report.get("failed_sources") or []
    if failed_sources:
        print(f"failed {len(failed_sources)} (left unconsolidated, retried next pass): "
              + ", ".join(f["source"] for f in failed_sources))
        for item in failed_sources:
            print(f"  FAILED: {item['source']}: {item['reason']}")
    for item in report["rejected"]:
        print(f"  REJECT: {item['content']!r}: {item['reason']}")
    for line in report["log"]:
        print(f"  wrote: {line}")

    if report.get("extractor_failed"):
        print(f"\nFAIL: {report['extractor_message']}", file=sys.stderr)
        return 1
    return 0
