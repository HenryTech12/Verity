"""Greetings, thanks and "ok" get fixed lines, never a card or "can't confirm"."""

import pytest

from engine.normalize import normalize
from engine.system_lines import line, small_talk
from tests.conftest import make_audio, needs_ffmpeg


@pytest.mark.parametrize(
    "text,expected",
    [
        ("hello hi", ("intro", None)),
        ("Hello, hi!", ("intro", None)),
        ("hi Verity, how are you?", ("intro", None)),
        ("Good morning o", ("intro", None)),
        ("how are you doing", ("intro", None)),
        ("How far", ("intro", "pcm")),
        ("how you dey", ("intro", "pcm")),
        ("Bawo ni", ("intro", "yo")),
        ("Ẹ kú àárọ̀", ("intro", "yo")),
        ("ok thanks", ("thanks", None)),
        ("Thank you so much", ("thanks", None)),
        ("thanks for the info", ("thanks", None)),
        ("tanks", ("thanks", "pcm")),
        ("Ẹ ṣé", ("thanks", "yo")),
        ("ok", ("ok", None)),
        ("okay noted", ("ok", None)),
    ],
)
def test_small_talk(text, expected):
    assert small_talk(normalize(text)) == expected


@pytest.mark.parametrize(
    "text",
    ["how do I vote", "hi how do I collect my PVC", "is my vote secret", "who will win", "no", "PVC", ""],
)
def test_questions_are_not_small_talk(text):
    assert small_talk(normalize(text)) is None


def test_service_replies(verity):
    r = verity.ask("hello hi")
    assert (r.type, r.text, r.refused) == ("info", line("intro", "en"), False)
    assert verity.ask("How far, how you dey?").text == line("intro", "pcm")
    assert verity.ask("ok thanks").text == line("thanks", "en")
    assert verity.ask("tanks o").text == line("thanks", "pcm")
    assert verity.ask("okay").text == line("ok", "en")
    # Yoruba isn't live in the dev cards, so Yoruba small talk is answered in English.
    assert verity.ask("Ẹ ṣé").text == line("thanks", "en")
    # A real question with a greeting in front still goes to the cards.
    r = verity.ask("hi, can I vote without a PVC?")
    assert r.type == "answer" and r.card_id == "C-901"


@needs_ffmpeg
def test_voice_greeting(verity, fake_stt):
    fake_stt.text, fake_stt.lang, fake_stt.conf = "Hello hi.", "en", 0.95
    reply, _ = verity.ask_audio(*make_audio(3.0))
    assert reply.text == line("intro", "en")
