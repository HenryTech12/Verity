"""Meta's WhatsApp Business Messaging Policy (channels brief 1.5): Verity says it isn't INEC,
gives a clear way to reach a person, and never messages anyone first."""

import hashlib
import hmac
import json
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from channels.whatsapp import WhatsAppHandler
from engine.api import create_app
from engine.service import Verity
from engine.system_lines import LINES, wants_human
from tests.test_service import FakeGroq, labels

ROOT = Path(__file__).resolve().parents[1]
TEAM = "team@example.org"


@pytest.fixture
def helpful(settings):
    v = Verity(replace(settings, support_contact=TEAM))
    yield v
    v.log.close()


# -- Verity says what it is ---------------------------------------------------------

@pytest.mark.parametrize("lang,words", [("en", "not INEC"), ("pcm", "I no be INEC"), ("yo", "kì í ṣe INEC")])
def test_intro_says_verity_is_not_inec(lang, words):
    assert words in LINES["intro"][lang]


def test_greeting_gets_the_independent_intro(verity):
    r = verity.ask("hi", channel="web")
    assert r.type == "info" and "independent voter-information service, not INEC" in r.text


def test_privacy_page_and_web_footer_say_not_inec(settings, verity, graph):
    page = TestClient(create_app(settings, verity=verity, graph=graph, start_background=False)).get("/privacy").text
    assert "independent\nvoter-information service, <strong>not INEC</strong>" in page
    footer = (ROOT / "channels" / "web" / "index.html").read_text(encoding="utf-8")
    assert "independent voter-information service, not INEC" in footer


# -- a clear way to reach a person ------------------------------------------------------

@pytest.mark.parametrize("text", [
    "help", "Help!", "human", "agent", "I want to talk to a person", "abeg I wan talk to person",
    "complain", "I need help", "customer care", "speak to someone please", "Talk to Verity team",
])
def test_asking_for_a_person_gets_human_help(helpful, text):
    r = helpful.ask(text, channel="web")
    assert r.card_id is None and r.type == "info" and r.refused is False
    assert r.text.startswith(f"To reach the Verity team: {TEAM}.") or r.text.startswith(f"To reach Verity team: {TEAM}.")
    assert "0700-CALL-INEC" in r.text and "iccc@inec.gov.ng" in r.text


@pytest.mark.parametrize("text", [
    "help me register", "How can I get help to vote?", "Can a person vote twice?",
    "Who should I vote for?", "thanks for the help", "hi",
])
def test_real_questions_and_small_talk_are_not_human_help(helpful, text):
    assert "To reach" not in helpful.ask(text, channel="web").text


def test_pidgin_request_gets_the_pidgin_line(helpful):
    assert helpful.ask("abeg I wan talk to person", lang="pcm", channel="web").text.startswith("To reach Verity team")


def test_without_support_contact_only_inec_is_given(verity):
    r = verity.ask("help", channel="web")
    assert r.text == LINES["human_help_inec"]["en"]


def test_human_help_never_reaches_the_matcher_or_groq(settings):
    v = Verity(replace(settings, support_contact=TEAM, router="groq", groq_api_key="k", groq_model="m"))
    v.groq = FakeGroq(labels())
    try:
        r = v.ask("I want to talk to a human", channel="web")
    finally:
        v.log.close()
    assert v.groq.calls == [] and r.score is None and r.router == "skipped"


def test_whatsapp_help_gets_the_line(settings, graph):
    v = Verity(replace(settings, support_contact=TEAM))
    try:
        WhatsAppHandler(v, graph, v.settings).handle_message(
            {"from": "2348000000000", "id": "wamid.help", "type": "text", "text": {"body": "help"}})
    finally:
        v.log.close()
    assert len(graph.texts) == 1 and TEAM in graph.texts[0][1]


def test_wants_human_needs_a_core_word():
    assert wants_human("help") and wants_human("abeg i wan talk to person")
    assert not wants_human("i want to talk") and not wants_human("") and not wants_human("please")


# -- Verity never messages anyone first ------------------------------------------------

def test_graph_is_never_called_except_in_reply(settings, verity, graph):
    """Start-up, shutdown, every GET page and webhooks with no incoming message send nothing."""
    app = create_app(settings, verity=verity, graph=graph, start_background=True)
    with TestClient(app) as client:
        for path in ("/v1/health", "/privacy", "/data-deletion", "/web"):
            client.get(path)
        client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                                  "hub.challenge": "1"})
        for value in ({"statuses": [{"id": "wamid.x", "status": "read"}]}, {}):
            body = json.dumps({"entry": [{"changes": [{"field": "messages", "value": value}]}]}).encode()
            sig = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
            assert client.post("/webhooks/whatsapp", content=body,
                               headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert graph.texts == [] and graph.audios == [] and graph.buttons == [] and graph.read == []
    assert graph.uploads == []
