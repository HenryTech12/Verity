"""Yoruba support: offered only once Yoruba cards are live.

The Yoruba cards here are test-only (built in memory from the development cards);
data/cards is not changed.
"""

import json
from dataclasses import replace
from xml.etree import ElementTree as ET

import pytest

from channels.phone import PhoneHandler
from channels.whatsapp import WhatsAppHandler
from engine.service import Verity
from engine.system_lines import LINES, language_options, language_question, line, name_list
from scripts.export_cards import build_cards
from tests.conftest import dev_rows, needs_ffmpeg
from tests.test_whatsapp import SENDER, Clock, audio_msg, text_msg

TEST_ANSWER = "TEST ANSWER for development only. Not real election information."
YO_QUESTIONS = {
    "C-000": ("", ""),
    "C-001": ("Ta ni kí n dìbò fún?", "Ẹgbẹ́ wo ló dára jù?|Ta ló máa wọlé ìbò?"),
    "C-901": ("Ṣé mo lè dìbò láìní PVC?", "Ṣé mo nílò PVC kí n tó lè dìbò?|Ṣé wọ́n á jẹ́ kí n dìbò láìní káàdì ìdìbò?"),
}


def yo_rows():
    rows = dev_rows()
    extra = []
    for row in rows:
        if row["lang"] == "en" and row["card_id"] in YO_QUESTIONS:
            question, paraphrases = YO_QUESTIONS[row["card_id"]]
            extra.append({**row, "lang": "yo", "question": question, "paraphrases": paraphrases,
                          "answer": TEST_ANSWER, "audio_file": "", "reviewer": "DEV ONLY"})
    return rows + extra


@pytest.fixture
def yo_settings(settings, tmp_path):
    cards, report = build_cards(yo_rows(), include_drafts=True)
    assert not report["errors"]
    path = tmp_path / "cards_yo.json"
    path.write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")
    return replace(settings, cards_path=str(path), log_db=str(tmp_path / "log_yo.sqlite"))


@pytest.fixture
def yo_verity(yo_settings):
    v = Verity(yo_settings)
    yield v
    v.log.close()


# -- lines ------------------------------------------------------------------------


def test_language_question_lists_live_choices():
    assert language_question(["en", "pcm"]) == "English or Pidgin? Reply 1 for English, 2 for Pidgin."
    assert language_question(["en", "pcm"], buttons=True) == "English or Pidgin? Tap one."
    assert language_question(["en", "pcm", "yo"]) == (
        "English, Pidgin or Yorùbá? Reply 1 for English, 2 for Pidgin, 3 for Yorùbá."
    )
    # Hausa isn't pickable yet, so it never shows up in the choice.
    assert language_question(["en", "ha", "pcm"]) == "English or Pidgin? Reply 1 for English, 2 for Pidgin."


def test_name_lists():
    assert name_list(["en", "pcm", "yo"], "yo") == "English, Pidgin tàbí Yorùbá"
    assert language_options(["en", "pcm"]) == "English or Pidgin"
    assert line("language_not_live", "en", language="ha") == (
        "Verity is still learning Hausa. For now, please ask in English or Pidgin."
    )


def test_every_pidgin_line_has_a_yoruba_draft():
    missing = [key for key, options in LINES.items() if "pcm" in options and "yo" not in options]
    assert missing == []
    for key, options in LINES.items():
        if "yo" in options:
            assert options["yo"].strip()
            assert options["yo"].count("{") == options["en"].count("{"), key
            # Nonpartisan rumour wording: no words for "false", "fake" or "lie".
            for word in ("false", "fake", "lie", "irọ́", "èké"):
                assert word not in options["yo"].lower(), key


def test_voice_for_yoruba(settings):
    assert replace(settings, yarngpt_voice_yo="femi").voice_for("yo") == "femi"
    assert replace(settings, voice_names="yo=tayo").voice_for("yo") == "tayo"


# -- engine ------------------------------------------------------------------------


def test_without_yoruba_cards_yoruba_is_not_live(verity):
    assert verity.live_languages() == ["en", "pcm"]
    r = verity.ask("Ṣé mo lè dìbò láìní PVC?", lang="yo")
    assert r.type == "info" and r.text == "Verity is still learning Yoruba. For now, please ask in English or Pidgin."
    # A Yoruba greeting says Yoruba isn't live yet, rather than an English intro.
    for greeting in ("bawo ni", "Ẹ kú àárọ̀"):
        r = verity.ask(greeting)
        assert r.type == "info" and r.text == "Verity is still learning Yoruba. For now, please ask in English or Pidgin."
    # Once a language is chosen, or for a Yoruba thank-you, nothing changes.
    assert verity.ask("bawo ni", lang="en").text == line("intro", "en")
    assert verity.ask("Ẹ ṣé").text == line("thanks", "en")


def test_yoruba_cards_answer_in_yoruba(yo_verity):
    assert yo_verity.live_languages() == ["en", "pcm", "yo"]
    r = yo_verity.ask("Ṣe mo le dibo laini PVC", lang="yo")  # typed without tone marks
    assert (r.type, r.card_id, r.lang) == ("answer", "C-901", "yo")
    assert r.text.startswith(TEST_ANSWER) and "Orísun:" in r.text
    assert yo_verity.ask("Ta ni kí n dìbò fún?", lang="yo").card_id == "C-001"
    assert yo_verity.ask("Bawo ni").text == line("intro", "yo")
    assert yo_verity.ask("Ẹ kú àárọ̀").text == line("intro", "yo")
    assert yo_verity.ask("e kaaro").text == line("intro", "yo")  # typed without tone marks
    assert yo_verity.ask("hello").text == line("intro", "en")
    r = yo_verity.ask("Shin zan iya yin zabe?", lang="ha")
    assert r.text == "Verity is still learning Hausa. For now, please ask in English, Pidgin or Yorùbá."
    assert yo_verity.health()["languages"] == ["en", "pcm", "yo"]


# -- WhatsApp ----------------------------------------------------------------------


def test_whatsapp_choices_follow_live_languages(verity, yo_verity, graph, settings):
    handler = WhatsAppHandler(verity, graph, settings, clock=Clock())
    handler._send(SENDER, verity._language_check("en"), spoken=False)
    assert graph.buttons[-1][2] == [("lang_en", "English"), ("lang_pcm", "Pidgin")]
    # Without Yoruba cards, "3" and the Yoruba button aren't language choices.
    handler._pending[SENDER] = ("Can I vote without a PVC?", False, 10**9, False)
    handler.handle_message(text_msg("3"))
    assert SENDER in handler._pending
    handler.handle_message({"from": SENDER, "id": "wamid.yo-btn", "type": "interactive",
                            "interactive": {"type": "button_reply", "button_reply": {"id": "lang_yo", "title": "Yorùbá"}}})
    assert SENDER in handler._pending

    yo_handler = WhatsAppHandler(yo_verity, graph, settings, clock=Clock())
    yo_handler._send(SENDER, yo_verity._language_check("en"), spoken=False)
    assert graph.buttons[-1][1] == "English, Pidgin or Yorùbá? Tap one."
    assert graph.buttons[-1][2] == [("lang_en", "English"), ("lang_pcm", "Pidgin"), ("lang_yo", "Yorùbá")]
    yo_handler._pending[SENDER] = ("Ṣé mo lè dìbò láìní PVC?", False, 10**9, False)
    yo_handler.handle_message(text_msg("3"))
    assert SENDER not in yo_handler._pending
    assert graph.texts[-1][1].startswith(TEST_ANSWER) and "Orísun:" in graph.texts[-1][1]
    assert yo_handler._remembered_lang(SENDER) == "yo"


@needs_ffmpeg
def test_whatsapp_voice_note_yoruba_button(yo_verity, graph, settings, fake_stt):
    handler = WhatsAppHandler(yo_verity, graph, settings, clock=Clock())
    fake_stt.text, fake_stt.lang, fake_stt.conf = "Ṣé mo lè dìbò láìní PVC?", "yo", 0.2
    handler.handle_message(audio_msg(graph))
    assert [b[0] for b in graph.buttons[-1][2]] == ["lang_en", "lang_pcm", "lang_yo"]
    handler.handle_message({"from": SENDER, "id": "wamid.yo-btn2", "type": "interactive",
                            "interactive": {"type": "button_reply", "button_reply": {"id": "lang_yo", "title": "Yorùbá"}}})
    assert graph.texts[-1][1].startswith(TEST_ANSWER)


# -- phone -------------------------------------------------------------------------


class FakeTTS:
    def speak(self, text, voice=None, output_format="mp3"):
        return b"ID3" + text.encode()


def parse(xml):
    return ET.fromstring(xml)


def test_phone_offers_yoruba_only_when_ready(yo_verity, yo_settings, verity, settings):
    # Yoruba cards live, but no Twilio Yoruba speech language or Yoruba voice: not offered.
    phone = PhoneHandler(yo_verity, yo_settings)
    assert phone.phone_langs() == ("en", "pcm")
    assert "press 3" not in parse(phone.voice()).find("Gather/Say").text.lower()
    assert parse(phone.language("3", retry=False)).find("Gather").get("input") == "dtmf"  # asked again

    ready = replace(yo_settings, twilio_speech_language_yo="yo-NG", yarngpt_voice_yo="femi")
    assert PhoneHandler(verity, replace(settings, twilio_speech_language_yo="yo-NG", yarngpt_voice_yo="femi"),
                        tts=FakeTTS()).phone_langs() == ("en", "pcm")  # no Yoruba cards
    phone = PhoneHandler(yo_verity, ready, tts=FakeTTS())
    assert phone.phone_langs() == ("en", "pcm", "yo")
    greeting = parse(phone.voice(base_url="https://v.example")).find("Gather/Play")
    assert greeting is not None  # spoken by YarnGPT
    root = parse(phone.language("3", retry=False, base_url="https://v.example"))
    gather = root.find("Gather")
    assert gather.get("input") == "speech" and gather.get("language") == "yo-NG"
    assert gather.get("action") == "/webhooks/phone/answer?lang=yo&n=0&miss=0"
    root = parse(phone.answer("Ṣé mo lè dìbò láìní PVC?", 0, "https://v.example", lang="yo"))
    assert root.find("Play") is not None
    # English callers keep the English speech language.
    assert parse(phone.language("1", retry=False)).find("Gather").get("language") == "en-NG"


# -- the Yoruba practice file served on Render (data/cards/dev_cards_yo.*) ----------


def test_yoruba_practice_file_matches_the_development_cards():
    import csv as _csv
    from tests.conftest import DEV_CSV

    yo_csv = DEV_CSV.with_name("dev_cards_yo.csv")
    with open(yo_csv, newline="", encoding="utf-8") as fh:
        rows = list(_csv.DictReader(fh))
    # English and Pidgin rows are exactly the development cards'; only Yoruba rows are added.
    assert [r for r in rows if r["lang"] != "yo"] == dev_rows()
    yo = [r for r in rows if r["lang"] == "yo"]
    assert {r["card_id"] for r in yo} == {r["card_id"] for r in dev_rows()}
    for r in yo:
        if r["card_id"].startswith("C-9"):
            assert r["answer"] == TEST_ANSWER
    # The committed JSON is a fresh export of the CSV (Render serves it as it is).
    cards, report = build_cards(rows, include_drafts=True)
    assert not report["errors"]
    assert json.loads(yo_csv.with_suffix(".json").read_text(encoding="utf-8")) == json.loads(json.dumps(cards))
