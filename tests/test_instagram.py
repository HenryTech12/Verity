import hashlib
import hmac
import json
import sqlite3

import httpx
import pytest

from channels.instagram import (
    ANSWERED,
    FAILED,
    MAX_REPLY_CHARS,
    SKIPPED,
    InstagramHandler,
    InstagramPoller,
    SeenStore,
    clean_text,
    fits,
    worth_answering,
)
from channels.instagram_api import InstagramClient
from channels.meta import GraphError

OUR_ID = "17841400000000001"
QUESTION = "Can I vote without a PVC?"


class FakeIG:
    """Records what Instagram would have received. No network."""

    def __init__(self):
        self.media = []  # [{"id", "comments_count"}]
        self.comments = {}  # media id -> [comment dicts]
        self.replies = []  # (comment id, message)
        self.mention_replies = []  # (media id, comment id, message)
        self.mention_texts = {}  # comment id or "media:<id>" -> text
        self.fail_reply = None  # GraphError to raise on reply
        self.fail_list = None

    def list_media(self, limit=10):
        if self.fail_list:
            raise self.fail_list
        return self.media[:limit]

    def list_comments(self, media_id):
        return list(self.comments.get(media_id, []))

    def reply_to_comment(self, comment_id, message):
        if self.fail_reply:
            raise self.fail_reply
        self.replies.append((comment_id, message))
        return {"id": "reply"}

    def mentioned_comment_text(self, comment_id):
        return self.mention_texts[comment_id]

    def mentioned_caption_text(self, media_id):
        return self.mention_texts[f"media:{media_id}"]

    def reply_to_mention(self, media_id, comment_id, message):
        if self.fail_reply:
            raise self.fail_reply
        self.mention_replies.append((media_id, comment_id, message))
        return {"id": "reply"}

    def post(self, media_id, cid, text, author_id="999", username="voter"):
        self.comments.setdefault(media_id, []).append(
            {"id": cid, "text": text, "from": {"id": author_id, "username": username}, "username": username}
        )
        if not any(m["id"] == media_id for m in self.media):
            self.media.append({"id": media_id, "comments_count": 0})
        for m in self.media:
            if m["id"] == media_id:
                m["comments_count"] = len(self.comments[media_id])


@pytest.fixture
def igsettings(settings):
    return settings.with_overrides(ig_user_id=OUR_ID, ig_token="ig-token", ig_handle="verity_ng")


@pytest.fixture
def ig():
    return FakeIG()


def make_handler(verity, ig, settings, backlog=True):
    h = InstagramHandler(verity, ig, settings, SeenStore(settings.log_db))
    h.answer_backlog = backlog
    return h


@pytest.fixture
def handler(verity, ig, igsettings):
    return make_handler(verity, ig, igsettings)


def http_error(status, code=None):
    return GraphError(f"HTTP {status}", status=status, code=code)


# -- text ----------------------------------------------------------------------------


def test_clean_text():
    assert clean_text("@verity_ng  Can I vote without a PVC? #NigeriaDecides https://t.co/x") == "Can I vote without a PVC?"
    assert clean_text("check www.example.com\n\n now  please") == "check now please"
    assert not worth_answering(clean_text("🔥🔥 @verity_ng"))
    assert not worth_answering("nice")
    assert not worth_answering("100 200")
    assert worth_answering("I fit vote?")


def test_fits():
    assert fits("a" * MAX_REPLY_CHARS)
    assert not fits("a" * (MAX_REPLY_CHARS + 1))
    assert not fits(" ".join(f"#t{i}" for i in range(31)))
    assert not fits(" ".join(f"@u{i}" for i in range(21)))


# -- polling ---------------------------------------------------------------------------


def test_new_comment_gets_one_reply(handler, ig):
    ig.post("m1", "c1", QUESTION)
    counts = handler.poll_once()
    assert counts[ANSWERED] == 1
    assert ig.replies[0][0] == "c1" and ig.replies[0][1].endswith("Source: TEST SOURCE (dev only).")
    assert not ig.replies[0][1].startswith("Here is what")  # own-post comments are questions, not rumours
    handler.poll_once()
    assert len(ig.replies) == 1


def test_own_comments_ignored(handler, ig):
    ig.post("m1", "c1", QUESTION, author_id=OUR_ID, username="someone")
    ig.post("m1", "c2", QUESTION, author_id="5", username="Verity_NG")
    handler.poll_once()
    assert ig.replies == []


def test_restart_never_replies_twice(verity, ig, igsettings):
    ig.post("m1", "c1", QUESTION)
    make_handler(verity, ig, igsettings).poll_once()
    make_handler(verity, ig, igsettings, backlog=False).poll_once()
    assert len(ig.replies) == 1


def test_bootstrap_skips_old_comments(verity, ig, igsettings):
    ig.post("m1", "c1", QUESTION)
    h = make_handler(verity, ig, igsettings, backlog=False)
    assert h.poll_once()["bootstrap"] == 1
    assert ig.replies == []
    ig.post("m1", "c2", QUESTION)  # new after the first run: answered
    h.poll_once()
    assert [r[0] for r in ig.replies] == ["c2"]


def test_bootstrap_survives_empty_first_poll(verity, ig, igsettings):
    h = make_handler(verity, ig, igsettings, backlog=False)
    h.poll_once()  # no comments at all yet
    ig.post("m1", "c1", QUESTION)
    h.poll_once()
    assert [r[0] for r in ig.replies] == ["c1"]


def test_emoji_only_skipped(handler, ig):
    ig.post("m1", "c1", "🔥🔥🔥")
    ig.post("m1", "c2", "nice")
    assert handler.poll_once()[SKIPPED] == 2
    assert ig.replies == [] and handler.store.get("c1")[0] == SKIPPED


def test_partisan_comment_gets_c001(handler, ig):
    ig.post("m1", "c1", "Who should I vote for?")
    handler.poll_once()
    assert ig.replies[0][1].startswith("Verity only explains")


def test_replies_to_threads_ignored(handler, ig):
    ig.post("m1", "c1", QUESTION)
    ig.comments["m1"][0]["parent_id"] = "c0"
    handler.poll_once()
    assert ig.replies == []


def test_at_most_20_replies_per_poll(handler, ig):
    for i in range(25):
        ig.post("m1", f"c{i}", QUESTION)
    assert handler.poll_once()[ANSWERED] == 20
    assert handler.poll_once()[ANSWERED] == 5


def test_4xx_marks_skipped(handler, ig):
    ig.post("m1", "c1", QUESTION)
    ig.fail_reply = http_error(400, code=100)
    assert handler.poll_once()[SKIPPED] == 1
    ig.fail_reply = None
    handler.poll_once()
    assert ig.replies == []


def test_5xx_retried_then_skipped(handler, ig):
    ig.post("m1", "c1", QUESTION)
    ig.fail_reply = http_error(500)
    handler.poll_once()
    assert handler.store.get("c1") == (FAILED, 1)
    handler.poll_once()
    assert handler.store.get("c1") == (FAILED, 2)
    handler.poll_once()
    assert handler.store.get("c1") == (SKIPPED, 3)
    ig.fail_reply = None
    handler.poll_once()
    assert ig.replies == []


def test_5xx_then_success(handler, ig):
    ig.post("m1", "c1", QUESTION)
    ig.fail_reply = http_error(503)
    handler.poll_once()
    ig.fail_reply = None
    handler.poll_once()
    assert handler.store.get("c1") == (ANSWERED, 1) and len(ig.replies) == 1


@pytest.mark.parametrize("err", [http_error(429), http_error(400, code=4), http_error(400, code=17),
                                 http_error(400, code=32), http_error(400, code=613)])
def test_rate_limit_backs_off(handler, ig, err):
    ig.post("m1", "c1", QUESTION)
    ig.fail_reply = err
    assert handler.interval == 60
    handler.poll_once()
    assert handler.interval == 120 and handler.store.get("c1") is None  # untouched, retried later
    for _ in range(5):
        handler.poll_once()
    assert handler.interval == 600
    ig.fail_reply = None
    handler.poll_once()
    assert handler.interval == 60 and len(ig.replies) == 1


def test_rate_limit_on_listing(handler, ig):
    ig.fail_list = http_error(429)
    handler.poll_once()
    assert handler.interval == 120
    ig.fail_list = http_error(500)
    with pytest.raises(GraphError):
        handler.poll_once()


def test_too_long_reply_shortens_source_then_c000(handler, ig, verity, monkeypatch, capsys):
    from engine.reply import Reply

    src = {"title": "TEST SOURCE", "section": "s" * 50}
    long = "word " * 430  # about 2150 characters
    text = f"{long}Source: TEST SOURCE, {'s' * 50}."
    monkeypatch.setattr(verity, "ask", lambda *a, **k: Reply("answer", "C-901", "en", text, source=src))
    out = handler._reply_text(QUESTION, False)
    assert out.endswith("Source: TEST SOURCE.") and out.startswith(long) and fits(out)
    too_long = Reply("answer", "C-901", "en", "x " * 1200 + "Source: TEST SOURCE.", source=src)
    monkeypatch.setattr(verity, "ask", lambda *a, **k: too_long)
    assert handler._reply_text(QUESTION, False).startswith("We can't confirm")
    assert "card C-901 doesn't fit" in capsys.readouterr().err


def test_input_error_line(handler, ig):
    ig.post("m1", "c1", "please " * 200)
    handler.poll_once()
    assert ig.replies[0][1] == "Please send a shorter question."


def test_only_ids_reach_the_database(handler, ig, igsettings):
    ig.post("m1", "c1", QUESTION + " +2348031234567", username="secret_voter")
    ig.post("m1", "c2", "🔥🔥")
    handler.poll_once()
    conn = sqlite3.connect(igsettings.log_db)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(ig_seen)")]
    assert cols == ["item_id", "status", "attempts", "ts"]
    dump = "\n".join(conn.iterdump())
    for bad in ("PVC", "2348031234567", "secret_voter", "999", "🔥"):
        assert bad not in dump


def test_poller_never_crashes(handler, ig, capsys):
    ig.fail_list = RuntimeError("boom")
    poller = InstagramPoller(handler)
    poller.run_once()
    assert "poll failed: RuntimeError" in capsys.readouterr().err


def test_poller_thread_starts_and_stops(handler, ig):
    ig.post("m1", "c1", QUESTION)
    waits = []

    poller = InstagramPoller(handler)
    poller._wait = lambda s: (waits.append(s), poller._stop.wait(0.01))
    poller.start()
    assert poller.running
    for _ in range(200):
        if ig.replies:
            break
        poller._stop.wait(0.01)
    poller.stop()
    assert not poller.running and len(ig.replies) == 1 and waits[0] == 60


def test_minimum_poll_interval(verity, ig, igsettings):
    h = make_handler(verity, ig, igsettings.with_overrides(ig_poll_seconds=5))
    assert h.interval == 30


# -- mentions and comment webhooks ---------------------------------------------------------


def test_comment_mention(handler, ig):
    ig.mention_texts["c9"] = "@verity_ng is it true they will cancel PVC collection?"
    assert handler.handle_mention("m9", "c9") in (ANSWERED, SKIPPED)
    assert ig.mention_replies[0][:2] == ("m9", "c9")
    handler.handle_mention("m9", "c9")
    assert len(ig.mention_replies) == 1


def test_caption_mention_is_forwarded(handler, ig, verity, monkeypatch):
    seen = {}
    real = verity.ask

    def spy(text, **kw):
        seen.update(kw)
        return real(text, **kw)

    monkeypatch.setattr(verity, "ask", spy)
    ig.mention_texts["media:m7"] = "@verity_ng " + QUESTION
    assert handler.handle_mention("m7", None) == ANSWERED
    assert seen["forwarded"] is True and seen["channel"] == "instagram"
    assert ig.mention_replies[0][:2] == ("m7", None)
    assert handler.store.get("media:m7")[0] == ANSWERED


def test_comment_change_instagram_login_shape(handler, ig):
    value = {"id": "c5", "from": {"id": "999", "username": "voter"}, "text": QUESTION, "media": {"id": "m1"}}
    assert handler.handle_comment_change(value) == ANSWERED
    assert ig.replies == [("c5", ig.replies[0][1])]
    # the poller later sees the same comment: no second reply
    ig.post("m1", "c5", QUESTION)
    handler.poll_once()
    assert len(ig.replies) == 1


def test_comment_change_facebook_login_shape_and_mention(handler, ig):
    own = {"comment_id": "c6", "from": {"id": OUR_ID}, "text": QUESTION, "media": {"id": "m1"}}
    assert handler.handle_comment_change(own) is None
    reply = {"comment_id": "c7", "parent_id": "c1", "from": {"id": "9"}, "text": QUESTION, "media": {"id": "m1"}}
    assert handler.handle_comment_change(reply) is None
    tagged = {"id": "c8", "from": {"id": "9"}, "text": "@Verity_NG " + QUESTION, "media": {"id": "other"}}
    assert handler.handle_comment_change(tagged) == ANSWERED
    assert ig.mention_replies[0][:2] == ("other", "c8")


def test_extract_changes_shapes():
    nested = {"object": "instagram", "entry": [{"id": "1", "changes": [{"field": "mentions", "value": {"media_id": "m"}}]}]}
    flat = [{"object": "instagram", "entry": [{"id": "1", "field": "comments", "value": {"id": "c"}}]}]
    assert InstagramHandler.extract_changes(nested) == [("mentions", {"media_id": "m"})]
    assert InstagramHandler.extract_changes(flat) == [("comments", {"id": "c"})]
    assert InstagramHandler.extract_changes({"entry": [{"changes": [{"field": "x", "value": "bad"}]}]}) == []


# -- HTTP routes -------------------------------------------------------------------------

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from engine.api import create_app  # noqa: E402


def sign(body: bytes, secret="test-secret"):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def client(igsettings, verity, ig):
    app = create_app(igsettings, verity=verity, ig_client=ig, start_background=False)
    with TestClient(app) as c:
        c.app_state = app.state
        yield c


def post(client, payload, secret="test-secret"):
    body = json.dumps(payload).encode()
    return client.post("/webhooks/instagram", content=body,
                       headers={"X-Hub-Signature-256": sign(body, secret), "Content-Type": "application/json"})


def test_webhook_handshake(client):
    q = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"}
    assert client.get("/webhooks/instagram", params=q).text == "42"
    assert client.get("/webhooks/instagram", params={**q, "hub.verify_token": "no"}).status_code == 403


def test_webhook_signature(client, ig):
    payload = {"entry": [{"changes": [{"field": "comments", "value": {"id": "c1", "text": QUESTION, "media": {"id": "m"}}}]}]}
    assert client.post("/webhooks/instagram", json=payload).status_code == 403
    assert post(client, payload, secret="wrong").status_code == 403
    assert post(client, payload).status_code == 200
    assert len(ig.replies) == 1


def test_webhook_ig_app_secret(igsettings, verity, ig):
    """Unified Login signs with META_APP_SECRET; an older Instagram Login app may sign
    with IG_APP_SECRET. Either is accepted, nothing else."""
    s = igsettings.with_overrides(ig_app_secret="ig-secret")
    with TestClient(create_app(s, verity=verity, ig_client=ig, start_background=False)) as c:
        payload = {"entry": [{"changes": [{"field": "mentions", "value": {"media_id": "m1"}}]}]}
        ig.mention_texts["media:m1"] = QUESTION
        assert post(c, payload, secret="wrong").status_code == 403
        assert post(c, payload, secret="ig-secret").status_code == 200
        assert post(c, payload).status_code == 200  # META_APP_SECRET
    assert ig.mention_replies[0][:2] == ("m1", None)
    assert len(ig.mention_replies) == 1  # the second delivery is a duplicate


def test_webhook_unified_login_comment(client, ig):
    """Unified Login comments use comment_id; the same comment arriving again as a
    mention isn't answered twice."""
    ig.mention_texts["c9"] = "@verity_ng " + QUESTION
    payload = {"object": "instagram", "entry": [{"id": OUR_ID, "time": 1, "changes": [
        {"field": "comments", "value": {"from": {"id": "5", "username": "voter"}, "comment_id": "c9",
                                        "text": QUESTION, "media": {"id": "m9"}}},
        {"field": "mentions", "value": {"comment_id": "c9", "media_id": "m9"}},
    ]}]}
    assert post(client, payload).status_code == 200
    assert len(ig.replies) + len(ig.mention_replies) == 1


def test_webhook_mentions(client, ig):
    ig.mention_texts["c3"] = "@verity_ng " + QUESTION
    ig.mention_texts["media:m2"] = "@verity_ng " + QUESTION
    payload = {"entry": [{"changes": [
        {"field": "mentions", "value": {"media_id": "m1", "comment_id": "c3"}},
        {"field": "mentions", "value": {"media_id": "m2"}},
    ]}]}
    assert post(client, payload).status_code == 200
    assert sorted((m, c) for m, c, _ in ig.mention_replies) == [("m1", "c3"), ("m2", None)]


def test_webhook_errors_return_200(client, ig, capsys):
    payload = {"entry": [{"changes": [{"field": "mentions", "value": {"media_id": "m1", "comment_id": "missing"}}]}]}
    assert post(client, payload).status_code == 200
    assert "error handling mentions webhook" in capsys.readouterr().err


def test_health_reports_channels(client):
    ch = client.get("/v1/health").json()["channels"]
    assert ch == {"whatsapp": True, "instagram": True, "instagram_poller": {"running": False, "last_poll": None}}


def test_no_instagram_routes_without_settings(settings, verity):
    with TestClient(create_app(settings, verity=verity, start_background=False)) as c:
        assert c.get("/webhooks/instagram").status_code == 404
        assert c.get("/v1/health").json()["channels"]["instagram"] is False


def test_poller_started_by_lifespan(igsettings, verity, ig):
    app = create_app(igsettings, verity=verity, ig_client=ig)
    with TestClient(app):
        assert app.state.instagram_poller.running
    assert not app.state.instagram_poller.running
    app = create_app(igsettings.with_overrides(ig_poll_seconds=0), verity=verity, ig_client=ig)
    assert getattr(app.state, "instagram_poller", None) is None


# -- client -------------------------------------------------------------------------------


class FakeHttp:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def resp(status=200, json=None):
    return httpx.Response(status, json=json, request=httpx.Request("GET", "https://x"))


def test_client_requests(igsettings):
    """Unified Login (the default): graph.facebook.com, Bearer token, explicit account ID."""
    http = FakeHttp([
        resp(json={"data": [{"id": "m1", "comments_count": 2}]}),
        resp(json={"data": [{"id": "c1"}], "paging": {"cursors": {"after": "A"}, "next": "https://next"}}),
        resp(json={"data": [{"id": "c2"}], "paging": {"cursors": {"after": "B"}, "next": "https://next"}}),
        resp(json={"data": [{"id": "c3"}], "paging": {"cursors": {"after": "C"}, "next": "https://next"}}),
        resp(json={"id": "r1"}),
        resp(json={"id": "r2"}),
        resp(json={"mentioned_comment": {"text": "hi @verity", "id": "c1"}, "id": OUR_ID}),
        resp(json={"data": [{"id": OUR_ID, "username": "verity_ng"}], "paging": {}}),
        resp(json={"success": True}),
        resp(json={"data": [{"id": "app", "subscribed_fields": ["comments", "mentions"]}]}),
    ])
    c = InstagramClient(igsettings, sleep=lambda s: None, http=http)
    assert c.list_media(5) == [{"id": "m1", "comments_count": 2}]
    assert [x["id"] for x in c.list_comments("m1")] == ["c1", "c2", "c3"]  # 3 pages at most
    c.reply_to_comment("c1", "answer")
    c.reply_to_mention("m1", None, "answer")
    assert c.mentioned_comment_text("c1") == "hi @verity"
    assert c.accounts() == [{"id": OUR_ID, "username": "verity_ng"}]
    c.subscribe()
    assert c.subscribed_fields() == ["comments", "mentions"]

    calls = http.calls
    assert calls[0]["url"] == f"https://graph.facebook.com/v23.0/{OUR_ID}/media"
    assert calls[0]["params"]["fields"] == "id,timestamp,comments_count" and calls[0]["params"]["limit"] == 5
    assert all(call["headers"]["Authorization"] == "Bearer ig-token" for call in calls)
    assert all("access_token" not in (call.get("params") or {}) for call in calls)  # never in a URL
    assert "from{id,username}" in calls[1]["params"]["fields"]
    assert calls[2]["params"]["after"] == "A" and calls[3]["params"]["after"] == "B"
    assert calls[4]["method"] == "POST" and calls[4]["url"].endswith("/c1/replies")
    assert calls[4]["params"]["message"] == "answer"
    assert calls[5]["url"].endswith(f"/{OUR_ID}/mentions") and "comment_id" not in calls[5]["params"]
    assert calls[6]["params"]["fields"] == "mentioned_comment.comment_id(c1){text}"
    assert calls[7]["url"].endswith("/me/assigned_instagram_accounts")
    assert calls[8]["method"] == "POST" and calls[8]["url"].endswith(f"/{OUR_ID}/subscribed_apps")
    assert calls[8]["params"]["subscribed_fields"] == "comments,mentions"
    assert calls[9]["method"] == "GET" and calls[9]["url"].endswith(f"/{OUR_ID}/subscribed_apps")


def test_client_legacy_instagram_login(igsettings):
    """An older app on graph.instagram.com: token as a query parameter, /me is the account."""
    s = igsettings.with_overrides(ig_api_host="graph.instagram.com")
    http = FakeHttp([resp(json={"data": []}), resp(json={"user_id": OUR_ID, "username": "verity_ng"})])
    c = InstagramClient(s, sleep=lambda s: None, http=http)
    c.list_media()
    assert c.accounts() == [{"id": OUR_ID, "username": "verity_ng"}]
    assert http.calls[0]["url"] == f"https://graph.instagram.com/v23.0/{OUR_ID}/media"
    assert all(call["params"]["access_token"] == "ig-token" for call in http.calls)
    assert all("Authorization" not in (call.get("headers") or {}) for call in http.calls)
    assert http.calls[1]["url"].endswith("/me") and http.calls[1]["params"]["fields"] == "user_id,username"


def test_client_errors_hide_token(igsettings, capsys):
    http = FakeHttp([resp(400, json={"error": {"code": 190, "message": "Invalid OAuth access token"}})])
    with pytest.raises(GraphError) as e:
        InstagramClient(igsettings, sleep=lambda s: None, http=http).accounts()
    assert "ig-token" not in str(e.value) and e.value.code == 190
    assert "IG_TOKEN is expired or invalid" in capsys.readouterr().err
    http = FakeHttp([resp(500), resp(502)])
    with pytest.raises(GraphError):
        InstagramClient(igsettings, sleep=lambda s: None, http=http).list_media()
    assert len(http.calls) == 2
    http = FakeHttp([resp(404)])
    with pytest.raises(GraphError):
        InstagramClient(igsettings, sleep=lambda s: None, http=http).list_media()
    assert len(http.calls) == 1


def test_instagram_poll_script(igsettings, verity, ig, capsys):
    from scripts.instagram_poll import main

    ig.post("m1", "c1", QUESTION)
    assert main(["--once"], client=ig, verity=verity, settings=igsettings) == 0
    assert ig.replies == []  # first run skips the backlog
    assert '"bootstrap": 1' in capsys.readouterr().out
    ig.post("m1", "c2", QUESTION)
    main(["--once"], client=ig, verity=verity, settings=igsettings)
    assert [r[0] for r in ig.replies] == ["c2"]


def test_instagram_poll_script_backlog(igsettings, verity, ig):
    from scripts.instagram_poll import main

    ig.post("m1", "c1", QUESTION)
    main(["--once", "--answer-backlog"], client=ig, verity=verity, settings=igsettings)
    assert [r[0] for r in ig.replies] == ["c1"]


def test_instagram_poll_script_needs_settings(settings, capsys):
    from scripts.instagram_poll import main

    assert main(["--once"], settings=settings) == 1
    assert "IG_USER_ID" in capsys.readouterr().out
