"""Instagram Graph API client (comments and mentions).

Same retry rule and GraphError as the WhatsApp client (channels/meta.py): one retry,
only on a network error, HTTP 429 or 5xx.

Built for the Instagram API with Unified Login, which Meta recommends for new apps
(new apps can't set up Instagram Login any more). Checked against Meta's docs on
2026-12-09:
- Unified Login: host graph.facebook.com, a Business Integration System User Access
  Token, and the Instagram account ID in every path (/me is the system user):
  https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login
  https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/authentication
  ("Don't put [access tokens] in ... URLs", so the token goes in the Authorization header.)
- Account IDs: GET /me/assigned_instagram_accounts?fields=id,username
  https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/get-started
- Webhook subscription per account: POST /{ig-user-id}/subscribed_apps?subscribed_fields=...
  https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/migration-guide
- Comment moderation (list comments, reply):
  https://developers.facebook.com/docs/instagram-platform/comment-moderation
- mentioned_comment / mentioned_media field expansions and POST /{ig-user-id}/mentions:
  https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/mentioned_comment
  https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/mentioned_media

IG_API_HOST=graph.instagram.com still works for an older app set up with Instagram
Login: there the token goes in the `access_token` query parameter, as that setup's
docs show, and /me is the Instagram account. Errors print the URL without its query
string, so the token never appears in a log.
"""

from __future__ import annotations

import time

from urllib.parse import urlsplit

from channels.meta import GraphError, MetaHTTP

MAX_COMMENT_PAGES = 3
# The comment author: `from{id,username}` per the IG Comment reference; `username`
# is also returned on its own for comments by other people.
COMMENT_FIELDS = "id,text,timestamp,parent_id,from{id,username},username"
# Both need instagram_manage_comments.
WEBHOOK_FIELDS = "comments,mentions"
# Hosts Meta serves post images from (media_url).
CDN_HOSTS = (".cdninstagram.com", ".fbcdn.net")


class InstagramClient(MetaHTTP):
    token_name = "IG_TOKEN"

    def __init__(self, settings, sleep=time.sleep, http=None):
        super().__init__(f"https://{settings.ig_api_host}/{settings.graph_api_version}", sleep, http)
        self.settings = settings

    @property
    def legacy_instagram_login(self) -> bool:
        """True for an older app on graph.instagram.com (Instagram Login)."""
        return self.settings.ig_api_host.strip().lower() == "graph.instagram.com"

    def _auth(self, kwargs: dict) -> dict:
        if self.legacy_instagram_login:
            params = dict(kwargs.get("params") or {})
            params["access_token"] = self.settings.ig_token
            kwargs["params"] = params
        else:
            headers = dict(kwargs.get("headers") or {})
            headers["Authorization"] = f"Bearer {self.settings.ig_token}"
            kwargs["headers"] = headers
        return kwargs

    @property
    def user_path(self) -> str:
        return f"/{self.settings.ig_user_id}"

    def list_media(self, limit: int = 10) -> list[dict]:
        params = {"fields": "id,timestamp,comments_count", "limit": int(limit)}
        return self._request("GET", f"{self.user_path}/media", params=params).json().get("data") or []

    def list_comments(self, media_id: str) -> list[dict]:
        """Top-level comments on one post, following the paging cursor for at most 3 pages."""
        comments: list[dict] = []
        params = {"fields": COMMENT_FIELDS}
        for _ in range(MAX_COMMENT_PAGES):
            data = self._request("GET", f"/{media_id}/comments", params=dict(params)).json()
            comments.extend(data.get("data") or [])
            paging = data.get("paging") or {}
            after = (paging.get("cursors") or {}).get("after")
            if not paging.get("next") or not after:
                break
            params["after"] = after
        return comments

    def reply_to_comment(self, comment_id: str, message: str) -> dict:
        return self._request("POST", f"/{comment_id}/replies", params={"message": message}).json()

    def mentioned_comment_text(self, comment_id: str) -> str:
        fields = f"mentioned_comment.comment_id({comment_id}){{text}}"
        data = self._request("GET", self.user_path, params={"fields": fields}).json()
        return ((data.get("mentioned_comment") or {}).get("text")) or ""

    def mentioned_caption_text(self, media_id: str) -> str:
        fields = f"mentioned_media.media_id({media_id}){{caption}}"
        data = self._request("GET", self.user_path, params={"fields": fields}).json()
        return ((data.get("mentioned_media") or {}).get("caption")) or ""

    def mentioned_media(self, media_id: str) -> dict:
        """caption, media_type and media_url of a post whose caption mentions us."""
        fields = f"mentioned_media.media_id({media_id}){{caption,media_type,media_url}}"
        data = self._request("GET", self.user_path, params={"fields": fields}).json()
        return data.get("mentioned_media") or {}

    def download_image(self, url: str, max_bytes: int) -> tuple[bytes, str]:
        """A post's image from Meta's CDN. No token is sent: media_url is a signed CDN link."""
        host = (urlsplit(url).hostname or "").lower()
        if urlsplit(url).scheme != "https" or not host.endswith(CDN_HOSTS):
            raise GraphError("media_url is not on Meta's CDN")
        resp = self.http.get(url, follow_redirects=False)
        if resp.status_code >= 400:
            raise GraphError(f"GET media_url failed: HTTP {resp.status_code}", resp.status_code)
        if len(resp.content) > max_bytes:
            raise GraphError("image too large")
        return resp.content, resp.headers.get("content-type", "")

    def reply_to_mention(self, media_id: str, comment_id: str | None, message: str) -> dict:
        params = {"media_id": media_id, "message": message}
        if comment_id:
            params["comment_id"] = comment_id
        return self._request("POST", f"{self.user_path}/mentions", params=params).json()

    def accounts(self) -> list[dict]:
        """The Instagram accounts this token can act for, as [{"id", "username"}]."""
        if self.legacy_instagram_login:
            me = self._request("GET", "/me", params={"fields": "user_id,username"}).json()
            return [{"id": str(me.get("user_id") or ""), "username": me.get("username") or ""}]
        data = self._request("GET", "/me/assigned_instagram_accounts", params={"fields": "id,username"}).json()
        return [{"id": str(a.get("id") or ""), "username": a.get("username") or ""} for a in data.get("data") or []]

    def subscribed_fields(self) -> list[str]:
        """Webhook fields this app is subscribed to for IG_USER_ID."""
        data = self._request("GET", f"{self.user_path}/subscribed_apps").json()
        fields: list[str] = []
        for app in data.get("data") or []:
            for f in app.get("subscribed_fields") or []:
                if f not in fields:
                    fields.append(f)
        return fields

    def subscribe(self, fields: str = WEBHOOK_FIELDS) -> dict:
        """Subscribe this app to IG_USER_ID's webhooks (Unified Login needs this once
        per account; the dashboard alone isn't enough)."""
        return self._request("POST", f"{self.user_path}/subscribed_apps",
                             params={"subscribed_fields": fields}).json()
