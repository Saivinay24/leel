"""Cross-entity supersession (track CC7).

Repro from the end-to-end benchmark: the extractor filed "nine months of runway"
on a project (key ``funding``) and, months later, "runway is five months now, not
nine" on a goal (key ``status``). Within-entity supersession never fired, so the
stale value stayed under Current facts. Synthetic names only; nothing here is
keyed to the demo persona.
"""
from __future__ import annotations

from leel import core, indexer, supersede


def fact(entity, key, content, quote, valid_from, entity_type="project", **extra):
    return {"kind": "fact", "entity": entity, "entity_type": entity_type, "key": key,
            "content": content, "quote": quote, "salience": 8, "category": "state",
            "valid_from": valid_from, "provenance": f"{valid_from}-src", **extra}


def body(vault, folder, stem):
    return core.read_note(vault / folder / f"{stem}.md")[1]


def current(vault, folder, stem):
    return "\n".join(core.section(body(vault, folder, stem), "## Current facts")[0])


def history(vault, folder, stem):
    return "\n".join(core.section(body(vault, folder, stem), "## History")[0])


RUNWAY_OLD = fact("Orchard", "funding", "Runway is nine months of savings at the current burn rate.",
                  "nine months of savings at the current burn", "2026-04-08")
RUNWAY_UPDATE = fact("Money runway", "status",
                     "Runway is now five months, down from nine, after the invoice slipped.",
                     "runway is five months now, not nine", "2026-07-14",
                     entity_type="goal", aliases=["runway"])


def test_explicit_update_closes_the_stale_value_on_another_entity(tmp_path):
    core.apply_candidates(tmp_path, [RUNWAY_OLD])
    report = core.apply_candidates(tmp_path, [RUNWAY_UPDATE])

    assert "nine months" not in current(tmp_path, "projects", "orchard")
    closed = history(tmp_path, "projects", "orchard")
    assert "nine months of savings" in closed
    assert "valid_to: 2026-07-14, valid_from: 2026-04-08" in closed
    assert "provenance: [[2026-04-08-src]]" in closed            # original provenance kept
    assert "superseded_by: [[money-runway]] status" in closed
    assert "superseded_in: [[2026-07-14-src]]" in closed
    assert closed.rstrip().endswith("[superseded]")
    assert "five months" in current(tmp_path, "goals", "money-runway")
    assert any("stale across entities" in line for line in report["log"])


def test_closed_bullet_round_trips_through_the_index(tmp_path):
    core.apply_candidates(tmp_path, [RUNWAY_OLD, RUNWAY_UPDATE])
    index = indexer.write_index(tmp_path)
    node = next(n for n in index["nodes"] if n["stem"] == "orchard")
    assert not any("nine months" in f["value"] for f in node["facts"])
    old = next(f for f in node["history"] if "nine months" in f["value"])
    assert old["valid_to"] == "2026-07-14" and old["provenance"] == "2026-04-08-src"


def test_negative_two_entities_with_different_values_do_not_touch(tmp_path):
    """Two projects legitimately have different team sizes. An update on one,
    even one that names the other's number as the replaced value, must not
    close the other: nothing links them."""
    core.apply_candidates(tmp_path, [
        fact("Orchard", "team", "Team of nine people.", "a team of nine people", "2026-03-01")])
    core.apply_candidates(tmp_path, [
        fact("Lantern", "team", "Team is five people now.", "team is five people now, not nine",
             "2026-06-01")])
    assert "Team of nine people" in current(tmp_path, "projects", "orchard")
    assert "superseded" not in history(tmp_path, "projects", "orchard")
    assert "five people" in current(tmp_path, "projects", "lantern")


def test_negative_no_update_marker_no_cross_entity_close(tmp_path):
    core.apply_candidates(tmp_path, [RUNWAY_OLD])
    core.apply_candidates(tmp_path, [{**RUNWAY_UPDATE, "quote": "runway is five months"}])
    assert "nine months" in current(tmp_path, "projects", "orchard")


def test_negative_same_number_different_unit(tmp_path):
    core.apply_candidates(tmp_path, [
        fact("Orchard", "deck", "The runway deck has nine cards.", "nine cards", "2026-04-08")])
    core.apply_candidates(tmp_path, [RUNWAY_UPDATE])
    assert "nine cards" in current(tmp_path, "projects", "orchard")


def test_negative_old_fact_newer_than_the_update_is_kept(tmp_path):
    core.apply_candidates(tmp_path, [{**RUNWAY_OLD, "valid_from": "2026-08-01"}])
    core.apply_candidates(tmp_path, [RUNWAY_UPDATE])
    assert "nine months" in current(tmp_path, "projects", "orchard")


def test_negative_old_fact_already_states_the_new_value(tmp_path):
    core.apply_candidates(tmp_path, [
        fact("Orchard", "funding", "Runway fell from nine months to five months.",
             "fell from nine months to five months", "2026-07-10")])
    core.apply_candidates(tmp_path, [RUNWAY_UPDATE])
    assert "nine months to five months" in current(tmp_path, "projects", "orchard")


def test_quote_naming_the_old_entity_links_them(tmp_path):
    core.apply_candidates(tmp_path, [
        fact("Orchard", "target", "Demo aimed at the June festival.", "demo for june",
             "2026-04-08")])
    core.apply_candidates(tmp_path, [
        fact("Ship the demo", "state", "Aimed at October now.",
             "the orchard demo moved from june to october", "2026-07-05", entity_type="goal")])
    assert "June" not in current(tmp_path, "projects", "orchard")
    assert "June festival" in history(tmp_path, "projects", "orchard")


def test_updates_in_reads_only_explicit_replacements():
    assert supersede.updates_in("runway is five months now, not nine") == [
        {"old": ("num", 9), "unit": "months", "new": [("num", 5)]}]
    assert supersede.updates_in("we moved the launch from june to october")[0]["old"] == ("month", 6)
    assert supersede.updates_in("i'm not signing anything yet") == []
    assert supersede.updates_in("twelve weeks from monday") == []
    assert supersede.updates_in("runway is five months") == []
