"""A lesser note has to match the message itself, in a vault big enough to confuse."""
from leel import recall as rc


def hit(rel, dfs, total=500):
    return {"stem": f"n{rel}", "_raw_rel": rel, "_hit_df": dfs, "_total": total}


def test_a_note_sharing_one_word_rides_along_no_more():
    best, two, one = hit(4.0, [3]), hit(1.0, [40, 90]), hit(0.9, [40])
    assert rc._strong({}, "q", [one, best, two]) == [best, two]


def test_the_best_hit_always_stays_and_small_vaults_are_left_alone():
    assert rc._strong({}, "q", [hit(2.0, [7])]) == [hit(2.0, [7])]
    small = [hit(4.0, [3], total=54), hit(0.9, [9], total=54)]
    assert rc._strong({}, "q", small) == small


def test_the_rule_is_on_by_default_and_the_floor_is_off():
    assert rc.HIT_MIN_TERMS == 2 and rc.HIT_FLOOR == 0 and rc.HIT_MIN_VAULT == 100


def test_a_direct_question_puts_the_match_first():
    index = {"edges": [], "nodes": [
        {"stem": "old-answer", "type": "event", "tokens": ["ferry", "harbour", "ticket"],
         "name_tokens": [], "updated": "2020-01-01", "salience": 1},
        {"stem": "new-brush", "type": "event", "tokens": ["ticket"] + [f"w{i}" for i in range(40)],
         "name_tokens": [], "updated": "2999-01-01", "salience": 10}]}
    question = "which ferry ticket for the harbour"
    assert rc.score(index, question)[0]["stem"] == "new-brush"          # overheard: recency leads
    assert rc.score(index, question, weight=rc.ASKED_RELEVANCE_WEIGHT)[0]["stem"] == "old-answer"
