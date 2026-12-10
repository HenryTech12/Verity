"""engine/redact.py, and that the Groq router never sends personal details."""

import json

import pytest

from engine.redact import redact
from engine.service import Verity
from tests.test_service import FakeGroq, labels


@pytest.mark.parametrize("text,expected", [
    ("my email is ada.obi+vote@example.com.ng, help", "my email is [EMAIL], help"),
    ("call me on 08031234567", "call me on [NUMBER]"),
    ("call me on +234 803 123 4567 abeg", "call me on [NUMBER] abeg"),
    ("my number na 0803-123-4567", "my number na [NUMBER]"),
    ("(0803) 123 4567 is mine", "[NUMBER] is mine"),
    ("ref 1234567", "ref [NUMBER]"),
    ("my VIN is 90F5B0A3C9295412345, is it valid?", "my VIN is [ID], is it valid?"),
    ("vin 90f5b0a3c9295412345", "vin [ID]"),
    ("reg code AB12CD34", "reg code [ID]"),
])
def test_personal_details_are_replaced(text, expected):
    assert redact(text) == expected


@pytest.mark.parametrize("text", [
    "Can I vote at 17 or must I be 18?",
    "Is the election on 18/02/2027?",
    "When is the 2027 election?",
    "Call 0700-CALL-INEC for help",
    "Where is polling unit 012?",
    "abeg where I go collect my PVC wey dem don print",
    "Is it true the election has been moved?",
    "How many people can vote in Lagos 2027",
])
def test_ordinary_questions_are_unchanged(text):
    assert redact(text) == text


def test_router_never_sends_an_unredacted_number_or_email(settings):
    v = Verity(settings.with_overrides(router="groq", groq_api_key="k", groq_model="m"))
    v.groq = FakeGroq(labels())
    try:
        v.ask("How do I register? My number is 0803 123 4567 and email ada@example.com, VIN 90F5B0A3C9295412345",
              channel="web")
    finally:
        v.log.close()
    assert v.groq.calls, "the router was not called"
    sent = json.dumps(v.groq.calls)
    for secret in ("0803", "4567", "ada@example.com", "example.com", "90F5B0A3C9295412345"):
        assert secret not in sent
    user = json.loads(v.groq.calls[0][-1]["content"])["message"]
    assert user == "How do I register? My number is [NUMBER] and email [EMAIL], VIN [ID]"
