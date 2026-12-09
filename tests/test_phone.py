import base64
import hashlib
import hmac
import sqlite3
from xml.etree import ElementTree as ET

import pytest

from channels.phone import MAX_QUESTIONS, PhoneHandler, twilio_signature, verify_twilio_signature
from tests.conftest import make_audio, needs_ffmpeg

BASE = "https://verity.example"


@pytest.fixture
def phone(verity, settings):
    return PhoneHandler(verity, settings)


def parse(xml):
    root = ET.fromstring(xml)
    assert root.tag == "Response"
    return root


def verbs(xml):
    return [el.tag for el in parse(xml)]


# -- signatures ------------------------------------------------------------------


def test_signature_algorithm():
    url = "https://verity.example/webhooks/phone/answer?n=1"
    params = [("SpeechResult", "Can I vote?"), ("CallSid", "CA123"), ("AccountSid", "AC1")]
    data = url + "AccountSidAC1" + "CallSidCA123" + "SpeechResultCan I vote?"
    expected = base64.b64encode(hmac.new(b"tok", data.encode(), hashlib.sha1).digest()).decode()
    assert twilio_signature("tok", url, params) == expected
    assert verify_twilio_signature("tok", url, params, expected)
    assert not verify_twilio_signature("tok", url + "0", params, expected)
    assert not verify_twilio_signature("other", url, params, expected)
    assert not verify_twilio_signature("tok", url, params, None)
    assert not verify_twilio_signature("", url, params, expected)


# -- call flow -------------------------------------------------------------------


def test_greeting_asks_for_language_key(phone):
    root = parse(phone.voice())
    gather = root.find("Gather")
    assert gather.get("input") == "dtmf" and gather.get("numDigits") == "1" and gather.get("timeout") == "8"
    assert gather.get("action") == "/webhooks/phone/language?retry=0"
    assert gather.find("Say").text == "Welcome to Verity. For English, press 1. For Pidgin, press 2."
    assert root.find("Redirect").text == "/webhooks/phone/voice?retry=1"
    # No key the second time: carry on in English.
    root = parse(phone.voice(retry=True))
    assert root.find("Gather").get("action") == "/webhooks/phone/language?retry=1"
    assert root.find("Redirect").text == "/webhooks/phone/ask?lang=en&n=0&miss=0"


def test_language_keys(phone):
    def ask_action(xml):
        gather = parse(xml).find("Gather")
        assert gather.get("input") == "speech" and gather.get("language") == "en-NG"
        return gather.get("action"), gather.find("Say").text

    assert ask_action(phone.language("1", False)) == ("/webhooks/phone/answer?lang=en&n=0&miss=0", "Please ask your question now.")
    assert ask_action(phone.language("2", False)) == ("/webhooks/phone/answer?lang=pcm&n=0&miss=0", "Abeg ask your question now.")
    # A wrong key repeats the greeting once, then English.
    assert parse(phone.language("9", False)).find("Gather").get("input") == "dtmf"
    assert ask_action(phone.language("9", True))[0] == "/webhooks/phone/answer?lang=en&n=0&miss=0"
    assert ask_action(phone.language(None, True))[0].startswith("/webhooks/phone/answer?lang=en")


def test_ask_redirects_to_answer_when_silent(phone):
    root = parse(phone.ask("pcm", 2, 0))
    assert root.find("Redirect").text == "/webhooks/phone/answer?lang=pcm&n=2&miss=0"
    assert parse(phone.ask("xx", 0, 0)).find("Gather").get("action").startswith("/webhooks/phone/answer?lang=en")


def test_answer_says_card_text_then_menu(phone):
    root = parse(phone.answer("Can I vote without a PVC?", 0, BASE, lang="en"))
    first = root[0]
    assert first.tag == "Say"
    assert first.text.startswith("TEST ANSWER") and first.text.endswith("Source: TEST SOURCE (dev only).")
    gather = root.find("Gather")
    assert gather.get("input") == "dtmf"
    assert gather.get("action") == "/webhooks/phone/menu?lang=en&n=1&ref=C-901.en"
    assert gather.find("Say").text == "Press 1 to hear it again, 2 to ask another question, or hang up."
    assert [el.tag for el in root][-2:] == ["Say", "Hangup"]  # no key: goodbye
    assert root[-2].text == "Thank you for calling Verity."


def test_pidgin_caller_gets_pidgin_card_and_prompts(phone):
    root = parse(phone.answer("I fit vote if I no get PVC", 0, BASE, lang="pcm"))
    assert "lang=pcm" in root.find("Gather").get("action")
    assert root.find("Gather").find("Say").text.startswith("Press 1 make you hear am again")


def test_answer_plays_clip_when_it_exists(phone, audio_dir):
    (audio_dir / "C-901.en.ogg").write_bytes(b"OggS")
    root = parse(phone.answer("Can I vote without a PVC?", 0, BASE))
    assert root[0].tag == "Play"
    assert root[0].text == f"{BASE}/webhooks/phone/audio/C-901/en.mp3"


def test_refusals(phone):
    assert parse(phone.answer("Who should I vote for?", 0, BASE))[0].text.startswith("Verity only explains")
    assert parse(phone.answer("What is the price of rice today?", 0, BASE))[0].text.startswith("We can't confirm")


def test_nothing_heard_asks_once_then_goodbye(phone, verity):
    root = parse(phone.answer("", 0, BASE, lang="en", miss=0))
    assert root[0].text == "Sorry, I didn't hear a question."
    assert root.find("Gather").get("action") == "/webhooks/phone/answer?lang=en&n=0&miss=1"
    assert root.find("Redirect").text == "/webhooks/phone/answer?lang=en&n=0&miss=1"
    assert verity.log.rows(1)[0]["error"] == "speech_failed"
    assert verbs(phone.answer("  ", 0, BASE, lang="en", miss=1)) == ["Say", "Say", "Hangup"]


def test_menu_replay(phone):
    root = parse(phone.menu("1", "en", 1, "C-901.en", BASE))
    assert root[0].text.startswith("TEST ANSWER") and root[0].text.endswith("Source: TEST SOURCE (dev only).")
    assert root.find("Gather").get("action") == "/webhooks/phone/menu?lang=en&n=1&ref=C-901.en"
    refusal = parse(phone.menu("1", "en", 1, "C-001.en", BASE))[0].text
    assert refusal.startswith("Verity only explains") and "Source:" not in refusal


def test_menu_replay_without_card_asks_again(phone):
    for ref in ("", "C-999.en", "C-901.xx", "../x"):
        assert parse(phone.menu("1", "en", 1, ref, BASE)).find("Gather").get("input") == "speech"


def test_menu_ask_another(phone):
    root = parse(phone.menu("2", "pcm", 1, "C-901.pcm", BASE))
    assert root.find("Gather").get("action") == "/webhooks/phone/answer?lang=pcm&n=1&miss=0"


def test_menu_other_key_repeats(phone):
    root = parse(phone.menu("7", "en", 1, "C-901.en", BASE))
    assert root.find("Gather").get("action") == "/webhooks/phone/menu?lang=en&n=1&ref=C-901.en"


def test_question_limit(phone):
    root = parse(phone.answer("Can I vote without a PVC?", MAX_QUESTIONS - 1, BASE))
    assert root.find("Gather").find("Say").text == "Press 1 to hear it again, or hang up."
    assert verbs(phone.menu("2", "en", MAX_QUESTIONS, "C-901.en", BASE)) == ["Say", "Hangup"]
    # Replay still works on the last answer.
    assert parse(phone.menu("1", "en", MAX_QUESTIONS, "C-901.en", BASE))[0].text.startswith("TEST ANSWER")


def test_errors_still_return_twiml(phone, verity, monkeypatch, capsys):
    monkeypatch.setattr(verity, "ask", lambda *a, **k: 1 / 0)
    assert verbs(phone.answer("hello", 0, BASE)) == ["Say", "Hangup"]
    assert "ZeroDivisionError" in capsys.readouterr().err


def test_xml_is_escaped(phone, verity, monkeypatch):
    from engine.reply import Reply

    monkeypatch.setattr(verity, "ask", lambda *a, **k: Reply("answer", "C-901", "en", "A < B & C"))
    root = parse(phone.answer("x", 0, BASE))
    assert root[0].text == "A < B & C"


def test_caller_number_never_logged(phone, verity, settings):
    phone.answer("Can I vote without a PVC? I am +2348031234567", 0, BASE)
    dump = "\n".join(sqlite3.connect(settings.log_db).iterdump())
    assert "2348031234567" not in dump and "PVC" not in dump


def test_recorded_prompt_played_when_present(phone, audio_dir):
    prompts = audio_dir / "prompts"
    prompts.mkdir()
    (prompts / "phone_ask.pcm.ogg").write_bytes(b"OggS")
    root = parse(phone.ask("pcm", 0, 0, BASE))
    assert root.find("Gather").find("Play").text == f"{BASE}/webhooks/phone/prompt/phone_ask/pcm.mp3"
    assert parse(phone.ask("en", 0, 0, BASE)).find("Gather").find("Say") is not None
    assert phone.prompt_mp3("not_a_prompt", "en") is None
    assert phone.prompt_mp3("phone_ask", "../x") is None


@needs_ffmpeg
def test_audio_mp3(phone, audio_dir):
    assert phone.audio_mp3("C-901", "en") is None
    ogg, _ = make_audio(1.0, "ogg")
    (audio_dir / "C-901.en.ogg").write_bytes(ogg)
    mp3 = phone.audio_mp3("C-901", "en")
    assert mp3 and (mp3[:3] == b"ID3" or mp3[0] == 0xFF)
    assert phone.audio_mp3("C-901", "en") is mp3  # cached
    assert phone.audio_mp3("../C-901", "en") is None


# -- HTTP routes -------------------------------------------------------------------

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from engine.api import create_app  # noqa: E402


@pytest.fixture
def client(settings, verity, graph):
    with TestClient(create_app(settings, verity=verity, graph=graph), raise_server_exceptions=False) as c:
        yield c


def post_signed(client, path, data, token="twilio-token"):
    url = "http://testserver" + path
    sig = twilio_signature(token, url, data.items())
    return client.post(path, data=data, headers={"X-Twilio-Signature": sig})


def test_routes_check_signature(client):
    data = {"CallSid": "CA1", "From": "+2348000000000"}
    assert client.post("/webhooks/phone/voice", data=data).status_code == 403
    assert post_signed(client, "/webhooks/phone/voice", data, token="wrong").status_code == 403
    r = post_signed(client, "/webhooks/phone/voice", data)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert parse(r.text).find("Gather") is not None


def test_answer_route(client):
    r = post_signed(client, "/webhooks/phone/answer?lang=en&n=0&miss=0", {"CallSid": "CA1", "SpeechResult": "Can I vote without a PVC?", "Confidence": "0.9"})
    assert r.status_code == 200
    assert "Source: TEST SOURCE (dev only)." in parse(r.text)[0].text


def test_language_ask_and_menu_routes(client):
    r = post_signed(client, "/webhooks/phone/language?retry=0", {"CallSid": "CA1", "Digits": "2"})
    assert parse(r.text).find("Gather").get("action") == "/webhooks/phone/answer?lang=pcm&n=0&miss=0"
    r = post_signed(client, "/webhooks/phone/ask?lang=en&n=1&miss=0", {"CallSid": "CA1"})
    assert parse(r.text).find("Gather").get("input") == "speech"
    r = post_signed(client, "/webhooks/phone/menu?lang=en&n=1&ref=C-901.en", {"CallSid": "CA1", "Digits": "1"})
    assert parse(r.text)[0].text.startswith("TEST ANSWER")
    assert client.post("/webhooks/phone/menu?lang=en&n=1&ref=C-901.en", data={"Digits": "1"}).status_code == 403
    assert client.get("/webhooks/phone/prompt/phone_ask/en.mp3").status_code == 404


def test_public_base_url_used_for_signature(settings, verity):
    s = settings.with_overrides(public_base_url="https://abc.trycloudflare.com")
    with TestClient(create_app(s, verity=verity)) as c:
        data = {"CallSid": "CA1"}
        sig = twilio_signature("twilio-token", "https://abc.trycloudflare.com/webhooks/phone/voice", data.items())
        assert c.post("/webhooks/phone/voice", data=data, headers={"X-Twilio-Signature": sig}).status_code == 200


@needs_ffmpeg
def test_audio_route(client, audio_dir):
    assert client.get("/webhooks/phone/audio/C-901/en.mp3").status_code == 404
    (audio_dir / "C-901.en.ogg").write_bytes(make_audio(1.0, "ogg")[0])
    r = client.get("/webhooks/phone/audio/C-901/en.mp3")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"


def test_no_phone_routes_without_token(settings, verity):
    with TestClient(create_app(settings.with_overrides(twilio_auth_token=""), verity=verity)) as c:
        assert c.post("/webhooks/phone/voice").status_code == 404
