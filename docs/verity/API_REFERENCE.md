# API Reference: Verity v0.1.0

Base URL: `http://localhost:8000` (local demo). Interactive docs: `/docs`.
Format: JSON, UTF-8. Versioning: `/v1`. Timestamps: ISO 8601 (UTC).
Auth: none for `/v1/ask`, `/v1/ask/audio`, `/v1/audio`, `/v1/health`; a secret token for
`/v1/reload`; signatures for the WhatsApp and phone webhooks.

## Browser clients (CORS)

A web app on another origin (such as the React demo) can call the API from the browser
when its origin is listed in `CORS_ORIGINS` (comma-separated, exact origins such as
`http://localhost:5173,https://demo.example.com`; `*` and paths are refused at startup).
Empty means no CORS headers, so browsers on other origins are blocked.

- Methods: `GET`, `POST`, `OPTIONS`. Request header: `Content-Type` (plus the CORS-safelisted ones).
  No cookies or credentials. Preflights are cached for 600 seconds.
- `X-Reload-Token` is not allowed, so `/v1/reload` can't be called from a browser: it stays server-side.
- Error replies (4xx and 500) carry the CORS headers too, so the browser can read our JSON error.
- `audio_url` is a relative path, `/v1/audio/{card_id}/{lang}`: prefix it with the API base URL
  (for example `https://verity-wg3x.onrender.com/v1/audio/C-901/pcm`). It is `null` when the card has no
  recorded clip in that language. An `<audio>` element plays it without CORS.

## Conventions

Errors are always:

```json
{"error": {"code": "invalid_input", "message": "Please send a shorter question."}}
```

`message` is the user-facing line for that code, safe to show as-is.

| Code | Status | Meaning |
|---|---|---|
| `invalid_input` | 400 | Empty, over 500 characters, or a bad field |
| `invalid_cards` | 400 | `/v1/reload` found a bad cards file (old cards stay live) |
| `unauthorized` | 401 | Missing or wrong `X-Reload-Token` |
| `not_found` | 404 | No audio for that card and language |
| `audio_too_long` | 413 | Audio over 5 MB or over 60 seconds |
| `unsupported_audio` | 415 | Audio ffmpeg can't decode |
| `rate_limited` | 429 | Reserved |
| `internal` | 500 | Unexpected error |
| `speech_failed` | 502 | Speech-to-text failed or heard nothing |

## The reply object

Every answer endpoint returns a reply:

```json
{
  "type": "answer",
  "card_id": "C-901",
  "lang": "pcm",
  "text": "TEST ANSWER for development only. Not real election information. Source: TEST SOURCE (dev only).",
  "source": {"title": "TEST SOURCE (dev only)", "url": "", "section": "n/a"},
  "audio_url": null,
  "score": 1.0,
  "refused": false,
  "router": "off"
}
```

| Field | Type | Description |
|---|---|---|
| `type` | string | `answer`, `rumour` (forwarded message), `inec_statement` (S-card), `factcheck` (F-card), `cant_confirm` (C-000 or C-002), `not_our_area` (C-001, partisan), `language_check`, `info` (greeting, language not live), `error` |
| `card_id` | string or null | The card used; null for system lines |
| `lang` | string | Language of the reply: `en`, `pcm`, `yo`, `ha`, `ig` |
| `text` | string | Exactly what to show or say. For answers it ends with `Source: <title>, <section>.` |
| `source` | object or null | The card's source (answers and rumours). For `inec_statement` and `factcheck`: `{"publisher", "url", "date"}`; the web page shows the link, opening in a new tab |
| `audio_url` | string or null | Relative path `/v1/audio/{card_id}/{lang}` when a recorded clip exists (prefix it with the API base URL); `null` when the card has no clip |
| `score` | number or null | Match score (0–1) |
| `refused` | boolean | True for C-000, C-001 and system lines that don't answer |
| `router` | string or null | How the Groq router took part: `off` (`ROUTER=off`), `skipped` (a free check such as small talk answered), `ok` (labels used), `fallback` (no labels: the router-off path). The eval counts fallbacks |

## Endpoints

### `POST /v1/ask`

Answer a typed question.

```json
{"text": "I fit vote if I no get PVC?", "lang": "pcm", "channel": "web", "forwarded": false}
```

| Field | Type | Required | Description |
|---|---|---|---|
| text | string | yes | 1–500 characters |
| lang | string | no | `en`, `pcm`, `yo`, `ha`, `ig`; omit to let Verity choose |
| channel | string | no | `whatsapp`, `phone`, `instagram`, `web` (default), `eval` |
| forwarded | boolean | no | True for a forwarded message: the reply starts "Here is what INEC's official guidance says:" |

Response `200`: a reply object. Errors: 400.

### `POST /v1/ask/audio`

Answer a spoken question. `multipart/form-data`: `file` (any audio ffmpeg reads, up to
5 MB and 60 s), optional `channel`, `lang`, `forwarded`.

Response `200`: a reply object plus `"transcript"` (returned to the caller, never logged).
If the language is unclear, `type` is `language_check` ("English or Pidgin?…"); send the
question again with `lang`. When the question matches no card in any language, Verity skips
that step and returns C-000 (`cant_confirm`) in English, or in `lang_hint` if it is live. Errors: 400, 413, 415, 502.

### `POST /v1/ask/image`

Check a screenshot or poster. `multipart/form-data`: `file` (JPEG, PNG or WebP, up to 8 MB),
optional `channel`, `lang`, `caption` (up to 500 characters). Needs `OCR_PROVIDER`.

The text in the picture (with the caption) is handled like a forwarded message: an INEC
statement or published fact-check that matches, else "we can't confirm this yet". Never an
answer card, and never a verdict of Verity's own. The language is never asked: unsure means
English.

Response `200`: a reply object plus `"text_read"` (returned to the caller, never logged).
Errors: 400, 415 `unsupported_image` (not a readable JPEG, PNG or WebP, or too large),
502 `image_failed` (picture reading is off, failed or took longer than `OCR_TIMEOUT`).

### `GET /v1/audio/{card_id}/{lang}`

The card's recorded clip (`audio/ogg`). Only known card IDs and languages are served.
Error: 404.

### `POST /v1/reload`

Reload `cards.json` without restarting. Header `X-Reload-Token: <RELOAD_TOKEN>`.
Response `200`: `{"cards_live": 6}`. Errors: 401; 400 `invalid_cards` (previous cards stay live).

### `GET /v1/health`

```json
{"status": "ok", "version": "0.1.0", "cards_live": 6, "audio_missing": 12, "languages": ["en", "pcm"], "include_drafts": true,
 "models": {"language_detector": false, "rumour_sorter": false},
 "router": {"mode": "off", "model": null, "last_error_code": null},
 "claims": {"threshold": 0.89, "in_use": true, "statements_live": {}, "factchecks_live": {"en": 2}, "expiring_soon": [], "audio_missing": []},
 "channels": {"whatsapp": true, "instagram": true, "instagram_poller": {"running": true, "last_poll": "2026-12-09T12:00:00+00:00"}}}
```

`models` says whether each trained model file loaded. With `rumour_sorter: false`, every
forwarded message and Instagram tag gets C-000.

`router` gives `ROUTER`, the Groq model when it's on, and the last router error code
(`timeout`, `network`, `rate_limited`, `http_<status>`, `bad_response`, `invalid_labels`).
No key and no text.

`claims` gives `FACTCHECK_THRESHOLD` (null: no claim card is used), whether claim cards are in
use, live S- and F-cards per language, card IDs expiring within 14 days, and the clips still missing (`F-001.en`).

`audio_missing` counts usable card entries with no clip. `channels` says which channels are
configured, whether the Instagram poller thread is running, and when it last polled (UTC).
No secrets.

### Webhooks (only present when configured)

| Route | Used by | Notes |
|---|---|---|
| `GET /webhooks/whatsapp` | Meta | Subscription handshake: echoes `hub.challenge` when `hub.verify_token` matches |
| `POST /webhooks/whatsapp` | Meta | Checks `X-Hub-Signature-256` (`META_APP_SECRET`); queues messages and returns `{"status":"ok"}` at once. Handles `text`, `audio`, `interactive` (`button_reply` ids `lang_en`, `lang_pcm`); skips messages older than `WHATSAPP_MAX_AGE_SECONDS`; ignores `statuses` |
| `GET /webhooks/instagram` | Meta | Same handshake as WhatsApp |
| `POST /webhooks/instagram` | Meta | Checks `X-Hub-Signature-256` against `META_APP_SECRET` (or `IG_APP_SECRET`, for an older Instagram Login app); returns 200 at once. Fields: `comments` (`value.comment_id` with Unified Login, `value.id` with Instagram Login; `from`, `text`, `media.id`) and `mentions` (`value.media_id`, optional `value.comment_id`). Only when `IG_USER_ID` and `IG_TOKEN` are set |
| `POST /webhooks/phone/voice` | Twilio | Incoming call: language key (1 English, 2 Pidgin); checks `X-Twilio-Signature`; returns TwiML |
| `POST /webhooks/phone/language` | Twilio | The language key pressed (`Digits`) |
| `POST /webhooks/phone/ask` | Twilio | Listen for one question (`lang`, `n`, `miss` in the query) |
| `POST /webhooks/phone/answer` | Twilio | The caller's transcribed question (`SpeechResult`); answer, then the menu |
| `POST /webhooks/phone/menu` | Twilio | Menu key: 1 hear it again, 2 ask another question (3 per call) |
| `GET /webhooks/phone/prompt/{key}/{lang}.mp3` | Twilio `<Play>` | Recorded prompt from `audio/prompts/` as MP3 |
| `GET /webhooks/phone/audio/{card_id}/{lang}.mp3` | Twilio `<Play>` | Card clip as MP3 |
| `GET /webhooks/phone/tts/{key}.mp3` | Twilio `<Play>` | YarnGPT-voiced line, cached in memory |

### Privacy policy

`GET /privacy` serves the privacy policy as HTML (for Meta's App settings > Basic > Privacy Policy URL).
It names the speech providers from `STT_PROVIDER` and `VOICE_PROVIDER` and, if set, the contact in
`PRIVACY_CONTACT`. `GET /data-deletion` serves the same page (status 200, no redirect), which includes the "Deleting your data" section (for Meta's
User data deletion field).

### Web page

`GET /web/` serves the demo page from `WEB_DIR`, if that folder exists.

## Rate limits

WhatsApp: 10 messages per sender per minute; extra messages are dropped silently.
The HTTP API has no rate limit yet (add one at the proxy before public use).

## Privacy notes

Logged per request (claim replies log the `S-`/`F-` card ID or `C-002`): time (UTC), channel, language, card ID, score, refused, latency in ms,
error code. **Not logged:** question text, transcripts, audio, phone numbers, WhatsApp IDs.
There is nothing personal to delete. Log retention: the log is a SQLite file (`LOG_DB`) on the server's own disk. On Render that disk is temporary, so the prototype's log is wiped at every deploy or restart, and no copy is kept anywhere else. For real use: keep it for at most 90 days, then delete it (to be confirmed in the legal review).

## Changelog

| Version | Date | Change |
|---|---|---|
| 0.1.0 | 2026-12-02 | Engine, card export, API, WhatsApp |
| 0.1.0 | 2026-12-08 | Twilio phone line; YarnGPT speech-to-text and voices |
| 0.2.0 | 2026-12-09 | Phone: keypad language choice, 3-question limit, replay menu |
| 0.3.0 | 2026-12-09 | WhatsApp buttons and typing indicator; Instagram webhook; `channels` in health |
| 0.3.1 | 2026-12-09 | Without the rumour sorter model, forwards get C-000; `models` in health |
| 0.3.2 | 2026-12-09 | `GET /privacy` privacy policy and `GET /data-deletion`; `PRIVACY_CONTACT` |
| 0.4.0 | 2026-12-09 | Yoruba ready: language check and WhatsApp buttons list every live language (3 = Yoruba); Yoruba draft system lines; phone Yoruba behind `TWILIO_SPEECH_LANGUAGE_YO` and `YARNGPT_VOICE_YO` |
| 0.5.0 | 2026-12-09 | Optional Groq router (`ROUTER=groq`, off by default): `router` in replies and health; labels-only log columns |
| 0.5.1 | 2026-12-10 | CORS for browser clients (`CORS_ORIGINS`); error replies carry the CORS headers |
| 0.6.0 | 2026-12-10 | Rumour replies: `inec_statement` and `factcheck` reply types, C-002, `claims` in health; WhatsApp link previews for them |
| 0.6.1 | 2026-12-10 | Meta policy: the intro says Verity is independent and not INEC; "help" / "talk to a person" gets the `human_help` line (`SUPPORT_CONTACT`) |
