"""INEC statement and fact-check replies on each channel (Part E): no network."""

import xml.etree.ElementTree as ET

import httpx
import pytest

from channels.instagram import InstagramHandler, SeenStore, fits
from channels.meta import GraphClient
from channels.phone import PhoneHandler
from channels.whatsapp import WhatsAppHandler
from engine.config import Settings
from engine.service import Verity
from tests.test_service import F001, S001, claim_settings
from tests.test_whatsapp import Clock, text_msg

CLAIM = "The governorship election has been moved to next month"


@pytest.fixture
def cverity(settings, tmp_path):
    v = Verity(claim_settings(settings, tmp_path, factchecks=(F001,), statements=(S001,)))
    yield v
    v.log.close()


def test_whatsapp_sends_fact_checks_with_a_link_preview(cverity, graph, settings):
    h = WhatsAppHandler(cverity, graph, settings, clock=Clock())
    h.handle_message(text_msg(CLAIM, forwarded=True))
    h.handle_message(text_msg("INEC chairman is dead", forwarded=True))
    h.handle_message(text_msg("Can I vote without a PVC?"))
    assert graph.previews == [True, True, False]
    assert graph.texts[0][1].startswith('Africa Check checked this claim on 12 December 2026 and rated it "False".')
    assert graph.texts[1][1].startswith("INEC said on 14 December 2024:")


def test_graph_client_sends_preview_url(tmp_path):
    calls = []

    class Http:
        def request(self, method, url, **kw):
            calls.append(kw)
            return httpx.Response(200, json={"messages": [{"id": "m"}]}, request=httpx.Request(method, url))

    g = GraphClient(Settings(whatsapp_token="tok", whatsapp_phone_number_id="1"), sleep=lambda s: None, http=Http())
    g.send_text("234", "see https://africacheck.org/x", preview_url=True)
    g.send_text("234", "hello")
    assert [c["json"]["text"]["preview_url"] for c in calls] == [True, False]


def test_phone_never_says_a_url(cverity, settings):
    phone = PhoneHandler(cverity, settings)
    for text, ending in ((CLAIM, "You can read it on africacheck.org."),
                         ("Is the INEC chairman dead?", "You can read it on inecnigeria.org.")):
        root = ET.fromstring(phone.answer(text, 0, "https://verity.example", lang="en"))
        said = " ".join(el.text or "" for el in root.iter("Say"))
        assert "http" not in said and "www." not in said
        assert ending in said
    replay = ET.fromstring(phone.menu("1", "en", 1, "F-001.en", "https://verity.example"))
    assert replay[0].text.startswith("Africa Check checked this claim on 12 December 2026 and rated it False.")


def test_phone_plays_the_clip_when_there_is_one(cverity, settings, audio_dir):
    (audio_dir / "F-001.en.ogg").write_bytes(b"OggS")
    phone = PhoneHandler(cverity, settings)
    root = ET.fromstring(phone.answer(CLAIM, 0, "https://verity.example", lang="en"))
    assert root[0].tag == "Play" and root[0].text.endswith("/webhooks/phone/audio/F-001/en.mp3")


def test_instagram_reply_has_no_link_and_fits(cverity, settings):
    s = settings.with_overrides(ig_user_id="1", ig_token="t", ig_handle="verity_ng")
    h = InstagramHandler(cverity, object(), s, SeenStore(s.log_db))
    out = h._reply_text(CLAIM, True)
    assert "http" not in out and fits(out)
    assert out.startswith('Africa Check checked this claim on 12 December 2026 and rated it "False". '
                          "You can read it on africacheck.org. Search Africa Check for 'A message says")
    statement = h._reply_text("INEC chairman is dead", True)
    assert "http" not in statement and statement.endswith("You can read it on inecnigeria.org.")
