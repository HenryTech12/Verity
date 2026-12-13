"""Image reading: screenshots and posters checked like forwarded messages. No network,
and no real OCR model: a fake provider returns fixed text."""

import io
import time

import pytest
from PIL import Image

from channels.instagram import InstagramHandler, SeenStore
from channels.instagram_api import InstagramClient
from channels.meta import GraphError
from channels.whatsapp import WhatsAppHandler
from engine import ocr
from engine.ocr import OcrError
from engine.service import Verity
from engine.system_lines import line
from tests.test_service import F001, S001, claim_settings
from tests.test_whatsapp import SENDER, Clock

SEEN = {}


def png(width=40, height=20) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, format="PNG")
    return out.getvalue()


class FakeReader:
    def __init__(self):
        self.boxes = [("BREAKING:", 0.99), ("INEC chairman is dead", 0.95)]
        self.calls = []
        self.fail = False
        self.delay = 0.0

    def __call__(self, image, settings):
        self.calls.append(Image.open(io.BytesIO(image)).size)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("model crashed")
        return list(self.boxes)


@pytest.fixture
def reader():
    fake = FakeReader()
    ocr.register_provider("fake-ocr", fake)
    yield fake
    ocr._PROVIDERS.pop("fake-ocr", None)


@pytest.fixture
def iverity(settings, tmp_path, reader):
    s = claim_settings(settings, tmp_path, factchecks=(F001,), statements=(S001,))
    v = Verity(s.with_overrides(ocr_provider="fake-ocr", ocr_timeout=2.0))
    yield v
    v.log.close()


# -- engine/ocr.py ---------------------------------------------------------------------


@pytest.mark.parametrize("data,mime", [
    (b"", "image/png"),
    (b"not an image at all", "image/jpeg"),
    (b"x" * (ocr.MAX_BYTES + 1), "image/jpeg"),
    (png(), "image/gif"),
])
def test_unreadable_or_unsupported_images_are_refused(data, mime):
    with pytest.raises(OcrError) as exc:
        ocr.prepare(data, mime)
    assert exc.value.code == "unsupported_image"


def test_large_images_are_shrunk_before_reading(reader, settings):
    s = settings.with_overrides(ocr_provider="fake-ocr")
    ocr.read_text(png(4000, 1000), "image/png", s)
    assert reader.calls == [(2000, 500)]


def test_unsure_boxes_are_dropped_and_lines_joined(reader, settings):
    reader.boxes = [("INEC", 0.9), ("smudge", 0.2), ("press release", 0.8), ("  ", 0.99)]
    assert ocr.read_text(png(), "image/png", settings.with_overrides(ocr_provider="fake-ocr")) == "INEC press release"


def test_reader_failures_and_timeouts_become_image_failed(reader, settings):
    s = settings.with_overrides(ocr_provider="fake-ocr", ocr_timeout=0.2)
    reader.fail = True
    with pytest.raises(OcrError) as exc:
        ocr.read_text(png(), "image/png", s)
    assert exc.value.code == "image_failed"
    reader.fail, reader.delay = False, 0.5
    with pytest.raises(OcrError) as exc:
        ocr.read_text(png(), "image/png", s)
    assert exc.value.code == "image_failed"
    time.sleep(0.4)  # let the slow call finish before the next test uses the reader


def test_no_provider_means_images_are_off(settings):
    assert not ocr.enabled(settings)
    with pytest.raises(OcrError) as exc:
        ocr.read_text(png(), "image/png", settings)
    assert exc.value.code == "image_failed"


def test_an_unknown_provider_is_a_config_error(settings):
    from engine.config import ConfigError

    with pytest.raises(ConfigError, match="OCR_PROVIDER"):
        settings.with_overrides(ocr_provider="nope").require_engine()


# -- the service ----------------------------------------------------------------------


def test_image_text_matching_an_inec_statement_gets_it(iverity):
    reply, text = iverity.ask_image(png(), "image/png", "web")
    assert text == "BREAKING: INEC chairman is dead"
    assert reply.card_id == "S-001" and reply.text.startswith("INEC said on 14 December 2024:")


def test_image_text_is_treated_as_a_forward_never_an_answer_card(iverity, reader):
    # Typed, this matches answer card C-901; in an image it's a claim someone is passing on.
    reader.boxes = [("Can I vote without a PVC?", 0.99)]
    reply, _ = iverity.ask_image(png(), "image/png", "web")
    assert reply.type == "cant_confirm" and reply.card_id != "C-901"


def test_partisan_image_text_still_gets_no_verdict(iverity, reader):
    reader.boxes = [("Who will win the election? Candidate X leads mock results", 0.99)]
    reply, _ = iverity.ask_image(png(), "image/png", "web")
    assert reply.refused
    assert not any(w in reply.text.lower() for w in ("false", "fake", "lie"))


def test_caption_is_added_to_the_image_text(iverity, reader):
    reader.boxes = []
    reply, text = iverity.ask_image(png(), "image/png", "web", caption="INEC chairman is dead?")
    assert text == "INEC chairman is dead?" and reply.card_id == "S-001"


def test_no_text_in_the_image_gets_cant_confirm(iverity, reader):
    reader.boxes = []
    reply, text = iverity.ask_image(png(), "image/png", "web")
    assert text == "" and reply.type == "cant_confirm"


def test_image_text_is_never_logged(iverity):
    iverity.ask_image(png(), "image/png", "web")
    rows = iverity.log._conn.execute("SELECT * FROM requests").fetchall()
    assert rows and not any("chairman" in str(value).lower() for row in rows for value in row)


def test_images_never_ask_english_or_pidgin(iverity, reader):
    reader.boxes = [("xq zv", 0.99)]
    reply, _ = iverity.ask_image(png(), "image/png", "web", lang_hint="pcm")
    assert reply.type != "language_check" and reply.lang == "pcm"


# -- WhatsApp -------------------------------------------------------------------------


def image_msg(graph, media=None, caption=None, n=[0]):
    n[0] += 1
    media_id = f"img-{n[0]}"
    graph.media[media_id] = (media if media is not None else png(), "image/png")
    image = {"id": media_id, "mime_type": "image/png"}
    if caption:
        image["caption"] = caption
    return {"from": SENDER, "id": f"wamid.img{n[0]}", "type": "image", "image": image}


def test_whatsapp_image_gets_the_inec_statement(iverity, graph, settings):
    h = WhatsAppHandler(iverity, graph, settings, clock=Clock())
    h.handle_message(image_msg(graph))
    assert graph.texts[-1][1].startswith("INEC said on 14 December 2024:")
    assert graph.read  # typing indicator while reading


def test_whatsapp_unreadable_image_gets_a_line(iverity, graph, settings):
    h = WhatsAppHandler(iverity, graph, settings, clock=Clock())
    h.handle_message(image_msg(graph, media=b"not an image"))
    assert graph.texts[-1][1] == line("unsupported_image", "en")
    graph.fail_download = True
    h.handle_message(image_msg(graph))
    assert graph.texts[-1][1] == line("image_failed", "en")


def test_whatsapp_images_are_unsupported_when_reading_is_off(verity, graph, settings):
    h = WhatsAppHandler(verity, graph, settings, clock=Clock())
    h.handle_message(image_msg(graph))
    assert graph.texts[-1][1] == line("media_unsupported", "en")


# -- API ------------------------------------------------------------------------------


def test_api_reads_an_uploaded_image(iverity):
    from fastapi.testclient import TestClient

    from engine.api import create_app

    client = TestClient(create_app(verity=iverity))
    r = client.post("/v1/ask/image", files={"file": ("shot.png", png(), "image/png")})
    assert r.status_code == 200
    assert r.json()["card_id"] == "S-001" and r.json()["text_read"] == "BREAKING: INEC chairman is dead"
    bad = client.post("/v1/ask/image", files={"file": ("x.gif", png(), "image/gif")})
    assert bad.status_code == 415 and bad.json()["error"]["code"] == "unsupported_image"


# -- Instagram ------------------------------------------------------------------------


class FakeIG:
    def __init__(self, media):
        self.media = media
        self.replies = []
        self.downloads = []

    def mentioned_caption_text(self, media_id):
        return self.media.get("caption", "")

    def mentioned_media(self, media_id):
        return self.media

    def download_image(self, url, max_bytes):
        self.downloads.append(url)
        if url.endswith("broken"):
            raise GraphError("download failed")
        return png(), "image/png"

    def reply_to_mention(self, media_id, comment_id, message):
        self.replies.append(message)
        return {"id": "c1"}


def ig_handler(v, client, tmp_path):
    return InstagramHandler(v, client, v.settings, SeenStore(str(tmp_path / "seen.sqlite")))


def test_instagram_mention_on_an_image_post_reads_the_image(iverity, tmp_path):
    client = FakeIG({"caption": "@verity is this true?", "media_type": "IMAGE",
                     "media_url": "https://scontent.cdninstagram.com/v/x.jpg"})
    h = ig_handler(iverity, client, tmp_path)
    h.handle_mention("m1", None)
    assert client.downloads and client.replies[-1].startswith("INEC said on 14 December 2024:")


def test_instagram_falls_back_to_the_caption_when_the_image_fails(iverity, tmp_path):
    client = FakeIG({"caption": "@verity INEC chairman is dead?", "media_type": "IMAGE",
                     "media_url": "https://scontent.cdninstagram.com/broken"})
    h = ig_handler(iverity, client, tmp_path)
    h.handle_mention("m2", None)
    assert client.replies[-1].startswith("INEC said on 14 December 2024:")


def test_instagram_client_only_downloads_from_metas_cdn(settings):
    client = InstagramClient(settings.with_overrides(ig_user_id="1", ig_token="t"))
    for url in ("https://evil.example/x.jpg", "http://scontent.cdninstagram.com/x.jpg",
                "https://cdninstagram.com.evil.example/x.jpg"):
        with pytest.raises(GraphError):
            client.download_image(url, 1000)


def test_a_screenshot_with_other_text_still_matches_its_headline(iverity, reader):
    # The whole text fails the claim matcher's coverage check; the headline lines pass it.
    reader.boxes = [("Naija Gist Updates", 0.9), ("BREAKING NEWS", 0.9), ("INEC chairman is", 0.9),
                    ("dead in London hospital", 0.9), ("Share before they delete it!!", 0.9), ("10:42 AM", 0.9)]
    reply, _ = iverity.ask_image(png(), "image/png", "web")
    assert reply.card_id == "S-001"


def test_segments_are_lines_and_short_runs():
    assert ocr.segments(["a", "b", "c"]) == ["a", "b", "c", "a b", "b c", "a b c"]
    assert len(ocr.segments([str(i) for i in range(100)])) == 60


def test_rapidocr_runs_lean_enough_for_a_512mb_server():
    """The text detector is capped on the long side; defaults ran out of memory on Render."""
    from engine.ocr import RAPIDOCR_PARAMS

    assert RAPIDOCR_PARAMS["Det.limit_type"] == "max"
    assert RAPIDOCR_PARAMS["Det.limit_side_len"] <= 960
    assert RAPIDOCR_PARAMS["Global.use_cls"] is False
    assert RAPIDOCR_PARAMS["Rec.rec_batch_num"] == 1
