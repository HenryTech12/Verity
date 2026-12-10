"""Meta helpers: webhook signatures, shared Graph plumbing and the WhatsApp client.

Field names follow Meta's WhatsApp Cloud API docs
(https://developers.facebook.com/docs/whatsapp/cloud-api). If a call fails,
check them against Meta's current docs first.
"""

from __future__ import annotations

import hashlib
import hmac
import sys
import time
from pathlib import Path


class GraphError(Exception):
    """A Graph API call failed. Carries Meta's error fields when the response had them.

    Error object shape: https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes
    """

    def __init__(self, message: str, status: int | None = None, code: int | None = None,
                 subcode: int | None = None, meta_message: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.subcode = subcode
        self.meta_message = meta_message

    @property
    def client_error(self) -> bool:
        """A 4xx other than 429: retrying won't help (bad request, deleted item, no permission)."""
        return self.status is not None and 400 <= self.status < 500 and self.status != 429


# Meta throttling codes (WhatsApp error-codes page above; 17, 32 and 613 are Graph API
# rate limits: https://developers.facebook.com/docs/graph-api/overview/rate-limiting).
RATE_LIMIT_CODES = {4, 17, 32, 613, 80007, 130429, 131056}
TOKEN_EXPIRED = 190


def _meta_error(resp) -> tuple[int | None, int | None, str | None]:
    try:
        err = resp.json().get("error") or {}
    except Exception:  # noqa: BLE001 - not JSON
        return None, None, None
    if not isinstance(err, dict):
        return None, None, None
    def _int(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
    return _int(err.get("code")), _int(err.get("error_subcode")), (str(err["message"]) if err.get("message") else None)


def _retryable(status: int) -> bool:
    return status == 429 or status >= 500


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Check `X-Hub-Signature-256: sha256=<hex HMAC-SHA256 of the raw body>`."""
    if not app_secret or not header:
        return False
    if not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):].strip())


class MetaHTTP:
    """Shared plumbing for Meta's Graph hosts. One retry, only on a network error,
    HTTP 429 or 5xx; any other 4xx fails at once. Tokens never appear in errors."""

    token_name = "token"  # the setting to name when the token is rejected

    def __init__(self, base: str, sleep=time.sleep, http=None):
        self.base = base
        self._sleep = sleep
        self._http = http

    @property
    def http(self):
        if self._http is None:
            import httpx

            self._http = httpx.Client(timeout=20)
        return self._http

    def _auth(self, kwargs: dict) -> dict:
        """Add credentials to one request's kwargs."""
        return kwargs

    def _request(self, method: str, url: str, **kwargs):
        if not url.startswith("http"):
            url = self.base + url
        where = f"{method} {url.split('?')[0]}"
        kwargs = self._auth(dict(kwargs))
        last: GraphError | None = None
        for attempt in range(2):
            if attempt:
                self._sleep(2)
            try:
                resp = self.http.request(method, url, **kwargs)
            except Exception as exc:  # noqa: BLE001 - network errors get one retry
                last = GraphError(f"{where} failed: {type(exc).__name__}")
                continue
            if resp.status_code < 400:
                return resp
            code, subcode, msg = _meta_error(resp)
            detail = f"HTTP {resp.status_code}" + (f", Meta error {code}" if code is not None else "")
            if subcode is not None:
                detail += f"/{subcode}"
            if msg:
                detail += f": {msg}"
            last = GraphError(f"{where} failed: {detail}", resp.status_code, code, subcode, msg)
            if code == TOKEN_EXPIRED:
                print(f"!!! {self.token_name} is expired or invalid: create a System User token "
                      "(Meta error 190) !!!", file=sys.stderr)
            if not _retryable(resp.status_code):
                break
        raise last


class GraphClient(MetaHTTP):
    """WhatsApp Cloud API on graph.facebook.com, with the token as a Bearer header."""

    token_name = "WHATSAPP_TOKEN"

    def __init__(self, settings, sleep=time.sleep, http=None):
        super().__init__(f"https://graph.facebook.com/{settings.graph_api_version}", sleep, http)
        self.settings = settings

    def _auth(self, kwargs: dict) -> dict:
        headers = dict(kwargs.get("headers") or {})
        headers["Authorization"] = f"Bearer {self.settings.whatsapp_token}"
        kwargs["headers"] = headers
        return kwargs

    @property
    def _messages_path(self) -> str:
        return f"/{self.settings.whatsapp_phone_number_id}/messages"

    def send_text(self, to: str, body: str, preview_url: bool = False) -> dict:
        """preview_url=True shows a preview of the first link in the body (fact-check and INEC
        statement replies): https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/text-messages"""
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": bool(preview_url), "body": body},
        }
        return self._request("POST", self._messages_path, json=payload).json()

    def phone_info(self) -> dict:
        """The business number's display number and verified name (token check)."""
        params = {"fields": "display_phone_number,verified_name"}
        return self._request("GET", f"/{self.settings.whatsapp_phone_number_id}", params=params).json()

    def mark_read_typing(self, message_id: str) -> dict:
        """Blue ticks plus "typing…" (dismissed when we reply, or after 25 s).
        https://developers.facebook.com/documentation/business-messaging/whatsapp/typing-indicators/"""
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
            "typing_indicator": {"type": "text"},
        }
        return self._request("POST", self._messages_path, json=payload).json()

    def send_buttons(self, to: str, body: str, buttons: list[tuple[str, str]]) -> dict:
        """Interactive reply buttons: up to 3, titles up to 20 characters, ids up to 256,
        body up to 1024. https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/interactive-reply-buttons-messages"""
        if not 1 <= len(buttons) <= 3:
            raise ValueError("WhatsApp allows 1 to 3 reply buttons")
        for button_id, title in buttons:
            if not 1 <= len(title) <= 20 or not 1 <= len(button_id) <= 256:
                raise ValueError(f"button {button_id!r}: title must be 1-20 characters")
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": body[:1024]},
                "action": {
                    "buttons": [{"type": "reply", "reply": {"id": i, "title": t}} for i, t in buttons]
                },
            },
        }
        return self._request("POST", self._messages_path, json=payload).json()

    def upload_media(self, path, mime: str = "audio/ogg") -> str:
        p = Path(path)
        files = {"file": (p.name, p.read_bytes(), mime)}
        data = {"messaging_product": "whatsapp", "type": mime}
        resp = self._request("POST", f"/{self.settings.whatsapp_phone_number_id}/media", files=files, data=data)
        return resp.json()["id"]

    def send_audio(self, to: str, media_id: str) -> dict:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "audio",
            "audio": {"id": media_id},
        }
        return self._request("POST", self._messages_path, json=payload).json()

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        info = self._request("GET", f"/{media_id}").json()
        url = info.get("url")
        if not url:
            raise GraphError("media has no url")
        resp = self._request("GET", url)
        return resp.content, info.get("mime_type") or resp.headers.get("content-type", "")
