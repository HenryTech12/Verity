import hashlib
import hmac
import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from engine.api import create_app  # noqa: E402
from tests.conftest import make_audio, needs_ffmpeg  # noqa: E402


@pytest.fixture
def client(settings, verity, graph):
    app = create_app(settings, verity=verity, graph=graph)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_health(client):
    r = client.get("/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["cards_live"] == 6 and body["languages"] == ["en", "pcm"]


def test_ask(client):
    r = client.post("/v1/ask", json={"text": "I fit vote if I no get PVC?"})
    assert r.status_code == 200
    body = r.json()
    assert (body["type"], body["card_id"], body["lang"]) == ("answer", "C-901", "pcm")
    assert body["text"].endswith("Source: TEST SOURCE (dev only).")
    assert "audio_path" not in body
    assert body["router"] == "off"
    assert client.post("/v1/ask", json={"text": "Who should I vote for?"}).json()["card_id"] == "C-001"
    assert client.post("/v1/ask", json={"text": "What is the price of rice today?"}).json()["card_id"] == "C-000"
    # no rumour sorter model in tests: a forward is treated as an event claim (C-000)
    r = client.post("/v1/ask", json={"text": "Can I vote without a PVC?", "forwarded": True})
    assert (r.json()["type"], r.json()["card_id"]) == ("cant_confirm", "C-000")


@pytest.mark.parametrize("payload", [
    {"text": ""}, {"text": "x" * 501}, {}, {"text": "hi", "lang": "fr"}, {"text": "hi", "channel": "sms"},
])
def test_invalid_input(client, payload):
    r = client.post("/v1/ask", json=payload)
    assert r.status_code == 400
    assert r.json() == {"error": {"code": "invalid_input", "message": "Please send a shorter question."}}


def test_whitespace_only_is_invalid(client):
    r = client.post("/v1/ask", json={"text": "   "})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_input"


@needs_ffmpeg
def test_ask_audio(client, fake_stt):
    audio, mime = make_audio(1.0)
    r = client.post("/v1/ask/audio", files={"file": ("q.ogg", audio, mime)}, data={"channel": "web"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["card_id"] == "C-901" and body["transcript"] == "Can I vote without a PVC?"


@needs_ffmpeg
def test_ask_audio_speech_failure(client, fake_stt):
    fake_stt.fail = True
    r = client.post("/v1/ask/audio", files={"file": ("q.ogg", make_audio(1.0)[0], "audio/ogg")})
    assert r.status_code == 502
    assert r.json()["error"] == {
        "code": "speech_failed",
        "message": "Sorry, I couldn't hear that. Please try again or type your question.",
    }


@needs_ffmpeg
def test_ask_audio_unsupported(client, fake_stt):
    r = client.post("/v1/ask/audio", files={"file": ("q.ogg", b"not audio" * 20, "audio/ogg")})
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_audio"


def test_ask_audio_too_big(client):
    r = client.post("/v1/ask/audio", files={"file": ("q.ogg", b"\0" * (5 * 1024 * 1024 + 1), "audio/ogg")})
    assert r.status_code == 413 and r.json()["error"]["code"] == "audio_too_long"


def test_reload(client, settings):
    assert client.post("/v1/reload").status_code == 401
    assert client.post("/v1/reload", headers={"X-Reload-Token": "wrong"}).status_code == 401
    r = client.post("/v1/reload", headers={"X-Reload-Token": "reload-me"})
    assert r.status_code == 200 and r.json() == {"cards_live": 6}


def test_reload_bad_cards(client, settings):
    from pathlib import Path

    Path(settings.cards_path).write_text("[]", encoding="utf-8")
    r = client.post("/v1/reload", headers={"X-Reload-Token": "reload-me"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_cards"
    assert client.post("/v1/ask", json={"text": "Can I vote without a PVC?"}).json()["card_id"] == "C-901"


def test_audio(client, audio_dir):
    r = client.get("/v1/audio/C-901/en")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert client.get("/v1/audio/..%2F..%2Fetc/en").status_code == 404
    (audio_dir / "C-901.en.ogg").write_bytes(b"OggS")
    r = client.get("/v1/audio/C-901/en")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/ogg" and r.content == b"OggS"


def test_internal_error(client, verity, monkeypatch):
    monkeypatch.setattr(verity, "ask", lambda *a, **k: 1 / 0)
    r = client.post("/v1/ask", json={"text": "hello"})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal"


def test_webhook(client, graph):
    r = client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"})
    assert r.status_code == 200 and r.text == "42"
    r = client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"})
    assert r.status_code == 403

    payload = {"entry": [{"changes": [{"field": "messages", "value": {"messages": [
        {"from": "2348000000000", "id": "wamid.api1", "type": "text", "text": {"body": "Can I vote without a PVC?"}}
    ]}}]}]}
    body = json.dumps(payload).encode()
    assert client.post("/webhooks/whatsapp", content=body).status_code == 403
    sig = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    r = client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig})
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert graph.texts and graph.texts[0][1].endswith("Source: TEST SOURCE (dev only).")

    bad = b"not json"
    sig = "sha256=" + hmac.new(b"test-secret", bad, hashlib.sha256).hexdigest()
    assert client.post("/webhooks/whatsapp", content=bad, headers={"X-Hub-Signature-256": sig}).status_code == 400


def test_no_whatsapp_router_without_config(settings, verity):
    app = create_app(settings.with_overrides(whatsapp_token=""), verity=verity)
    with TestClient(app) as c:
        assert c.get("/webhooks/whatsapp").status_code == 404


def test_web_dir_mounted(settings, verity, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<p>hi</p>", encoding="utf-8")
    app = create_app(settings.with_overrides(web_dir=str(web)), verity=verity)
    with TestClient(app) as c:
        assert c.get("/web/").text == "<p>hi</p>"


def test_privacy_page(settings, verity, graph):
    from dataclasses import replace

    s = replace(settings, stt_provider="yarngpt", voice_provider="yarngpt", privacy_contact="privacy@example.org")
    r = TestClient(create_app(s, verity=verity, graph=graph)).get("/privacy")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    page = r.text
    assert "{{" not in page
    assert "<strong>YarnGPT</strong> turns voice notes into text and reads answers aloud." in page
    assert 'href="mailto:privacy@example.org"' in page
    assert 'id="data-deletion"' in page
    for word in ("false", "fake", "lie"):
        assert f" {word} " not in page.lower()


def test_privacy_page_mentions_fact_check_links(client):
    page = client.get("/privacy").text
    assert ("Some replies link to fact-checks published by independent fact-checking organisations; opening a\n"
            "link takes you to their website.") in page


def test_privacy_page_without_speech_or_contact(settings, verity, graph):
    from dataclasses import replace

    s = replace(settings, stt_provider="", voice_provider="")
    page = TestClient(create_app(s, verity=verity, graph=graph)).get("/privacy").text
    assert "{{" not in page and "Questions about this policy" not in page
    assert "YarnGPT" not in page


def test_privacy_page_lists_groq_only_when_the_router_is_on(settings, verity, graph):
    from dataclasses import replace

    page = TestClient(create_app(settings, verity=verity, graph=graph)).get("/privacy").text
    assert "Groq" not in page and "{{" not in page
    s = replace(settings, router="groq", groq_api_key="k", groq_model="m")
    page = TestClient(create_app(s, verity=verity, graph=graph)).get("/privacy").text
    assert "<strong>Groq</strong> receives the text of your question" in page and "{{" not in page
    assert "does not keep it by default" in page and "up to 30 days" in page and "United States" in page
    assert "Zero Data Retention" not in page
    flat = " ".join(page.split())
    assert "don't allow it to use this text to train any model" in flat
    assert "Verity removes email addresses, phone numbers, other long numbers and ID codes such as your VIN" in flat
    assert "transfer of personal data out of Nigeria under the Nigeria Data Protection Act 2023" in flat
    page = TestClient(create_app(replace(s, groq_zdr=True), verity=verity, graph=graph)).get("/privacy").text
    assert "Zero Data Retention is switched on" in page and "30 days" not in page
    assert "out of Nigeria" in page  # still a transfer, even with nothing kept


def test_privacy_contact_is_escaped(settings, verity, graph):
    from dataclasses import replace

    s = replace(settings, privacy_contact="<script>x</script>")
    page = TestClient(create_app(s, verity=verity, graph=graph)).get("/privacy").text
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_data_deletion_page(client):
    r = client.get("/data-deletion", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert 'id="data-deletion"' in r.text


# --- CORS (Wahab's React web demo) ---------------------------------------

DEMO = "http://localhost:5173"


@pytest.fixture
def cors_client(settings, verity, graph):
    verity.settings = settings = settings.with_overrides(cors_origins=(DEMO,))
    app = create_app(settings, verity=verity, graph=graph)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def preflight(client, origin=DEMO, headers="Content-Type"):
    return client.options("/v1/ask", headers={
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": headers,
    })


def test_cors_preflight_from_an_allowed_origin(cors_client):
    r = preflight(cors_client)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == DEMO
    assert set(r.headers["access-control-allow-methods"].split(", ")) == {"GET", "POST", "OPTIONS"}
    # Starlette always adds the CORS-safelisted headers (Accept, Accept-Language, Content-Language).
    allowed = {h.strip().lower() for h in r.headers["access-control-allow-headers"].split(",")}
    assert "content-type" in allowed and "x-reload-token" not in allowed
    assert r.headers["access-control-max-age"] == "600"
    assert "access-control-allow-credentials" not in r.headers


def test_cors_simple_request_from_an_allowed_origin(cors_client):
    r = cors_client.post("/v1/ask", json={"text": "Can I vote without a PVC?"}, headers={"Origin": DEMO})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == DEMO


def test_cors_disallowed_origin_gets_no_allow_origin(cors_client):
    assert "access-control-allow-origin" not in preflight(cors_client, origin="https://evil.example").headers
    r = cors_client.post("/v1/ask", json={"text": "hello"}, headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_preflight_for_the_reload_token_is_refused(cors_client):
    r = cors_client.options("/v1/reload", headers={
        "Origin": DEMO,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "X-Reload-Token",
    })
    assert r.status_code == 400
    assert "x-reload-token" not in r.headers.get("access-control-allow-headers", "").lower()


def test_no_cors_headers_when_cors_origins_is_empty(client):
    assert preflight(client).headers.get("access-control-allow-origin") is None
    r = client.post("/v1/ask", json={"text": "hello"}, headers={"Origin": DEMO})
    assert r.status_code == 200 and not any(k.startswith("access-control-") for k in r.headers)


@pytest.mark.parametrize("value", ["*", "http://localhost:5173,*", "http://localhost:5173/app", "localhost:5173", "ftp://x.com"])
def test_bad_cors_origins_raise(value):
    from engine.config import ConfigError, Settings

    with pytest.raises(ConfigError):
        Settings.from_env(None, cors_origins=value)


def test_cors_origins_are_cleaned():
    from engine.config import Settings

    s = Settings.from_env(None, cors_origins=" http://localhost:5173/ , https://Demo.Example.com ,")
    assert s.cors_origins == ("http://localhost:5173", "https://demo.example.com")
    assert Settings.from_env(None, cors_origins="").cors_origins == ()


def test_cors_headers_on_errors(cors_client, verity, monkeypatch):
    r = cors_client.post("/v1/ask", json={"text": ""}, headers={"Origin": DEMO})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_input"
    assert r.headers["access-control-allow-origin"] == DEMO

    monkeypatch.setattr(verity, "ask", lambda *a, **k: 1 / 0)
    r = cors_client.post("/v1/ask", json={"text": "hello"}, headers={"Origin": DEMO})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal"
    assert r.headers["access-control-allow-origin"] == DEMO
