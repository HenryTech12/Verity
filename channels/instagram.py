"""Instagram channel: replies under comments on Verity's posts, and to @mentions.

Two ways in, one handler:
  A. Comments on Verity's own posts: a poller lists recent posts and their comments
     every IG_POLL_SECONDS and replies under each new one. Needs only Standard Access.
  B. @mentions (and comments) by webhook at /webhooks/instagram. Meta only sends these
     to apps that are Live, with Advanced Access and Business Verification.

Webhooks and polling share one seen-store, so nothing is answered twice. The store
holds comment and media IDs and a status, never text or usernames. Comment authors
are compared in memory only, to skip Verity's own comments.
"""


import json
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone

from channels.meta import RATE_LIMIT_CODES, GraphError, verify_signature
from engine.cards import CANT_CONFIRM
from engine.ocr import MAX_BYTES as OCR_MAX_BYTES, OcrError
from engine.reply import card_reply, render, source_line
from engine.service import MAX_CHARS, InputError
from engine.system_lines import line

ANSWERED, SKIPPED, FAILED = "answered", "skipped", "failed"
MAX_REPLIES_PER_POLL = 20
MAX_ATTEMPTS = 3
MAX_INTERVAL = 600  # back-off ceiling, seconds
MIN_POLL_SECONDS = 30
BOOTSTRAP_ID = "_bootstrapped"
# No limit for comment replies is documented in the API reference; captions allow
# 2200 characters, 30 hashtags and 20 @tags (IG User Media reference), so we use those.
MAX_REPLY_CHARS = 2200
MAX_HASHTAGS = 30
MAX_AT_TAGS = 20

_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_HANDLE = re.compile(r"@[\w.]+")
_HASHTAG = re.compile(r"#\w+")
_WORD = re.compile(r"[^\W\d_]+")


class RateLimited(Exception):
    """Meta says slow down: stop this poll and back off."""


def is_rate_limit(exc: GraphError) -> bool:
    return exc.status == 429 or (exc.code is not None and exc.code in RATE_LIMIT_CODES)


def clean_text(text: str) -> str:
    """Drop @handles, #hashtags and URLs; squeeze whitespace."""
    text = _URL.sub(" ", text or "")
    text = _HANDLE.sub(" ", text)
    text = _HASHTAG.sub(" ", text)
    return " ".join(text.split())


def worth_answering(text: str) -> bool:
    """At least two words with letters (not just emoji or "nice")."""
    return len(_WORD.findall(text)) >= 2


def fits(text: str) -> bool:
    return (
        len(text) <= MAX_REPLY_CHARS
        and len(_HASHTAG.findall(text)) <= MAX_HASHTAGS
        and len(_HANDLE.findall(text)) <= MAX_AT_TAGS
    )


class SeenStore:
    """Instagram items already handled: IDs and status only (no text, no usernames)."""

    SCHEMA = (
        "CREATE TABLE IF NOT EXISTS ig_seen (item_id TEXT PRIMARY KEY, status TEXT NOT NULL, "
        "attempts INTEGER NOT NULL DEFAULT 0, ts TEXT NOT NULL)"
    )

    def __init__(self, path: str):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.execute(self.SCHEMA)
        self._conn.commit()

    def get(self, item_id: str) -> tuple[str, int] | None:
        with self._lock:
            row = self._conn.execute("SELECT status, attempts FROM ig_seen WHERE item_id = ?", (item_id,)).fetchone()
        return (row[0], int(row[1])) if row else None

    def mark(self, item_id: str, status: str, attempts: int = 0) -> None:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            self._conn.execute(
                "INSERT INTO ig_seen (item_id, status, attempts, ts) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(item_id) DO UPDATE SET status = excluded.status, attempts = excluded.attempts, ts = excluded.ts",
                (str(item_id), status, int(attempts), ts),
            )
            self._conn.commit()

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM ig_seen").fetchone()[0])

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class InstagramHandler:
    def __init__(self, verity, client, settings, store: SeenStore, clock=time.time):
        self.verity = verity
        self.client = client
        self.settings = settings
        self.store = store
        self.clock = clock
        self.answer_backlog = False
        self.base_interval = max(MIN_POLL_SECONDS, int(settings.ig_poll_seconds or 0))
        self.interval = self.base_interval
        self.last_poll: float | None = None
        self._lock = threading.Lock()  # one item at a time: poller and webhook share the store

    # -- who wrote it --------------------------------------------------------------

    def is_own(self, comment: dict) -> bool:
        author = comment.get("from") or {}
        handle = (self.settings.ig_handle or "").lstrip("@").lower()
        author_id = str(author.get("id") or "")
        username = str(author.get("username") or comment.get("username") or "").lower()
        return bool(
            (author_id and author_id == str(self.settings.ig_user_id))
            or (handle and username == handle)
        )

    def mentions_us(self, text: str) -> bool:
        handle = (self.settings.ig_handle or "").lstrip("@").lower()
        return bool(handle) and f"@{handle}" in (text or "").lower()

    # -- polling (path A) ------------------------------------------------------------

    def poll_once(self) -> dict:
        """Check recent posts for new comments and reply. Returns counts, never text."""
        counts = {ANSWERED: 0, SKIPPED: 0, FAILED: 0, "bootstrap": 0}
        bootstrap = self.store.get(BOOTSTRAP_ID) is None and not self.answer_backlog
        sent = 0
        try:
            for media in self.client.list_media(self.settings.ig_max_posts):
                if not media.get("id") or int(media.get("comments_count") or 0) == 0:
                    continue
                for comment in self.client.list_comments(media["id"]):
                    cid = comment.get("id")
                    if not cid or comment.get("parent_id") or self.is_own(comment):
                        continue
                    seen = self.store.get(cid)
                    if seen and seen[0] in (ANSWERED, SKIPPED):
                        continue
                    if bootstrap:
                        self.store.mark(cid, SKIPPED)
                        counts["bootstrap"] += 1
                        continue
                    if sent >= MAX_REPLIES_PER_POLL:
                        continue  # next poll
                    status = self.handle_item(
                        cid, comment.get("text") or "", forwarded=False,
                        post=lambda msg, cid=cid: self.client.reply_to_comment(cid, msg),
                    )
                    counts[status] += 1
                    sent += status != SKIPPED
        except RateLimited:
            self.interval = min(MAX_INTERVAL, self.interval * 2)
            counts["rate_limited"] = self.interval
            return counts
        except GraphError as exc:
            if is_rate_limit(exc):
                self.interval = min(MAX_INTERVAL, self.interval * 2)
                counts["rate_limited"] = self.interval
                return counts
            raise
        finally:
            self.last_poll = self.clock()
        if self.store.get(BOOTSTRAP_ID) is None:
            self.store.mark(BOOTSTRAP_ID, SKIPPED)
        self.interval = self.base_interval
        return counts

    # -- one item --------------------------------------------------------------------

    def handle_item(self, item_id: str, raw_text: str, forwarded: bool, post) -> str:
        """Answer one comment or mention. Returns the status stored for it."""
        with self._lock:
            seen = self.store.get(item_id)
            if seen and seen[0] in (ANSWERED, SKIPPED):
                return seen[0]
            attempts = seen[1] if seen else 0
            text = clean_text(raw_text)
            if not worth_answering(text):
                self.store.mark(item_id, SKIPPED, attempts)
                return SKIPPED
            message = self._reply_text(text, forwarded)
            try:
                post(message)
            except GraphError as exc:
                if is_rate_limit(exc):
                    raise RateLimited() from exc
                if exc.client_error:  # deleted, hidden, or not allowed
                    self.store.mark(item_id, SKIPPED, attempts)
                    return SKIPPED
                attempts += 1
                status = SKIPPED if attempts >= MAX_ATTEMPTS else FAILED
                print(f"instagram: reply failed ({exc}); attempt {attempts}", file=sys.stderr)
                self.store.mark(item_id, status, attempts)
                return status
            self.store.mark(item_id, ANSWERED, attempts)
            return ANSWERED

    def _reply_text(self, text: str, forwarded: bool) -> str:
        try:
            # Instagram can't ask "English or Pidgin?" and wait, so an unsure language
            # falls back to English.
            reply = self.verity.ask(text, lang=None, channel="instagram", forwarded=forwarded, lang_hint="en")
        except InputError as exc:
            return line(exc.code, "en")
        out = render(reply, "instagram")["text"]
        if fits(out):
            return out
        if reply.source:
            full = source_line(reply.source, reply.lang)
            title = (reply.source.get("title") or "").strip()
            short = f"{line('source_label', reply.lang)} {title}."
            shorter = out.replace(full, short)
            if fits(shorter):
                return shorter
        print(f"instagram: warning: card {reply.card_id} doesn't fit an Instagram reply; sending C-000",
              file=sys.stderr)
        return self._cant_confirm(reply.lang)

    def _cant_confirm(self, lang: str) -> str:
        store = self.verity.store
        used_lang, entry = store.entry_for(CANT_CONFIRM, lang) or store.entry_for(CANT_CONFIRM, "en")
        reply = card_reply(store.card(CANT_CONFIRM), used_lang, entry, "cant_confirm", self.verity.settings.audio_dir)
        return render(reply, "instagram")["text"]

    # -- webhooks (path B) -----------------------------------------------------------

    def handle_mention(self, media_id: str, comment_id: str | None) -> str:
        """A mention of @Verity in someone's caption (no comment_id) or comment."""
        item_id = comment_id or f"media:{media_id}"
        seen = self.store.get(item_id)
        if seen and seen[0] in (ANSWERED, SKIPPED):
            return seen[0]
        try:
            text = (self.client.mentioned_comment_text(comment_id) if comment_id
                    else self._caption_and_image_text(media_id))
        except GraphError as exc:
            if is_rate_limit(exc):
                raise RateLimited() from exc
            status = SKIPPED if exc.client_error else FAILED
            self.store.mark(item_id, status, seen[1] if seen else 0)
            return status
        return self.handle_item(
            item_id, text, forwarded=True,
            post=lambda msg: self.client.reply_to_mention(media_id, comment_id, msg),
        )

    def _caption_and_image_text(self, media_id: str) -> str:
        """The caption, plus the text in the post's image when image reading is on."""
        if not self.verity.images_enabled():
            return self.client.mentioned_caption_text(media_id)
        media = self.client.mentioned_media(media_id)
        caption = media.get("caption") or ""
        if media.get("media_type") != "IMAGE" or not media.get("media_url"):
            return caption
        data = None
        try:
            data, mime = self.client.download_image(media["media_url"], OCR_MAX_BYTES)
            read = self.verity.image_text(data, mime)
        except (GraphError, OcrError) as exc:
            # The caption alone is still worth answering.
            print(f"instagram: image not read: {type(exc).__name__}", file=sys.stderr)
            return caption
        finally:
            data = None  # drop the image straight away
        return " ".join(part for part in (caption.strip(), read) if part)[:MAX_CHARS]

    def handle_comment_change(self, value: dict) -> str | None:
        """A `comments` webhook. Unified Login and Facebook Login send {comment_id,
        parent_id, from, text, media{id}}; an older Instagram Login app sends {id, from,
        text, media{id}}. Unified Login sends mentions in their own `mentions` field;
        Instagram Login put them here, so a comment that tags @IG_HANDLE is still
        treated as a mention (rumour wording, reply through /mentions). Both paths key
        on the comment ID, so one comment is never answered twice.
        https://developers.facebook.com/documentation/instagram-platform/webhooks/examples"""
        cid = value.get("id") or value.get("comment_id")
        media_id = (value.get("media") or {}).get("id")
        if not cid or value.get("parent_id") or self.is_own(value):
            return None
        text = value.get("text") or ""
        if self.mentions_us(text) and media_id:
            return self.handle_item(
                cid, text, forwarded=True,
                post=lambda msg: self.client.reply_to_mention(media_id, cid, msg),
            )
        return self.handle_item(cid, text, forwarded=False, post=lambda msg: self.client.reply_to_comment(cid, msg))

    def handle_change(self, field: str, value: dict) -> None:
        """One webhook change. Never raises."""
        try:
            if field == "mentions":
                if value.get("media_id"):
                    self.handle_mention(str(value["media_id"]), value.get("comment_id"))
            elif field == "comments":
                self.handle_comment_change(value)
        except RateLimited:
            print("instagram: rate limited while answering a webhook; it will be picked up by polling",
                  file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"instagram: error handling {field} webhook: {type(exc).__name__}: {exc}", file=sys.stderr)

    @staticmethod
    def extract_changes(payload) -> list[tuple[str, dict]]:
        """(field, value) pairs. Accepts the documented `changes` list, and the flatter
        shape some Instagram Login examples show (field and value on the entry)."""
        out: list[tuple[str, dict]] = []
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict):
                continue
            for entry in item.get("entry") or []:
                changes = entry.get("changes")
                if changes is None and entry.get("field"):
                    changes = [entry]
                for change in changes or []:
                    if isinstance(change, dict) and isinstance(change.get("value"), dict):
                        out.append((str(change.get("field")), change["value"]))
        return out


class InstagramPoller:
    """Runs poll_once on a daemon thread. Never crashes: errors are logged and retried."""

    def __init__(self, handler: InstagramHandler, wait=None):
        self.handler = handler
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._wait = wait or self._stop.wait

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="instagram-poller", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def run_once(self) -> None:
        try:
            counts = self.handler.poll_once()
            if any(counts.values()):
                print(f"instagram: poll {json.dumps(counts, sort_keys=True)}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"instagram: poll failed: {type(exc).__name__}: {exc}", file=sys.stderr)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self._wait(self.handler.interval)


def build_router(handler: InstagramHandler):
    from fastapi import APIRouter, BackgroundTasks, Request
    from fastapi.responses import JSONResponse, PlainTextResponse

    router = APIRouter()
    settings = handler.settings

    def _error(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})

    # Webhook setup (handshake and X-Hub-Signature-256):
    # https://developers.facebook.com/documentation/instagram-platform/webhooks/setup
    @router.get("/webhooks/instagram")
    def subscribe(request: Request):
        q = request.query_params
        expected = settings.webhook_verify_token
        if q.get("hub.mode") == "subscribe" and expected and q.get("hub.verify_token") == expected \
                and q.get("hub.challenge") is not None:
            return PlainTextResponse(q.get("hub.challenge"))
        return _error(403, "forbidden", "Verification failed.")

    @router.post("/webhooks/instagram")
    async def receive(request: Request, background: BackgroundTasks):
        body = await request.body()
        header = request.headers.get("X-Hub-Signature-256")
        if not any(verify_signature(secret, body, header) for secret in settings.ig_webhook_secrets):
            return _error(403, "forbidden", "Bad signature.")
        try:
            payload = json.loads(body)
        except ValueError:
            return _error(400, "invalid_input", "Body is not JSON.")
        for field, value in handler.extract_changes(payload):
            background.add_task(handler.handle_change, field, value)
        return {"status": "ok"}

    return router
