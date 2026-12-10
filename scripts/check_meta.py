"""Check the WhatsApp and Instagram tokens in .env against Meta. Run this first
whenever a channel stops working.

Usage:
    python scripts/check_meta.py               # read-only checks
    python scripts/check_meta.py --subscribe   # also subscribe IG_USER_ID to Instagram webhooks

These are real network calls, so this is a script, not a test. Without --subscribe it
only reads. It prints OK or Meta's error for each token, and never prints a token.

With the Instagram API with Unified Login, the webhook settings in the App Dashboard
are not enough: the app must also be subscribed to each Instagram account, once
(POST /{ig-user-id}/subscribed_apps). --subscribe does that for comments and mentions.
https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/migration-guide
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from channels.instagram_api import WEBHOOK_FIELDS, InstagramClient  # noqa: E402
from channels.meta import GraphClient, GraphError  # noqa: E402
from engine.config import Settings  # noqa: E402


def check_whatsapp(settings, graph=None) -> bool:
    if not (settings.whatsapp_token and settings.whatsapp_phone_number_id):
        print("WhatsApp: not configured (WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID)")
        return False
    try:
        info = (graph or GraphClient(settings)).phone_info()
    except GraphError as exc:
        print(f"WhatsApp: FAILED: {exc}")
        return False
    print(f"WhatsApp: OK ({info.get('verified_name') or '?'}, {info.get('display_phone_number') or '?'})")
    if not settings.meta_app_secret:
        print("WhatsApp: warning: META_APP_SECRET is empty, so webhooks will be refused")
    return True


def check_instagram(settings, client=None, subscribe: bool = False) -> bool:
    if not settings.instagram_enabled:
        print("Instagram: not configured (IG_USER_ID, IG_TOKEN)")
        return False
    client = client or InstagramClient(settings)
    try:
        accounts = client.accounts()
    except GraphError as exc:
        print(f"Instagram: FAILED: {exc}")
        return False
    ours = next((a for a in accounts if a["id"] == str(settings.ig_user_id)), None)
    if ours is None:
        found = ", ".join(f"{a['id']} (@{a['username'] or '?'})" for a in accounts) or "none"
        print(f"Instagram: FAILED: IG_USER_ID {settings.ig_user_id} isn't an account this token can use. "
              f"The token's accounts: {found}")
        return False
    print(f"Instagram: OK (@{ours['username'] or '?'}, via {settings.ig_api_host})")
    ok = True
    handle = settings.ig_handle.lstrip("@").lower()
    if handle != (ours["username"] or "").lower():
        print("Instagram: warning: IG_HANDLE doesn't match the account's username; Verity might answer its own comments")
        ok = False
    if not settings.meta_app_secret and not settings.ig_app_secret:
        print("Instagram: warning: META_APP_SECRET is empty, so webhooks will be refused")
        ok = False
    try:
        if subscribe:
            client.subscribe(WEBHOOK_FIELDS)
            print(f"Instagram: subscribed this app to {WEBHOOK_FIELDS} webhooks for IG_USER_ID")
        fields = client.subscribed_fields()
    except GraphError as exc:
        print(f"Instagram: webhook subscription check FAILED: {exc}")
        return False
    missing = [f for f in WEBHOOK_FIELDS.split(",") if f not in fields]
    if missing:
        print(f"Instagram: warning: not subscribed to {', '.join(missing)} webhooks; "
              "run `python scripts/check_meta.py --subscribe`")
        ok = False
    else:
        print(f"Instagram: webhooks subscribed ({', '.join(fields)})")
    return ok


def main(argv=None, settings=None, graph=None, ig=None) -> int:
    parser = argparse.ArgumentParser(description="Check the WhatsApp and Instagram tokens against Meta.")
    parser.add_argument("--subscribe", action="store_true",
                        help="subscribe this app to IG_USER_ID's comments and mentions webhooks (a write)")
    args = parser.parse_args(argv)
    settings = settings or Settings.from_env()
    results = [check_whatsapp(settings, graph), check_instagram(settings, ig, subscribe=args.subscribe)]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
