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


class FakeMe:
    def __init__(self, me=None, fail=None):
        self._me = me or {"user_id": OUR_ID, "username": "verity_ng"}
        self.fail = fail

    def me(self):
        if self.fail:
            raise self.fail
        return self._me


@pytest.fixture
def igs(settings):
    return settings.with_overrides(ig_user_id=OUR_ID, ig_token="ig-token", ig_handle="verity_ng")


def test_check_meta_ok(igs, capsys):
    from scripts.check_meta import main

    assert main(igs, graph=FakeGraphInfo(), ig=FakeMe()) == 0
    out = capsys.readouterr().out
    assert "WhatsApp: OK (Verity" in out and "Instagram: OK (@verity_ng)" in out
    assert "fake-token" not in out and "ig-token" not in out


def test_check_meta_failures(igs, capsys):
    from scripts.check_meta import main

    err = GraphError("GET https://graph.facebook.com/v23.0/123456 failed: HTTP 401, Meta error 190", 401, 190)
    assert main(igs, graph=FakeGraphInfo(err), ig=FakeMe({"user_id": "other", "username": "x"})) == 1
    out = capsys.readouterr().out
    assert "WhatsApp: FAILED" in out and "Meta error 190" in out
    assert "IG_USER_ID is" in out and "IG_HANDLE doesn't match" in out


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
