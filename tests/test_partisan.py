"""The partisan-question check (engine/partisan.py)."""

import csv

import pytest

from engine.normalize import load_variants, normalize
from engine.partisan import is_partisan
from tests.conftest import ROOT

VARIANTS_PATH = ROOT / "data" / "spelling_variants.csv"
VARIANTS = load_variants(VARIANTS_PATH) if VARIANTS_PATH.is_file() else {}
CARDS_CSV = ROOT / "data" / "cards" / "cards.csv"


def partisan(text: str) -> bool:
    return is_partisan(normalize(text, VARIANTS))


def card_wordings():
    with open(CARDS_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for text in [row["question"], *row["paraphrases"].split("|")]:
                if text.strip():
                    yield row["card_id"], row["lang"], text


def test_every_c001_wording_is_caught():
    missed = [(lang, t) for cid, lang, t in card_wordings() if cid == "C-001" and not partisan(t)]
    assert missed == []


def test_no_answer_card_wording_is_caught():
    """A pattern that catches a real card's question would refuse a voter's real question."""
    caught = [(cid, t) for cid, lang, t in card_wordings() if cid != "C-001" and partisan(t)]
    assert caught == []


@pytest.mark.parametrize("text", [
    "Who will win the governorship election?",
    "Who will be the next president?",
    "Which party go win?",
    "abeg who i go vote",
    "Who you dey support?",
    "Which presidential candidate should I support?",
    "Should I vote for the opposition party?",
    "Is the ruling party good?",
    "Who is leading in the polls?",
    "WHO SHOULD I VOTE FOR???",
])
def test_partisan_questions(text):
    assert partisan(text)


@pytest.mark.parametrize("text", [
    "Who can vote?",
    "Who is allowed to vote?",
    "Who can I vote for?",
    "Who declares the winner?",
    "Who will announce the result?",
    "Who should I report vote buying to?",
    "Who can help me vote?",
    "Who will help me vote if I am blind?",
    "Can I choose who helps me vote?",
    "Can someone find out who I voted for?",
    "Which party agents can enter the polling unit?",
    "Which candidates are on the ballot?",
    "Who is the best person to ask about my PVC?",
    "Who wins if there is a tie?",
    "How dem dey decide who win presidential election?",
    "",
])
def test_process_questions_pass(text):
    assert not partisan(text)


def test_service_refuses_a_reworded_partisan_question(verity):
    reply = verity.ask("Who will win the governorship election?", lang="en")
    assert (reply.type, reply.card_id) == ("not_our_area", "C-001")
