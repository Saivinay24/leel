"""GROUND must check that the quote SUPPORTS the candidate, not only that it exists.

Before this, ``core.ground_check`` kept any candidate whose quote appeared in the
source, so a real quote carrying a false value (or attached to the wrong person)
went straight into the vault with a provenance link that made it look trustworthy.
Cases (a) and (b) are the planted failures; (c) and (d) must keep passing.
"""
from __future__ import annotations

from leel import core

LAUNCH_SRC = (
    "### user\n\nquick update on Harbor. we moved the launch to April 2 because the "
    "payments review slipped. ten people are on the beta list now and the engine is "
    "godot 4, nothing else changed.\n\n### assistant\n\nNoted.\n"
)
PEOPLE_SRC = (
    "### user\n\npriya raman is the producer on their side, she's the one i report to.\n\n"
    "### assistant\n\nAnd audio?\n\n"
    "### user\n\nlater. i'll sort that out next month.\n"
)


def fact(entity, key, content, quote, entity_type="project", **extra):
    return {"kind": "fact", "entity": entity, "entity_type": entity_type, "key": key,
            "content": content, "quote": quote, "salience": 7, "category": "fact", **extra}


def one(cand, source, known=None):
    grounded, dropped = core.ground_check([cand], source, known_entities=known)
    return grounded, dropped


# --------------------------------------------------------------------------- #
# (a) real quote, false value
# --------------------------------------------------------------------------- #

def test_a_real_quote_false_date_is_rejected():
    kept, dropped = one(fact("Harbor", "target", "launch date is March 14",
                             "we moved the launch to April 2"), LAUNCH_SRC)
    assert kept == []
    assert dropped[0]["_reason"] == "quote does not support value"
    assert "march 14" in dropped[0]["_detail"].lower()


def test_a_real_quote_false_number_is_rejected():
    kept, dropped = one(fact("Harbor", "beta", "twelve people on the beta list",
                             "ten people are on the beta list"), LAUNCH_SRC)
    assert kept == [] and dropped[0]["_reason"] == "quote does not support value"


def test_a_real_quote_false_digit_number_is_rejected():
    kept, dropped = one(fact("Harbor", "engine", "built in Godot 3",
                             "the engine is godot 4"), LAUNCH_SRC)
    assert kept == [] and dropped[0]["_reason"] == "quote does not support value"


def test_a_real_quote_false_name_is_rejected():
    kept, dropped = one(fact("Harbor", "engine", "the engine is Unity",
                             "the engine is godot 4"), LAUNCH_SRC)
    assert kept == [] and dropped[0]["_reason"] == "quote does not support value"
    assert "unity" in dropped[0]["_detail"].lower()


# --------------------------------------------------------------------------- #
# (b) real quote about a different entity
# --------------------------------------------------------------------------- #

def test_b_quote_about_another_person_is_rejected():
    known = [{"name": "Priya Raman", "type": "person", "aliases": ["Priya"]},
             {"name": "Ines Barros", "type": "person", "aliases": ["Ines"]}]
    cand = fact("Ines Barros", "role", "producer on the client side, the one the user reports to",
                "priya raman is the producer on their side", entity_type="person")
    kept, dropped = one(cand, PEOPLE_SRC, known)
    assert kept == []
    assert dropped[0]["_reason"] == "quote does not support entity"
    assert "priya raman" in dropped[0]["_detail"].lower()


def test_b_other_entity_known_only_from_the_batch():
    """No catalog passed: the other candidates in the same batch are the known set."""
    right = fact("Priya Raman", "role", "producer on the client side",
                 "priya raman is the producer on their side", entity_type="person")
    wrong = fact("Ines Barros", "role", "producer on the client side",
                 "priya raman is the producer on their side", entity_type="person")
    grounded, dropped = core.ground_check([right, wrong], PEOPLE_SRC)
    assert [c["entity"] for c in grounded] == ["Priya Raman"]
    assert [d["_reason"] for d in dropped] == ["quote does not support entity"]


# --------------------------------------------------------------------------- #
# (c) real quote, correct value: still kept
# --------------------------------------------------------------------------- #

def test_c_correct_value_is_kept():
    for cand in (
        fact("Harbor", "target", "launch moved to April 2", "we moved the launch to April 2"),
        fact("Harbor", "beta", "ten people on the beta list", "ten people are on the beta list"),
        fact("Harbor", "engine", "built in Godot 4", "the engine is godot 4"),
    ):
        kept, dropped = one(cand, LAUNCH_SRC)
        assert dropped == [], dropped
        assert kept == [cand]


def test_c_correct_entity_is_kept():
    known = [{"name": "Priya Raman", "type": "person", "aliases": ["Priya"]}]
    cand = fact("Priya Raman", "role", "producer on the client side",
                "priya raman is the producer on their side", entity_type="person")
    kept, dropped = one(cand, PEOPLE_SRC, known)
    assert dropped == [] and kept == [cand]


def test_c_other_entity_as_the_object_of_the_fact_is_kept():
    """'it pays for Tidewright' about Harbourlight: Tidewright is the object, named in the content."""
    src = "signed the Harbourlight contract today. it pays for Tidewright, that's the only reason i took it."
    known = [{"name": "Tidewright", "type": "project"}, {"name": "Harbourlight", "type": "project"}]
    cand = fact("Harbourlight", "purpose", "contract work whose only job is funding Tidewright",
                "it pays for Tidewright, that's the only reason i took it")
    kept, dropped = one(cand, src, known)
    assert dropped == [] and kept == [cand]


# --------------------------------------------------------------------------- #
# (d) faithful values written differently: still kept
# --------------------------------------------------------------------------- #

def test_d_dates_written_differently_are_kept():
    for content in ("launch moved to 2 April", "launch moved to 2026-04-02",
                    "launch is now April 2nd", "launch moved to April", "launch: Apr 2, 2026"):
        kept, dropped = one(fact("Harbor", "target", content, "we moved the launch to April 2"),
                            LAUNCH_SRC)
        assert dropped == [], (content, dropped)


def test_d_numbers_written_differently_are_kept():
    for content in ("10 people on the beta list", "beta list has ten people"):
        kept, dropped = one(fact("Harbor", "beta", content, "ten people are on the beta list"),
                            LAUNCH_SRC)
        assert dropped == [], (content, dropped)
    src = "pipeworks hit twenty six stars in a day."
    kept, dropped = one(fact("Pipeworks", "stars", "26 GitHub stars on day one",
                             "twenty six stars in a day"), src)
    # "GitHub" is not in the source: an unsupported name, so this one must go.
    assert dropped and dropped[0]["_reason"] == "quote does not support value"
    kept, dropped = one(fact("Pipeworks", "stars", "26 stars in a single day",
                             "twenty six stars in a day"), src)
    assert dropped == [], dropped


def test_d_iso_date_in_source_matches_spelled_out_value():
    src = "the publisher call is booked for 2026-08-03, confirmed by email."
    kept, dropped = one(fact("Longshore", "call", "publisher call on August 3",
                             "the publisher call is booked for 2026-08-03"), src)
    assert dropped == [], dropped
    kept, dropped = one(fact("Longshore", "call", "publisher call on August 4",
                             "the publisher call is booked for 2026-08-03"), src)
    assert dropped and dropped[0]["_reason"] == "quote does not support value"


# --------------------------------------------------------------------------- #
# nothing that existed is loosened
# --------------------------------------------------------------------------- #

def test_existing_reasons_unchanged():
    grounded, dropped = core.ground_check([
        fact("Harbor", "x", "no quote at all", ""),
        fact("Harbor", "y", "launch moved to April 2", "this sentence is not in the source"),
    ], LAUNCH_SRC)
    assert grounded == []
    assert [d["_reason"] for d in dropped] == ["no quote", "quote not found in source"]


def test_events_are_checked_on_title():
    ev = {"kind": "event", "subtype": "decision", "title": "Moved the Harbor launch to March 14",
          "entities": ["Harbor"], "salience": 7, "category": "decision",
          "quote": "we moved the launch to April 2"}
    grounded, dropped = core.ground_check([ev], LAUNCH_SRC)
    assert grounded == [] and dropped[0]["_reason"] == "quote does not support value"
    ok = {**ev, "title": "Moved the Harbor launch to April 2"}
    grounded, dropped = core.ground_check([ok], LAUNCH_SRC)
    assert dropped == [] and grounded == [ok]


# --------------------------------------------------------------------------- #
# a false value that sits elsewhere in the window
# --------------------------------------------------------------------------- #

RUNWAY_SRC = ("five months of runway as of july. it was nine before the contract paused. "
              "the demo ships in october, that's twelve weeks from monday.")


def test_false_value_present_elsewhere_in_window_is_rejected():
    for content in ("five months of runway as of October", "twelve months of runway"):
        kept, dropped = one(fact("Runway", "state", content, "five months of runway as of july",
                                 entity_type="concept"), RUNWAY_SRC)
        assert kept == [] and dropped[0]["_reason"] == "quote does not support value", content


def test_claim_may_add_a_value_from_the_context():
    kept, dropped = one(fact("Runway", "state", "five months of runway as of July, down from nine",
                             "five months of runway as of july", entity_type="concept"), RUNWAY_SRC)
    assert dropped == [] and len(kept) == 1


# --------------------------------------------------------------------------- #
# end to end: the unsupported candidate is reported, never silently dropped
# --------------------------------------------------------------------------- #

def test_consolidate_reports_unsupported_with_reason(tmp_path, capsys):
    import json

    from leel import consolidate

    vault = tmp_path / "vault"
    (vault / "people").mkdir(parents=True)
    (vault / "people" / "priya-raman.md").write_text(
        "---\nid: priya-raman\ntype: person\naliases: [Priya]\n---\n# Priya Raman\n", encoding="utf-8")
    (vault / "people" / "ines-barros.md").write_text(
        "---\nid: ines-barros\ntype: person\naliases: [Ines]\n---\n# Ines Barros\n", encoding="utf-8")
    fixture = tmp_path / "fx.json"
    fixture.write_text(json.dumps({"source": LAUNCH_SRC + PEOPLE_SRC, "candidates": [
        fact("Harbor", "target", "launch moved to April 2", "we moved the launch to April 2"),
        fact("Harbor", "target", "launch date is March 14", "we moved the launch to April 2"),
        # the wrong person: only the vault catalog knows Priya is a person
        fact("Ines Barros", "role", "producer on the client side",
             "priya raman is the producer on their side", entity_type="person"),
    ]}), encoding="utf-8")
    report = consolidate.run(vault, fixture=fixture)
    assert len(report["kept"]) == 1
    reasons = sorted(d["_reason"] for d in report["ungrounded"])
    assert reasons == ["quote does not support entity", "quote does not support value"]
    err = capsys.readouterr().err
    assert "UNGROUNDED (quote does not support value)" in err and "march 14" in err.lower()
