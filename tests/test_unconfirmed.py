"""C-002, "we can't confirm this yet" (E4): an optional, never-matched card."""

import json

import pytest

from engine.cards import CardError, CardStore, parse_cards
from engine.match import Matcher
from engine.reply import card_reply, render, spoken_text
from scripts.export_cards import build_cards, kind_for
from scripts.make_card_audio import clip_text
from tests.conftest import dev_rows

EN = ("We can't confirm this yet. Claims like this spread fast around elections, so please don't share it until "
      "INEC or a trusted news outlet confirms it. Ask INEC directly: call 0700-CALL-INEC (0700-2255-4632), "
      "email iccc@inec.gov.ng, or check @inecnigeria.")


def c002_rows(question="", paraphrases="", status="live"):
    base = {"card_id": "C-002", "faq_id": "", "topic": "system", "answer": EN, "source_title": "INEC contact page",
            "source_url": "https://inecnigeria.org/contact", "source_section": "n/a", "checked_on": "2026-12-10",
            "status": status, "reviewer": "", "audio_file": "", "question": question, "paraphrases": paraphrases}
    return [dict(base, lang="en")]


def test_kind():
    assert kind_for("C-002") == "unconfirmed_claim"


def test_export_and_load(tmp_path):
    cards, report = build_cards(dev_rows() + c002_rows())
    assert report["errors"] == []
    c002 = next(c for c in cards if c["card_id"] == "C-002")
    assert c002["kind"] == "unconfirmed_claim" and c002["source"]["url"] == "https://inecnigeria.org/contact"
    store = CardStore(parse_cards(cards))
    assert store.usable("C-002", "en")
    # never indexed: the matcher can't land on it
    assert all(m != "C-002" for idx in Matcher(store).indexes.values() for m in idx.card_ids)


def test_export_refuses_a_question():
    _, report = build_cards(dev_rows() + c002_rows(question="Is it true?"))
    assert any("C-002" in e and "never matched" in e for e in report["errors"])


def test_loader_refuses_a_question():
    cards, _ = build_cards(dev_rows() + c002_rows())
    for c in cards:
        if c["card_id"] == "C-002":
            c["langs"]["en"]["question"] = "Is it true?"
    with pytest.raises(CardError, match="unconfirmed_claim"):
        parse_cards(cards)


def test_optional_for_check_ready():
    cards, _ = build_cards(dev_rows())
    CardStore(parse_cards(cards)).check_ready()  # no C-002: fine


def test_phone_reads_the_hotline_only(tmp_path):
    cards, _ = build_cards(dev_rows() + c002_rows())
    store = CardStore(parse_cards(cards))
    card = store.card("C-002")
    reply = card_reply(card, "en", card.langs["en"], "cant_confirm", tmp_path)
    assert reply.text == EN and reply.refused and reply.source is None
    phone = render(reply, "phone")["fallback_text"]
    assert phone.endswith("Ask INEC directly: call 0700-CALL-INEC (0700-2255-4632).")
    assert "@" not in phone and "email" not in phone
    assert "phone_text" not in reply.public()
    assert render(reply, "whatsapp")["text"] == EN
    assert clip_text(card, "en", card.langs["en"]) == phone


def test_committed_c002_is_a_draft_with_the_suggested_text():
    import csv

    with open("data/cards/cards.csv", newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["card_id"] == "C-002"]
    assert {r["lang"] for r in rows} == {"en", "pcm"}
    assert all(r["status"] == "draft" for r in rows)
    en = next(r for r in rows if r["lang"] == "en")
    assert en["answer"] == EN and en["source_url"] == "https://inecnigeria.org/contact"
    assert next(r for r in rows if r["lang"] == "pcm")["answer"] == ""


def test_spoken_text_leaves_other_text_alone():
    assert spoken_text("Call 0700-CALL-INEC.") == "Call 0700-CALL-INEC."
    assert spoken_text("Ask INEC: call 0700, or email a@b.ng.") == "Ask INEC: call 0700."


def test_claim_clips_read_the_phone_line(tmp_path):
    from engine.factchecks import FactCheckStore, parse_claim_cards
    from scripts.make_card_audio import claim_jobs
    from tests.test_service import F001, S001

    cards = parse_claim_cards([S001], "statement") + parse_claim_cards([F001], "factcheck")
    jobs = {name: text for name, _, _, text in claim_jobs(FactCheckStore(cards), tmp_path)}
    assert set(jobs) == {"S-001.en.ogg", "F-001.en.ogg", "F-001.pcm.ogg"}  # S-001 has no Pidgin summary
    assert all("http" not in t for t in jobs.values())
    assert jobs["F-001.en.ogg"].startswith("Africa Check checked this claim on 12 December 2026 and rated it False.")
    assert jobs["S-001.en.ogg"].endswith("You can read it on inecnigeria.org.")
