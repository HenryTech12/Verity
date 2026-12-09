"""Send correctly signed sample Meta webhooks to a running Verity server, for testing
without phones.

Usage:
    uvicorn engine.api:create_app --factory --port 8000      # in another terminal
    python scripts/fake_meta_webhook.py [--base http://127.0.0.1:8000] [--only wa_text ...]

Samples: wa_text, wa_forwarded, wa_button, ig_comment, ig_mention.

They are signed with META_APP_SECRET (IG_APP_SECRET only if META_APP_SECRET is empty). The
server then tries to reply through Meta for real: WhatsApp replies go to the fake
sender below and fail harmlessly; Instagram replies fail because the IDs are made up.
Watch the server log. Real voice notes still need a phone.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.config import Settings  # noqa: E402

FAKE_SENDER = "2340000000000"  # not a real number


def _wa(message: dict) -> dict:
    message = {"from": FAKE_SENDER, "id": f"wamid.fake.{time.time_ns()}", "timestamp": str(int(time.time())), **message}
    return {"object": "whatsapp_business_account", "entry": [{"id": "0", "changes": [
        {"field": "messages", "value": {"messaging_product": "whatsapp", "messages": [message]}}]}]}


def samples(settings) -> dict[str, tuple[str, dict]]:
    n = time.time_ns()
    return {
        "wa_text": ("whatsapp", _wa({"type": "text", "text": {"body": "Can I vote without a PVC?"}})),
        "wa_forwarded": ("whatsapp", _wa({"type": "text", "text": {"body": "They said PVC collection has ended."},
                                          "context": {"forwarded": True}})),
        "wa_button": ("whatsapp", _wa({"type": "interactive",
                                       "interactive": {"type": "button_reply",
                                                       "button_reply": {"id": "lang_pcm", "title": "Pidgin"}}})),
        "ig_comment": ("instagram", {"object": "instagram", "entry": [{"id": settings.ig_user_id or "0", "changes": [
            {"field": "comments", "value": {"comment_id": f"fake-comment-{n}", "from": {"id": "1", "username": "tester"},
                                            "text": "Can I vote without a PVC?", "media": {"id": "fake-media"}}}]}]}),
        "ig_mention": ("instagram", {"object": "instagram", "entry": [{"id": settings.ig_user_id or "0", "changes": [
            {"field": "mentions", "value": {"media_id": "fake-media", "comment_id": f"fake-mention-{n}"}}]}]}),
    }


def signed(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def main(argv=None, http=None, settings=None) -> int:
    parser = argparse.ArgumentParser(description="Send signed sample Meta webhooks to a local server.")
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--only", action="append", help="sample name (repeatable)")
    args = parser.parse_args(argv)
    settings = settings or Settings.from_env()
    if http is None:
        import httpx

        http = httpx.Client(timeout=10)
    failed = 0
    for name, (channel, payload) in samples(settings).items():
        if args.only and name not in args.only:
            continue
        secret = settings.ig_webhook_secret if channel == "instagram" else settings.meta_app_secret
        if not secret:
            print(f"{name}: skipped (no app secret in .env)")
            continue
        body = json.dumps(payload).encode()
        resp = http.post(f"{args.base.rstrip('/')}/webhooks/{channel}", content=body,
                         headers={"Content-Type": "application/json", "X-Hub-Signature-256": signed(body, secret)})
        print(f"{name}: HTTP {resp.status_code}")
        failed += resp.status_code != 200
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
