"""Instagram Graph API client (comments and mentions).

Same retry rule and GraphError as the WhatsApp client (channels/meta.py): one retry,
only on a network error, HTTP 429 or 5xx.

Checked against Meta's docs on 2026-12-09:
- Comment moderation (list comments, reply):
  https://developers.facebook.com/docs/instagram-platform/comment-moderation
- Mentions with Instagram Login (POST /<IG_ID>/mentions on graph.instagram.com):
  https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/mentions/
- mentioned_comment / mentioned_media field expansions:
  https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/mentioned_comment
  https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/mentioned_media
  (documented on graph.facebook.com only; whether graph.instagram.com serves them is untested)
- /me?fields=user_id,username:
  https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/get-started
The docs' examples for graph.instagram.com pass the token as the `access_token`
query parameter, so this client does the same. Errors print the URL without its
query string, so the token never appears in a log.
"""

from __future__ import annotations

import time

from channels.meta import MetaHTTP

MAX_COMMENT_PAGES = 3
# The comment author: `from{id,username}` per the IG Comment reference; `username`
# is also returned on its own for comments by other people.
COMMENT_FIELDS = "id,text,timestamp,parent_id,from{id,username},username"


class InstagramClient(MetaHTTP):
    token_name = "IG_TOKEN"

    def __init__(self, settings, sleep=time.sleep, http=None):
        super().__init__(f"https://{settings.ig_api_host}/{settings.graph_api_version}", sleep, http)
        self.settings = settings

    def _auth(self, kwargs: dict) -> dict:
        params = dict(kwargs.get("params") or {})
        params["access_token"] = self.settings.ig_token
        kwargs["params"] = params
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

    def reply_to_mention(self, media_id: str, comment_id: str | None, message: str) -> dict:
        params = {"media_id": media_id, "message": message}
        if comment_id:
            params["comment_id"] = comment_id
        return self._request("POST", f"{self.user_path}/mentions", params=params).json()

    def me(self) -> dict:
        return self._request("GET", "/me", params={"fields": "user_id,username"}).json()
