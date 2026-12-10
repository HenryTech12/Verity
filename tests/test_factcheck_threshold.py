"""scripts/choose_factcheck_threshold.py and eval/run_factcheck_eval.py (E7): no network."""

import csv

from eval import run_factcheck_eval as rfe
from scripts import choose_factcheck_threshold as cft

DEV_CARDS = "tests/dev_claim_cards.json"


def test_dev_cards_are_marked_test_only():
    import json

    data = json.load(open(DEV_CARDS, encoding="utf-8"))
    assert "DEVELOPMENT ONLY" in data["_note"]
    for card in data["factchecks"] + data["statements"]:
        assert card["summary"]["en"].startswith("TEST ")
        assert card["id"][2] == "9"  # F-9xx / S-9xx, like the C-9xx dev answer cards


def test_suggested_threshold_sits_above_every_none_row_and_no_row_hits_the_wrong_card(capsys):
    assert cft.main(["--cards-json", DEV_CARDS, "--dev", "tests/dev_factcheck.csv"]) == 0
    store = cft.load_store(cards_json=DEV_CARDS)
    from engine.factchecks import FactCheckMatcher
    from engine.normalize import load_variants

    scored = cft.score_rows(FactCheckMatcher(store, load_variants("data/spelling_variants.csv")),
                            cft.read_dev("tests/dev_factcheck.csv"))
    result = cft.suggest(scored)
    assert all(r["score"] < result["threshold"] for r in scored if r["expected"] == "none")
    assert result["wrong"] == []
    assert "Suggested FACTCHECK_THRESHOLD=" in capsys.readouterr().out


def test_near_misses_never_reach_a_card():
    from engine.factchecks import FactCheckMatcher

    store = cft.load_store(cards_json=DEV_CARDS)
    m = FactCheckMatcher(store)
    for text in ("The INEC chairman has resigned", "The deputy governor has died", "The presidential election has been moved",
                 "How do I vote?", "What is BVAS?"):
        assert cft.top(m, text) == (None, 0.0), text


def test_dev_set_does_not_overlap_the_frozen_test_sets():
    dev = {r["text"].strip().lower() for r in csv.DictReader(open("tests/dev_factcheck.csv", encoding="utf-8"))}
    frozen = {r["text"].strip().lower() for r in csv.DictReader(open("eval/test_set.csv", encoding="utf-8"))}
    frozen |= {r["text"].strip().lower() for r in csv.DictReader(open("eval/factcheck_test.csv", encoding="utf-8"))}
    assert dev & frozen == set()


def test_eval_scores_right_unconfirmed_and_wrong(tmp_path, capsys):
    test = tmp_path / "t.csv"
    test.write_text("id,text,forwarded,expected\n"
                    "R-1,a,true,F-001\nR-2,b,true,S-001\nR-3,c,false,none\nR-4,d,true,none\nR-5,e,true,F-002\n")
    replies = {"a": "F-001", "b": "S-001", "c": "C-000", "d": "C-002", "e": "F-001"}
    calls = []

    def ask(text, forwarded):
        calls.append(forwarded)
        return {"card_id": replies[text], "type": "factcheck"}

    assert rfe.main(["--test", str(test)], ask=ask, out_dir=tmp_path / "out") == 1  # one wrong card
    out = capsys.readouterr().out
    assert "Right claim card:             2/3" in out
    assert "Can't confirm when expected:  2/2" in out
    assert "WRONG claim card (target 0):  1" in out and "R-5: got F-001, expected F-002" in out
    assert calls == [True, True, False, True, True]
    written = list((tmp_path / "out").glob("factcheck_*.csv"))[0].read_text()
    assert "a," not in written  # no message text in results


def test_eval_with_an_empty_test_set_says_muiz_writes_it(capsys, tmp_path):
    # An empty sheet, not the frozen eval/factcheck_test.csv (which now has rows).
    empty = tmp_path / "factcheck_test.csv"
    empty.write_text(",".join(rfe.COLUMNS) + "\n", encoding="utf-8")
    assert rfe.main(["--test", str(empty)], ask=lambda *a: {}) == 1
    assert "Muiz writes it" in capsys.readouterr().out
