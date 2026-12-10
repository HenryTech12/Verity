import json

import pytest

from channels.meta import GraphError
from tests.test_instagram import OUR_ID, sign

pytest.importorskip("fastapi")


class FakeGraphInfo:
    def __init__(self, fail=None):
        self.fail = fail

    def phone_info(self):
        if self.fail:
            raise self.fail
        return {"display_phone_number": "+1 555 0100", "verified_name": "Verity"}


class FakeAccounts:
    def __init__(self, accounts=None, fail=None, fields=("comments", "mentions")):
        self._accounts = accounts if accounts is not None else [{"id": OUR_ID, "username": "verity_ng"}]
        self.fail = fail
        self.fields = list(fields)
        self.subscribed = []

    def accounts(self):
        if self.fail:
            raise self.fail
        return self._accounts

    def subscribe(self, fields):
        self.subscribed.append(fields)
        self.fields = fields.split(",")
        return {"success": True}

    def subscribed_fields(self):
        return self.fields


@pytest.fixture
def igs(settings):
    return settings.with_overrides(ig_user_id=OUR_ID, ig_token="ig-token", ig_handle="verity_ng")


def test_check_meta_ok(igs, capsys):
    from scripts.check_meta import main

    assert main([], settings=igs, graph=FakeGraphInfo(), ig=FakeAccounts()) == 0
    out = capsys.readouterr().out
    assert "WhatsApp: OK (Verity" in out and "Instagram: OK (@verity_ng, via graph.facebook.com)" in out
    assert "webhooks subscribed (comments, mentions)" in out
    assert "fake-token" not in out and "ig-token" not in out


def test_check_meta_failures(igs, capsys):
    from scripts.check_meta import main

    err = GraphError("GET https://graph.facebook.com/v23.0/123456 failed: HTTP 401, Meta error 190", 401, 190)
    assert main([], settings=igs, graph=FakeGraphInfo(err),
                ig=FakeAccounts([{"id": "other", "username": "x"}])) == 1
    out = capsys.readouterr().out
    assert "WhatsApp: FAILED" in out and "Meta error 190" in out
    assert f"IG_USER_ID {OUR_ID} isn't an account this token can use" in out and "other (@x)" in out


def test_check_meta_handle_and_subscription(igs, capsys):
    from scripts.check_meta import main

    ig = FakeAccounts([{"id": OUR_ID, "username": "someone_else"}], fields=["comments"])
    assert main([], settings=igs, graph=FakeGraphInfo(), ig=ig) == 1
    out = capsys.readouterr().out
    assert "IG_HANDLE doesn't match" in out and "not subscribed to mentions" in out
    assert ig.subscribed == []  # read-only without --subscribe


def test_check_meta_subscribe(igs, capsys):
    from scripts.check_meta import main

    ig = FakeAccounts(fields=[])
    assert main(["--subscribe"], settings=igs, graph=FakeGraphInfo(), ig=ig) == 0
    assert ig.subscribed == ["comments,mentions"]
    assert "subscribed this app to comments,mentions" in capsys.readouterr().out


def test_fake_webhooks_are_accepted(igs, verity, graph):
    from fastapi.testclient import TestClient

    from engine.api import create_app
    from scripts.fake_meta_webhook import main
    from tests.test_instagram import FakeIG

    ig = FakeIG()
    with TestClient(create_app(igs, verity=verity, graph=graph, ig_client=ig, start_background=False)) as c:
        assert main(["--base", "http://testserver"], http=c, settings=igs) == 0  # every webhook gets 200
    assert graph.texts  # the WhatsApp text and forward were answered
    assert ig.replies  # the Instagram comment was answered


def test_fake_webhook_signature_helper():
    from scripts.fake_meta_webhook import signed

    body = json.dumps({"a": 1}).encode()
    assert signed(body, "test-secret") == sign(body)
