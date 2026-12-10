"""The drafted answer cards: every quoted passage is in the official text, every number in an
answer is in its passages, and nothing is marked live without a review date."""

import csv
from pathlib import Path

from scripts.check_card_evidence import check, numbers, norm

ROOT = Path(__file__).resolve().parents[1]


def test_drafted_cards_match_their_passages():
    problems, located = check()
    assert problems == []
    assert len(located) >= 260


def test_no_card_is_live_without_a_review():
    with (ROOT / "data" / "cards" / "cards.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["status"] != "draft":
                assert row["checked_on"] and row["reviewer"], row["card_id"]


def test_pidgin_answers_come_from_a_named_pidgin_speaker():
    with (ROOT / "data" / "cards" / "evidence.csv").open(encoding="utf-8", newline="") as f:
        evidence_ids = {r["card_id"] for r in csv.DictReader(f)}
    with (ROOT / "data" / "cards" / "cards.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["card_id"] in evidence_ids and row["lang"] == "pcm":
                assert row["answer"] == "" or row["reviewer"], row["card_id"]


def test_numbers_reads_digits_amounts_times_and_words():
    assert numbers("₦100,000 or 8.30am, seven days") == {"100000", "830", "7"}
    assert numbers("one-quarter in two-thirds") == {"4", "3"}


def test_norm_folds_quotes_and_space():
    assert norm("Voters’  Card\n“X”") == "voters' card \"x\""


def test_cant_confirm_card_has_a_drafted_english_line():
    with (ROOT / "data" / "cards" / "cards.csv").open(encoding="utf-8", newline="") as f:
        rows = {(r["card_id"], r["lang"]): r for r in csv.DictReader(f)}
    c000 = rows[("C-000", "en")]["answer"]
    assert c000.startswith("We can't confirm that.")
    assert not {"false", "fake", "lie"} & set(c000.lower().replace(".", " ").split())
