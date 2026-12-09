"""Check the WhatsApp and Instagram tokens in .env against Meta. Run this first
whenever a channel stops working.

Usage:
    python scripts/check_meta.py

These are real network calls (read-only), so this is a script, not a test.
It prints OK or Meta's error for each token, and never prints a token.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from channels.instagram_api import InstagramClient  # noqa: E402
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


def check_instagram(settings, client=None) -> bool:
    if not settings.instagram_enabled:
        print("Instagram: not configured (IG_USER_ID, IG_TOKEN)")
        return False
    try:
        me = (client or InstagramClient(settings)).me()
    except GraphError as exc:
        print(f"Instagram: FAILED: {exc}")
        return False
    print(f"Instagram: OK (@{me.get('username') or '?'})")
    ok = True
    if str(me.get("user_id") or "") != str(settings.ig_user_id):
        print(f"Instagram: warning: the token belongs to account {me.get('user_id')}, but IG_USER_ID is {settings.ig_user_id}")
        ok = False
    handle = settings.ig_handle.lstrip("@").lower()
    if handle != str(me.get("username") or "").lower():
        print("Instagram: warning: IG_HANDLE doesn't match the account's username; Verity might answer its own comments")
        ok = False
    return ok


def main(settings=None, graph=None, ig=None) -> int:
    settings = settings or Settings.from_env()
    results = [check_whatsapp(settings, graph), check_instagram(settings, ig)]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
