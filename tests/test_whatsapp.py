import hashlib
import hmac

import httpx
import pytest

from channels.meta import GraphClient, GraphError, verify_signature
from channels.whatsapp import WhatsAppHandler
from engine.config import Settings
from tests.conftest import make_audio, needs_ffmpeg

SENDER = "2348000000000"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def handler(verity, graph, settings, clock):
    return WhatsAppHandler(verity, graph, settings, clock=clock)


_n = 0


def text_msg(body, sender=SENDER, msg_id=None, **context):
    global _n
    _n += 1
    msg = {"from": sender, "id": msg_id or f"wamid.{_n}", "type": "text", "text": {"body": body}}
    if context:
        msg["context"] = context
    return msg


def audio_msg(graph, sender=SENDER, **context):
    global _n
    _n += 1
    media_id = f"media-in-{_n}"
    graph.media[media_id] = make_audio(1.0)
    msg = {"from": sender, "id": f"wamid.{_n}", "type": "audio", "audio": {"id": media_id, "mime_type": "audio/ogg; codecs=opus"}}
    if context:
        msg["context"] = context
    return msg


def sign(body: bytes, secret="test-secret"):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def button_msg(button_id, sender=SENDER):
    global _n
    _n += 1
    return {
        "from": sender, "id": f"wamid.{_n}", "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": button_id, "title": "x"}},
    }


# -- signature and handshake -------------------------------------------------


def test_signature():
    body = b'{"a":1}'
    assert verify_signature("test-secret", body, sign(body))
    assert not verify_signature("test-secret", body, sign(body, "other"))
    assert not verify_signature("test-secret", body + b" ", sign(body))
    assert not verify_signature("test-secret", body, None)
    assert not verify_signature("test-secret", body, "md5=abc")
    assert not verify_signature("", body, sign(body, ""))


def test_handler_signature(handler):
    body = b"{}"
    assert handler.check_signature(body, sign(body))
    assert not handler.check_signature(body, None)


def test_handshake(handler):
    assert handler.verify_subscription("subscribe", "verify-me", "12345") == "12345"
    assert handler.verify_subscription("subscribe", "wrong", "12345") is None
    assert handler.verify_subscription("unsubscribe", "verify-me", "12345") is None


def test_status_only_payload_ignored(handler):
    payload = {"entry": [{"changes": [{"field": "messages", "value": {"statuses": [{"id": "x", "status": "read"}]}}]}]}
    assert handler.extract_messages(payload) == []
    other = {"entry": [{"changes": [{"field": "account_update", "value": {"messages": [{"id": "x"}]}}]}]}
    assert handler.extract_messages(other) == []
    msg = text_msg("hi")
    real = {"entry": [{"changes": [{"field": "messages", "value": {"messages": [msg]}}]}]}
    assert handler.extract_messages(real) == [msg]


# -- text ----------------------------------------------------------------------


def test_typed_question(handler, graph, audio_dir):
    (audio_dir / "C-901.en.ogg").write_bytes(b"OggS")
    handler.handle_message(text_msg("Can I vote without a PVC?"))
    assert len(graph.texts) == 1
    to, body = graph.texts[0]
    assert to == SENDER and body.endswith("Source: TEST SOURCE (dev only).")
    assert graph.audios == [] and graph.uploads == []


def test_repeated_ids_ignored(handler, graph):
    msg = text_msg("Can I vote without a PVC?", msg_id="wamid.same")
    handler.handle_message(msg)
    handler.handle_message(dict(msg))
    assert len(graph.texts) == 1


def test_forwarded_gets_rumour_prefix(handler, graph):
    from tests.test_triage import FixedSorter

    handler.verity.sorter = FixedSorter("process_question", 0.9)  # a sorter that lets questions through
    handler.handle_message(text_msg("Can I vote without a PVC?", forwarded=True))
    handler.handle_message(text_msg("I fit vote if I no get PVC?", frequently_forwarded=True))
    assert graph.texts[0][1].startswith("Here is what INEC's official guidance says:")
    assert graph.texts[1][1].startswith("See wetin INEC official guide talk:")


def test_forwarded_without_sorter_cant_confirm(handler, graph):
    handler.handle_message(text_msg("Can I vote without a PVC?", forwarded=True))
    assert graph.texts[0][1].startswith("We can't confirm that.")


def test_invalid_input_line(handler, graph):
    handler.handle_message(text_msg("x" * 600))
    assert graph.texts[-1][1] == "Please send a shorter question."


def test_unsupported_media(handler, graph):
    for t in ("image", "sticker", "video", "document", "location", "contacts"):
        handler.handle_message({"from": SENDER, "id": f"wamid.{t}", "type": t})
    assert len(graph.texts) == 6
    assert all(b.startswith("I can read text and listen to voice notes.") for _, b in graph.texts)
    handler.handle_message({"from": SENDER, "id": "wamid.reaction", "type": "reaction"})
    assert len(graph.texts) == 6


def test_rate_limit_and_reset(handler, graph, clock):
    for _ in range(12):
        handler.handle_message(text_msg("Can I vote without a PVC?"))
    assert len(graph.texts) == 10
    handler.handle_message(text_msg("hi", sender="2348111111111"))
    assert len(graph.texts) == 11
    clock.t += 61
    handler.handle_message(text_msg("Can I vote without a PVC?"))
    assert len(graph.texts) == 12


def test_errors_never_escape(handler, graph, verity, monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(verity, "ask", boom)
    handler.handle_message(text_msg("Can I vote without a PVC?"))
    handler.handle_message({"no": "sender"})
    handler.handle_message(None)
    assert "kaboom" in capsys.readouterr().err
    graph.fail_send = True
    monkeypatch.undo()
    handler.handle_message(text_msg("Can I vote without a PVC?"))
    assert "send failed" in capsys.readouterr().err


# -- voice -----------------------------------------------------------------------


@needs_ffmpeg
def test_voice_note_gets_text_and_audio_uploaded_once(handler, graph, fake_stt, audio_dir):
    (audio_dir / "C-901.en.ogg").write_bytes(b"OggS")
    handler.handle_message(audio_msg(graph))
    handler.handle_message(audio_msg(graph))
    assert len(graph.texts) == 2 and graph.texts[0][1].endswith("Source: TEST SOURCE (dev only).")
    assert len(graph.audios) == 2
    assert graph.uploads == [str(audio_dir / "C-901.en.ogg")]
    assert graph.audios[0] == (SENDER, "media-1") == graph.audios[1]


@needs_ffmpeg
def test_language_check_flow(handler, graph, fake_stt, audio_dir, clock):
    (audio_dir / "C-901.pcm.ogg").write_bytes(b"OggS")
    fake_stt.text, fake_stt.conf = "I fit vote if I no get PVC", 0.2
    handler.handle_message(audio_msg(graph))
    assert not graph.texts
    assert graph.buttons[-1] == (SENDER, "English or Pidgin? Tap one.", [("lang_en", "English"), ("lang_pcm", "Pidgin")])
    handler.handle_message(text_msg("2"))  # typing 2 still works
    assert graph.texts[-1][1].endswith("Source: TEST SOURCE (dev only).")
    assert len(graph.audios) == 1  # it was a voice question, so the clip is sent too
    # the choice is remembered for the next voice note: no second language check
    clock.t += 60
    fake_stt.text = "Where I go vote?"
    handler.handle_message(audio_msg(graph))
    assert fake_stt.calls[-1]["lang_hint"] == "pcm"
    assert "English or Pidgin" not in graph.texts[-1][1]
    # "2" without a pending question is just text
    handler.handle_message(text_msg("2"))
    assert graph.texts[-1][1].startswith("We can't confirm") or graph.texts[-1][1].startswith("We no fit confirm")


@needs_ffmpeg
def test_language_check_expires(handler, graph, fake_stt, clock):
    fake_stt.conf = 0.2
    handler.handle_message(audio_msg(graph))
    clock.t += 601
    handler.handle_message(text_msg("1"))
    assert graph.texts[-1][1].startswith("We")  # treated as typed text, refused


@needs_ffmpeg
def test_typed_text_not_locked_to_remembered_language(handler, graph, fake_stt, verity, monkeypatch):
    calls = []
    real_ask = verity.ask

    def spy(text, lang=None, channel="web", forwarded=False, lang_hint=None):
        reply = real_ask(text, lang=lang, channel=channel, forwarded=forwarded, lang_hint=lang_hint)
        calls.append((lang, reply.lang))
        return reply

    monkeypatch.setattr(verity, "ask", spy)
    fake_stt.conf = 0.2
    handler.handle_message(audio_msg(graph))
    handler.handle_message(text_msg("2"))
    assert calls[-1] == ("pcm", "pcm")  # the pending voice question, answered in Pidgin
    assert handler._remembered_lang(SENDER) == "pcm"
    handler.handle_message(text_msg("Can I vote without a PVC?"))
    assert calls[-1] == (None, "en")  # typed text: no language lock
    assert graph.texts[-1][1].endswith("Source: TEST SOURCE (dev only).")


@needs_ffmpeg
def test_speech_failure_line(handler, graph, fake_stt):
    fake_stt.fail = True
    handler.handle_message(audio_msg(graph))
    assert graph.texts[-1][1] == "Sorry, I couldn't hear that. Please try again or type your question."
    graph.fail_download = True
    handler.handle_message(audio_msg(graph))
    assert graph.texts[-1][1] == "Sorry, I couldn't hear that. Please try again or type your question."


@needs_ffmpeg
def test_unexpected_voice_error_sends_internal(handler, graph, verity, monkeypatch):
    monkeypatch.setattr(verity, "ask_audio", lambda *a, **k: 1 / 0)
    handler.handle_message(audio_msg(graph))
    assert graph.texts[-1][1] == "Sorry, something went wrong. Please try again later."


# -- GraphClient -------------------------------------------------------------------


class FakeHttp:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers=None, **kwargs):
        self.calls.append({"method": method, "url": url, "headers": headers, **kwargs})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def resp(status=200, json=None, content=None, method="GET", url="https://x"):
    return httpx.Response(status, json=json, content=content, request=httpx.Request(method, url))


@pytest.fixture
def gsettings():
    return Settings(whatsapp_token="tok", whatsapp_phone_number_id="123", graph_api_version="v23.0")


def test_graph_retries_once_then_raises(gsettings):
    sleeps = []
    http = FakeHttp([resp(500), resp(200, json={"messages": [{"id": "m"}]})])
    g = GraphClient(gsettings, sleep=sleeps.append, http=http)
    assert g.send_text("234", "hello") == {"messages": [{"id": "m"}]}
    assert sleeps == [2]
    call = http.calls[0]
    assert call["url"] == "https://graph.facebook.com/v23.0/123/messages"
    assert call["headers"]["Authorization"] == "Bearer tok"
    assert call["json"] == {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": "234",
        "type": "text", "text": {"preview_url": False, "body": "hello"},
    }

    http = FakeHttp([httpx.ConnectError("down"), resp(503)])
    g = GraphClient(gsettings, sleep=sleeps.append, http=http)
    with pytest.raises(GraphError):
        g.send_audio("234", "mid")
    assert len(http.calls) == 2
    assert http.calls[0]["json"]["audio"] == {"id": "mid"}


def test_download_media_two_calls(gsettings):
    http = FakeHttp([
        resp(200, json={"url": "https://lookaside.example/media/1", "mime_type": "audio/ogg"}),
        resp(200, content=b"OggS-bytes"),
    ])
    g = GraphClient(gsettings, sleep=lambda s: None, http=http)
    assert g.download_media("777") == (b"OggS-bytes", "audio/ogg")
    assert [c["url"] for c in http.calls] == ["https://graph.facebook.com/v23.0/777", "https://lookaside.example/media/1"]
    assert all(c["headers"]["Authorization"] == "Bearer tok" for c in http.calls)


def test_upload_media(gsettings, tmp_path):
    clip = tmp_path / "C-901.en.ogg"
    clip.write_bytes(b"OggS")
    http = FakeHttp([resp(200, json={"id": "media-9"})])
    g = GraphClient(gsettings, sleep=lambda s: None, http=http)
    assert g.upload_media(clip) == "media-9"
    call = http.calls[0]
    assert call["url"].endswith("/123/media")
    assert call["data"] == {"messaging_product": "whatsapp", "type": "audio/ogg"}
    assert call["files"]["file"][2] == "audio/ogg"


# -- read receipt, buttons, stale messages -------------------------------------------


def test_typing_indicator_sent(handler, graph):
    handler.handle_message(text_msg("Can I vote without a PVC?", msg_id="wamid.read-me"))
    assert graph.read == ["wamid.read-me"]
    assert graph.texts[-1][1].endswith("Source: TEST SOURCE (dev only).")


def test_typing_failure_does_not_stop_reply(handler, graph, capsys):
    graph.fail_typing = True
    handler.handle_message(text_msg("Can I vote without a PVC?"))
    assert graph.texts[-1][1].endswith("Source: TEST SOURCE (dev only).")
    assert "read receipt failed" in capsys.readouterr().err


def test_no_typing_for_unsupported_media(handler, graph):
    handler.handle_message({"from": SENDER, "id": "wamid.img", "type": "image", "image": {"id": "i"}})
    assert graph.read == []


@needs_ffmpeg
def test_button_reply_answers_pending_voice_note(handler, graph, fake_stt, audio_dir):
    (audio_dir / "C-901.pcm.ogg").write_bytes(b"OggS")
    fake_stt.text, fake_stt.conf = "I fit vote if I no get PVC", 0.2
    handler.handle_message(audio_msg(graph))
    assert graph.buttons and not graph.texts
    msg = button_msg("lang_pcm")
    handler.handle_message(msg)
    assert graph.read[-1] == msg["id"]
    assert graph.texts[-1][1].endswith("Source: TEST SOURCE (dev only).")
    assert len(graph.audios) == 1


def test_button_without_pending_question(handler, graph):
    handler.handle_message(button_msg("lang_en"))
    assert graph.texts[-1][1] == "Please send your question again."
    handler.handle_message(button_msg("something_else"))
    assert len(graph.texts) == 1


@needs_ffmpeg
def test_buttons_fall_back_to_text(handler, graph, fake_stt):
    graph.fail_buttons = True
    fake_stt.conf = 0.2
    handler.handle_message(audio_msg(graph))
    assert graph.texts[-1][1] == "English or Pidgin? Reply 1 for English, 2 for Pidgin."


def test_stale_messages_skipped(verity, graph, settings, clock):
    now = [1_800_000_000.0]
    h = WhatsAppHandler(verity, graph, settings, clock=clock, wall=lambda: now[0])
    old = text_msg("Can I vote without a PVC?")
    old["timestamp"] = str(int(now[0] - 601))
    h.handle_message(old)
    assert not graph.texts and not graph.read and h.stale_skipped == 1
    fresh = text_msg("Can I vote without a PVC?")
    fresh["timestamp"] = str(int(now[0] - 30))
    h.handle_message(fresh)
    assert len(graph.texts) == 1
    off = WhatsAppHandler(verity, graph, settings.with_overrides(whatsapp_max_age_seconds=0), wall=lambda: now[0])
    assert not off.is_stale(old)


def test_stale_webhook_route(settings, verity, graph, capsys):
    import json as _json

    from fastapi.testclient import TestClient

    from engine.api import create_app

    with TestClient(create_app(settings, verity=verity, graph=graph)) as c:
        msg = text_msg("Can I vote without a PVC?")
        msg["timestamp"] = "1000"  # 1970
        body = _json.dumps({"entry": [{"changes": [{"field": "messages", "value": {"messages": [msg]}}]}]}).encode()
        r = c.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sign(body), "Content-Type": "application/json"})
        assert r.status_code == 200
    assert not graph.texts
    assert "skipped 1 stale message" in capsys.readouterr().err


def test_graph_retry_rules(gsettings):
    for status in (500, 503, 429):
        http = FakeHttp([resp(status), resp(200, json={"ok": 1})])
        assert GraphClient(gsettings, sleep=lambda s: None, http=http).send_text("234", "hi") == {"ok": 1}
        assert len(http.calls) == 2
    http = FakeHttp([resp(400, json={"error": {"code": 100, "error_subcode": 2018001, "message": "Bad param"}})])
    with pytest.raises(GraphError) as e:
        GraphClient(gsettings, sleep=lambda s: None, http=http).send_text("234", "hi")
    assert len(http.calls) == 1
    assert (e.value.status, e.value.code, e.value.subcode, e.value.meta_message) == (400, 100, 2018001, "Bad param")
    assert e.value.client_error and "tok" not in str(e.value)


def test_token_expired_prints_loud_line(gsettings, capsys):
    http = FakeHttp([resp(401, json={"error": {"code": 190, "message": "Session has expired"}})])
    with pytest.raises(GraphError) as e:
        GraphClient(gsettings, sleep=lambda s: None, http=http).send_text("234", "hi")
    assert e.value.code == 190 and len(http.calls) == 1
    err = capsys.readouterr().err
    assert "WHATSAPP_TOKEN is expired or invalid: create a System User token" in err
    assert "tok" not in err.replace("token", "")


def test_mark_read_typing_and_buttons_payloads(gsettings):
    http = FakeHttp([resp(200, json={"success": True}), resp(200, json={"messages": [{"id": "m"}]})])
    g = GraphClient(gsettings, sleep=lambda s: None, http=http)
    g.mark_read_typing("wamid.X")
    assert http.calls[0]["json"] == {
        "messaging_product": "whatsapp", "status": "read", "message_id": "wamid.X", "typing_indicator": {"type": "text"},
    }
    g.send_buttons("234", "English or Pidgin?", [("lang_en", "English"), ("lang_pcm", "Pidgin")])
    body = http.calls[1]["json"]
    assert body["type"] == "interactive" and body["interactive"]["type"] == "button"
    assert body["interactive"]["action"]["buttons"][1] == {"type": "reply", "reply": {"id": "lang_pcm", "title": "Pidgin"}}
    with pytest.raises(ValueError):
        g.send_buttons("234", "x", [("a", "This title is far too long")])
