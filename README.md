# Verity

> Verity answers Nigerian voters' "how do I vote?" questions by phone, WhatsApp, Instagram and the web, in English and Pidgin first, using only human-checked answer cards taken from official INEC sources.
> **Track:** 3 (Inclusive and Multilingual Civic Tech) | **Team:** Verity | **Status:** Prototype

**This prototype is not approved for operational electoral deployment.**

## Problem

Many voters can't easily find clear, correct answers to practical voting questions (registration, PVCs, voting day, accessibility) in the language they speak, on the channel they already use. Viral messages fill the gap. Verity gives the official answer, with its source, or says it can't confirm. See the Track 3 brief, problem statement 3A: `docs/01_technical_briefs/track3_inclusive_multilingual_civic_tech.md`.

## What it does (and does not do)

Every answer is a pre-written, human-checked **answer card** taken from official INEC sources. The software only:

1. works out the language,
2. turns speech into text,
3. optionally (only when `ROUTER=groq`), asks an LLM for fixed labels: kind, area, language and whether there are two questions (see [The Groq router](#the-groq-router)),
4. picks the best-matching card,
5. replies with that card's exact text and its source, or refuses.

**Verity does not:**

- generate answers. An LLM (Groq, only when `ROUTER=groq`) may only label messages: kind, area, language and whether there are two questions. It never writes text a voter sees;
- call or scrape live INEC systems (voter verification, polling unit locator, IReV);
- store message text, transcripts, audio, phone numbers, WhatsApp IDs or usernames (the log holds only time, channel, language, card ID, score, refused, latency and error code);
- talk about candidates or parties: partisan questions get card C-001;
- tell people a rumour is "false": forwarded messages get the official guidance, prefixed "Here is what INEC's official guidance says:".

## Submission documents

Drafts in `docs/verity/` (items marked **[TO FILL]** need the team's input):

| Document | File |
| --- | --- |
| Problem statement | [docs/verity/PROBLEM_STATEMENT.md](docs/verity/PROBLEM_STATEMENT.md) |
| Methodology | [docs/verity/METHODOLOGY.md](docs/verity/METHODOLOGY.md) |
| Model/System card | [docs/verity/MODEL_CARD.md](docs/verity/MODEL_CARD.md) |
| Safety and limitations | [docs/verity/SAFETY_AND_LIMITATIONS.md](docs/verity/SAFETY_AND_LIMITATIONS.md) |
| Datasheet (answer cards) | [docs/verity/DATASHEET.md](docs/verity/DATASHEET.md) |
| Architecture | [docs/verity/ARCHITECTURE.md](docs/verity/ARCHITECTURE.md) |
| API reference | [docs/verity/API_REFERENCE.md](docs/verity/API_REFERENCE.md) |
| Evaluation report | [docs/verity/EVALUATION_REPORT.md](docs/verity/EVALUATION_REPORT.md) |

## Status

| Step | What | Owner | Status |
| --- | --- | --- | --- |
| H1 | Repo scaffold, settings | Henry | Done |
| H2 | Card spreadsheet skeleton (`data/cards/cards.csv`) | Henry | Done (answers to be written by Yusuf) |
| H3 | Card export and validation (`scripts/export_cards.py`) | Henry | Done |
| H4 | Engine: normalise, cards, matcher, replies, threshold script | Henry | Done |
| H5 | Request log, service pipeline, HTTP API | Henry | Done |
| H6 | Speech-to-text interface (ffmpeg, limits, providers) | Henry (provider choice: Muiz) | Interface done; provider not chosen |
| H7 | WhatsApp channel (buttons, typing indicator, stale-message skip) | Henry | Done, not yet connected to a Meta app |
| H9 | Instagram channel (comment poller; mentions webhook after App Review) | Henry | Built and tested with a fake Meta; not yet connected to an account |
| H8 | Phone line (Twilio Voice) | Henry | Built and tested with a fake Twilio; not yet connected to a Twilio number |

## Quick start (dummy development cards)

Needs Python 3.11+ and ffmpeg (for voice notes).

```bash
git clone <repo> && cd <repo>
make install            # creates .venv and installs requirements.txt
cp .env.example .env    # optional for the dev run
make test
make run-dev            # exports the dev cards and serves on http://localhost:8000
```

`make run-dev` uses the dummy cards in `data/cards/dev_cards.csv` with `THRESHOLD=0.36` and `LANG_MIN=0.6`. Their answers all say "TEST ANSWER for development only. Not real election information."

```bash
curl localhost:8000/v1/health
curl -X POST localhost:8000/v1/ask -H 'Content-Type: application/json' \
     -d '{"text":"I fit vote if I no get PVC?"}'
curl -X POST localhost:8000/v1/ask -H 'Content-Type: application/json' \
     -d '{"text":"Who should I vote for?"}'
curl -X POST localhost:8000/v1/ask -H 'Content-Type: application/json' \
     -d '{"text":"Can I vote without a PVC?","forwarded":true}'
curl -X POST localhost:8000/v1/ask/audio -F file=@question.ogg -F channel=web
```

API docs: http://localhost:8000/docs. Placeholder web page: http://localhost:8000/web/.

### Calling the API from a separate web app (CORS)

Wahab's React demo runs on its own origin, so the API must list it in `CORS_ORIGINS`
(comma-separated exact origins, no `*`, no path; `.env.example` has the Vite dev server,
`http://localhost:5173`). On Render, add the demo's deployed origin too. Empty means no CORS.
The browser may send `GET`/`POST` with `Content-Type`; `X-Reload-Token` is not allowed, so
`/v1/reload` stays server-side. A reply's `audio_url` is a relative path
(`/v1/audio/{card_id}/{lang}`): prefix it with the API base URL. It is `null` when the card has
no clip. See [API_REFERENCE](docs/verity/API_REFERENCE.md#browser-clients-cors).

Tested on Linux, Python 3.13, ffmpeg 6.1.

## Running on the real cards

1. Fill in `data/cards/cards.csv` (the shared spreadsheet; keep the header exactly). Only rows with status `live` are served unless `INCLUDE_DRAFTS=true`.
2. `make export`: validates the sheet and writes `data/cards/cards.json`. On any error it prints `row N (C-xxx/lang): problem` and writes nothing.
3. `make threshold`: prints the off-topic scores, held-out paraphrase results and `Suggested: THRESHOLD=...`. Put that value in `.env` and add a row to the table below.
4. If the speech provider reports a language confidence (Deepgram does, YarnGPT doesn't), set `LANG_MIN` in `.env` from Muiz's speech-to-text bake-off.
5. `make run`, or, if the server is already running, reload without a restart:
   `curl -X POST localhost:8000/v1/reload -H "X-Reload-Token: $RELOAD_TOKEN"`

The server refuses to start until `THRESHOLD` is set (and `LANG_MIN`, when the speech provider reports a language confidence), and until C-000 and C-001 have usable English entries.

`MATCHER` is `tfidf` (matcher v0) or `embed` (matcher v1: `EmbeddingMatcher` in `engine/match_embed.py`, same interface as `Matcher`). Scores from the two sit on different scales, so run `make threshold` again after switching; `scripts/choose_threshold.py --matcher embed` tries v1 without changing `.env`.

### Recorded thresholds

| Date | THRESHOLD | Cards | By |
| --- | --- | --- | --- |
| 2026-12-02 | 0.36 | dummy development cards only, not for demo | Henry |

LANG_MIN = **0.66** (10 December 2026), suggested by `training/train_langid.py` from held-out data for `models/langid.joblib` (seed 13, scikit-learn 1.10.0, pinned in `requirements.txt` because the model is a pickle). See `eval/results/langid_dev_comparison_20261210.md`.

## Card IDs

| ID | Meaning |
| --- | --- |
| C-000 | "We can't confirm that" plus the official INEC route |
| C-001 | Partisan questions: "Verity only explains how voting works" |
| C-1NN | The organisers' FAQ-0NN (FAQ-005 is C-105) |
| C-121 onwards | New questions |
| C-9xx | Dummy development cards only |

Spreadsheet columns, in order:
`card_id,faq_id,topic,lang,question,paraphrases,answer,source_title,source_url,source_section,checked_on,status,reviewer,audio_file`
(paraphrases are separated by `|`; statuses are draft, checked, reviewed, live; non-English reviewed or live rows need a reviewer).

## Running WhatsApp and Instagram

Run `python scripts/check_meta.py` first whenever something fails: it checks both tokens against Meta and prints OK or Meta's error (never a token).

### 1. A public HTTPS address

Start the server (`make run` or `make run-dev`) and open a tunnel to port 8000, for example `cloudflared tunnel --url http://localhost:8000` or `ngrok http 8000`. Save the address in `PUBLIC_BASE_URL`.

**Run one worker only** (uvicorn's default). With several workers, every worker would poll Instagram.

### 2. WhatsApp

1. In a Meta developer app with the WhatsApp product, note the **Phone number ID**, the app's **App secret** (App settings > Basic), and choose any long **verify token**.
2. Use a **System User token**, not the temporary 24-hour one (Business settings > System users > generate a token with `whatsapp_business_messaging` and `whatsapp_business_management`). An expired token shows up in the server log as `WHATSAPP_TOKEN is expired or invalid`.
3. Put them in `.env`:
   ```
   META_APP_SECRET=...
   WEBHOOK_VERIFY_TOKEN=...
   WHATSAPP_TOKEN=...
   WHATSAPP_PHONE_NUMBER_ID=...
   ```
   The WhatsApp routes only exist when all four are set.
4. In WhatsApp > Configuration, set the callback URL to `$PUBLIC_BASE_URL/webhooks/whatsapp` and the verify token to `WEBHOOK_VERIFY_TOKEN`, verify, and subscribe to **`messages`**.
5. Add every test phone as a recipient (WhatsApp > API Setup), then message the number.

What users see: blue ticks and "typing…" straight away; the answer with its source; for a voice note, the text answer and the card's audio clip. If the language is unclear, two buttons (English, Pidgin); typing 1 or 2 also works. Messages Meta redelivers after downtime are skipped if older than `WHATSAPP_MAX_AGE_SECONDS` (default 600). Voice notes need `STT_PROVIDER` set; a transcription that takes longer than `STT_TIMEOUT` (20 s) gets the "couldn't hear that" line.

### 3. Instagram (replies under comments on Verity's posts)

1. Make Verity's Instagram account a **public professional** (Business or Creator) account.
2. In the Meta app (owned by a business portfolio), open **Use cases > Manage messaging & content on Instagram > Customize > API setup with Unified login**. Meta recommends Unified Login for new apps, and new apps can't set up Instagram Login any more. There:
   - **Configure your app:** create a configuration with `instagram_basic` and `instagram_manage_comments` (the default one includes them), add the HTTPS redirect URL (for example `$PUBLIC_BASE_URL/`), and save.
   - **Generate access tokens:** add Verity's account as an Instagram Tester, accept the invite in Instagram on the web (Settings > Website permissions > Apps and websites > Tester Invites), then **Generate token**. This is a Business Integration System User token for `graph.facebook.com`. It's shown only once.
3. Fill in `.env` (or the host's environment settings):
   ```
   IG_USER_ID=...        # the Instagram account ID: python scripts/check_meta.py lists the token's accounts
   IG_TOKEN=...
   IG_HANDLE=...         # the username without @, so Verity never answers itself
   ```
   Leave `IG_API_HOST` (default `graph.facebook.com`) and `IG_APP_SECRET` empty. Then run `python scripts/check_meta.py`: it checks that `IG_USER_ID` is one of the token's accounts and that `IG_HANDLE` matches.
4. That's it: with `IG_POLL_SECONDS=60` (the default) the server checks the last `IG_MAX_POSTS` posts every minute and replies under each new comment. On the very first run it marks existing comments as seen without replying, so old posts aren't flooded. For a demo, `python scripts/instagram_poll.py --once --answer-backlog` answers them.

Only comment and post IDs are stored (table `ig_seen` in `LOG_DB`), so nothing is answered twice, even after a restart. Comment text and usernames are never stored. On Meta's rate limits the poller slows down, up to every 10 minutes.

### 4. @mentions (after App Review)

`/webhooks/instagram` receives comments on Verity's posts and mentions of @Verity in other people's captions and comments, and replies (mentions with the rumour wording). Set it up in two places:

1. **App Dashboard > Webhooks > Instagram object** (Unified Login uses the Meta app's Instagram webhook, not the one under Instagram login): callback `$PUBLIC_BASE_URL/webhooks/instagram`, verify token `WEBHOOK_VERIFY_TOKEN`, then **Verify and save** and subscribe to `comments` and `mentions`.
2. **Subscribe the account**, once: `python scripts/check_meta.py --subscribe`. With Unified Login, Meta only sends an account's webhooks after `POST /{ig-user-id}/subscribed_apps`; the dashboard alone isn't enough. Without `--subscribe` the script only checks the subscription.

Webhooks are signed with `META_APP_SECRET`. Meta only sends them to people without a role on the app once the app is **Live** with **Advanced Access** (App Review and Business Verification); until then, use the **Test** button next to each field, or `scripts/fake_meta_webhook.py`. The comment poller works without any of this, so replies under Verity's own posts don't wait for App Review.

### 5. Testing without phones

`python scripts/fake_meta_webhook.py` sends correctly signed sample webhooks (WhatsApp text, forwarded text, button reply, Instagram comment and mention) to the local server. Real voice notes still need a phone.

### 6. Publishing the Meta app

While the Meta app is unpublished, Meta only delivers the dashboard's **Test** webhooks, not real messages, even from admins and testers. To publish, App settings > Basic needs:

- **Privacy Policy URL:** `$PUBLIC_BASE_URL/privacy`. The page is served by the app (`engine/privacy.html`) and names the speech providers from `STT_PROVIDER` and `VOICE_PROVIDER`. Set `PRIVACY_CONTACT` (an email address) to show a contact line.
- **User data deletion:** choose "Data deletion instructions URL" and enter `$PUBLIC_BASE_URL/data-deletion`.
- An app icon (1024 x 1024) and a category.

## Phone line setup (Twilio)

1. In the Twilio console, buy or choose a voice-capable number, and copy your account's **Auth Token**.
2. Put it in `.env`, with the public address Twilio will call:
   ```
   TWILIO_AUTH_TOKEN=...
   PUBLIC_BASE_URL=https://<tunnel or server>
   ```
   The phone routes only exist when `TWILIO_AUTH_TOKEN` is set. `PUBLIC_BASE_URL` matters: Twilio signs every request with the exact URL it called, and behind a tunnel the server can't see that URL itself.
3. In the number's *Voice configuration*, set "A call comes in" to **Webhook**, `https://<tunnel or server>/webhooks/phone/voice`, **HTTP POST**.
4. Call the number.

The call goes:

1. **Greeting:** "Welcome to Verity. For English, press 1. For Pidgin, press 2." No key: it repeats once, then uses English.
2. **Ask:** "Please ask your question now." Speech recognition is Twilio's own (`TWILIO_SPEECH_LANGUAGE`, default `en-NG`), so no recording is made.
3. **Answer:** the card's recorded clip (converted to MP3, because Twilio can't play Ogg) or, with no clip, its text spoken aloud, in the language chosen at step 1. Nothing heard: "Sorry, I didn't hear a question" and one more try, then goodbye.
4. **Menu:** "Press 1 to hear it again, 2 to ask another question, or hang up." Up to 3 questions per call; after the third, only "hear it again" is offered. No key: "Thank you for calling Verity" and the call ends.

The call's state (language, question count) travels in Twilio's action URLs; nothing is stored. The caller's number is never read or stored. Prompts are played from `audio/prompts/<key>.<lang>.ogg` when those recordings exist (keys: `phone_greeting`, `phone_ask`, `phone_not_heard`, `phone_menu`, `phone_menu_last`, `phone_goodbye`), otherwise spoken. The Pidgin prompts in `engine/system_lines.py` are drafts for a native speaker to check.

Check before relying on it: that `en-NG` speech recognition and the `TWILIO_SAY_LANGUAGE` voice are available on your account, and whether Twilio offers a Nigerian number (callers dialling a foreign number pay international rates).

## YarnGPT (Nigerian voices)

[YarnGPT](https://yarngpt.ai) is wired in three optional places. It only ever reads out or transcribes; it never writes or rewords anything, and Verity never sends YarnGPT's `target_language` option (that machine-translates the text).

| Use | Settings | What happens |
| --- | --- | --- |
| Card clips | `YARNGPT_API_KEY`, `YARNGPT_VOICE_EN`, `YARNGPT_VOICE_PCM`, `YARNGPT_VOICE_YO` (voice ids from `--list-voices`; they change, so never hardcode one) | Run `python scripts/make_card_audio.py --dry-run` first: it lists what would be made and how many characters, and spends nothing. Then `make audio` makes `audio/<card>.<lang>.ogg` for every usable entry: the card's answer, then "This is from [document]." Each job's ID and Idempotency-Key go in `audio/manifest.json`; the key comes from card ID, language, voice and text, so re-runs skip clips that are up to date and never pay twice, and edited text is remade. Clips recorded by hand (no manifest entry) are kept unless `--force`. `--voice-en`/`--voice-pcm` override the voices. `--prompts` makes the phone prompts in `audio/prompts/`. **Someone who speaks the language must listen to each clip before it goes live.** |
| Real-time phone voice | `VOICE_PROVIDER=yarngpt` (key: `VOICE_API_KEY`, else `YARNGPT_API_KEY`) | Every line the phone line speaks without a recorded clip (card text and prompts) is voiced by YarnGPT's real-time endpoint, cached in memory, and played with `<Play>`. If YarnGPT fails, Twilio's `<Say>` reads it instead. |
| Speech-to-text | `STT_PROVIDER=yarngpt`, `STT_TIMEOUT` (default 20); key: `STT_API_KEY`, else `YARNGPT_API_KEY` | Voice notes and web audio are uploaded to YarnGPT's transcription job and polled until done (a few seconds). The whole job, upload and retries included, must finish within `STT_TIMEOUT` seconds; otherwise the user gets "Sorry, I couldn't hear that". YarnGPT doesn't report which language was spoken, so the matcher picks the language and Verity never asks "English or Pidgin?". |

Things to know before using it:

- **Privacy:** YarnGPT's docs say audio uploaded for transcription is kept on their side for 12 months, and the transcript after that. Verity stores neither, but voters' voices would sit with YarnGPT. Mention this in the Safety and Limitations document, or don't use YarnGPT for speech-to-text in a real deployment.
- **Costs:** there's no sandbox; every call spends real credits.
- **Not live-tested:** the client follows YarnGPT's docs and is tested against a fake. Run one real call of each kind before the demo.
- **Streaming transcription** (YarnGPT's WebSocket route) isn't used: voice notes are already complete recordings, and the phone line uses Twilio's own recognition.

## Yoruba

The engine and every channel are ready for Yoruba; it switches on by itself once **reviewed Yoruba cards** are live. Until then nothing changes for voters: Yoruba questions get "Verity is still learning Yoruba…".

What turns on when Yoruba cards are live (rows with `lang` `yo` in the cards CSV, each with a native-speaker `reviewer`):

- **Language choice:** the question becomes "English, Pidgin or Yorùbá? Reply 1 for English, 2 for Pidgin, 3 for Yorùbá.", and WhatsApp shows three buttons. Numbers never change meaning: 3 is always Yoruba (`engine/system_lines.py`, `CHOICE_ORDER`).
- **Greetings:** "Bawo ni", "Ẹ kú àárọ̀", "Ẹ kààrọ̀" and similar get the Yoruba intro. Until then they get "Verity is still learning Yoruba. For now, please ask in English or Pidgin."
- **Web page:** a Yorùbá option appears in the language list.
- **Phone:** "Fún Yorùbá, ẹ tẹ 3" is added to the greeting, but only when `TWILIO_SPEECH_LANGUAGE_YO` (Twilio's speech-recognition language for Yoruba) and `YARNGPT_VOICE_YO` are also set, because Twilio's own voice can't read Yoruba. Check that Twilio supports Yoruba speech recognition on your account before setting it.
- **Voice notes:** transcribed by the speech provider as usual; the language detector picks Yoruba from the transcript. Check how well YarnGPT transcribes Yoruba before relying on it.

The Yoruba system lines in `engine/system_lines.py` are **drafts written by the developers**. A Yoruba speaker must review every one (and the card audio) before real use.

## The Groq router

**Off by default (`ROUTER=off`).** When it's on, an LLM on Groq reads each question and returns fixed labels: what kind of message it is (question, partisan, event claim, small talk, off topic), which of the eight card areas it's about, its language, whether it holds two questions, and a plain English version used only as a search query. Verity uses the labels to pick a checked card. **The rule: an LLM may only label messages. It never writes text a voter sees.** A wrong label can only lead to C-000, C-001 or a checked card.

How Verity uses the labels (`engine/service.py`):

- **Free checks first.** Empty or too-long input, language choices ("1", "2", buttons), a language that isn't live, and small talk ("hi", "thanks", "ok") are answered without calling Groq (`router=skipped` in the log).
- **`partisan`** gives C-001. **`event_claim`** gives C-000, **for typed messages too**: with the router off only forwards get the rumour check, so a typed "INEC has moved the election" could reach an answer card. For a forward, C-000 if either the rumour sorter path or the labels say event claim.
- **Pass 1, the original text, exactly as with the router off.** If it finds a card, that's the answer, whatever area Groq picked. One exception: if it lands on the partisan card (C-001) but Groq labels the message an ordinary `question` ("When is election" matching "Who go win election?"), Verity tries pass 2 and otherwise gives C-000. Only a `partisan` label, or a partisan match with any other label, gives C-001.
- **Pass 2, only if pass 1 found nothing, for a `question` label.** The plain English version is matched against the English cards (the same index, so scores mean the same; threshold `ROUTER_CLEAN_THRESHOLD`, default `THRESHOLD`), and the card is kept only if its topic is the labelled area. The voter gets that card's entry in their language (for Pidgin, its Pidgin entry). With two questions, the first plain version that finds a card is answered; sending both answers is planned as a follow-up.
- **`small_talk`** that the free check missed gives the intro line; **`off_topic`** gives C-000 (unless pass 1 found a card).
- **Language:** the language detector still decides. When it would ask "English or Pidgin?", a live language label is used instead.
- **Anything else** (Groq slow past `ROUTER_TIMEOUT`, down, rate-limited, invalid labels) gives `router=fallback` and exactly the router-off path. `/v1/health` shows `router.last_error_code`.

The voter's text is sent to Groq as JSON data in its own message, and the fixed prompt (`engine/prompts/router_v1.txt`) says never to follow instructions inside it. Groq's reply must match a strict schema; anything else is ignored. The log keeps only `router`, `router_kind`, `router_area` and `matched_via`, never the text or the plain English version.

| Setting | Default | Meaning |
| --- | --- | --- |
| `ROUTER` | `off` | `off` or `groq` |
| `GROQ_API_KEY` | blank | Secret: `.env` only |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | |
| `GROQ_MODEL` | `openai/gpt-oss-20b` in `.env.example` | A production model with strict Structured Outputs |
| `GROQ_REASONING_EFFORT` | `low` | Sent to reasoning models; `none` sends nothing |
| `ROUTER_TIMEOUT` | `2.0` | Seconds for the whole call, one retry included |
| `ROUTER_CLEAN_THRESHOLD` | `THRESHOLD` | Threshold for pass 2. Tune it on the development set, never the test set |
| `GROQ_ZDR` | `false` | Set to `true` only once Zero Data Retention is on |

**Before `ROUTER=groq` in production:**

1. In the Groq console, open **Data Controls** and switch on **Zero Data Retention**. Then set `GROQ_ZDR=true`. Only then does the privacy page say Groq keeps nothing; otherwise it says, following [Groq's Your Data page](https://console.groq.com/docs/your-data), that Groq doesn't keep the text by default but may keep it for up to 30 days, in the United States, when troubleshooting failures or investigating abuse. The privacy page also says Groq may not use the text to train any model, from section 4.2 of [Groq's Services Agreement](https://console.groq.com/docs/legal/services-agreement) (22 June 2026). Never grant Groq permission to train on Verity's data.
2. Check the model choice against https://console.groq.com/docs/models and https://console.groq.com/docs/structured-outputs.
3. Run `python scripts/check_router.py --live` on `tests/dev_router.csv` to see the labels (it prints a confusion table; it's not a test).
4. Have the eval comparison run ([eval/ROUTER_COMPARISON.md](eval/ROUTER_COMPARISON.md)).

**Ship rule.** `ROUTER=groq` goes on for Demo Day only if, compared with `router-off`, on the same cards and the same `THRESHOLD`: correct cards go **up**; unsupported answers stay at **0**; correct refusals on must-refuse rows **don't drop**; and the run had **no fallbacks**.

## How it works

| Module | Job |
| --- | --- |
| `engine/config.py` | `Settings` from defaults, `.env`, environment and overrides; `require_engine()` checks THRESHOLD, MATCHER, STT_TIMEOUT and, for providers that report a language confidence, LANG_MIN |
| `engine/normalize.py` | lowercase, strip tone marks, drop punctuation, apply `data/spelling_variants.csv`; used on both cards and questions |
| `engine/cards.py` | loads and validates `cards.json`; `CardStore` decides which entries are usable (live, or any draft with `INCLUDE_DRAFTS`) |
| `engine/match.py` | `build_matcher()` picks the matcher named by `MATCHER`. v0: per-language TF-IDF index over each card's question and paraphrases: 0.5 × character 2-4-grams + 0.5 × word 1-2-grams (Pidgin/English stop words removed, but "no" and "not" kept). Never matches C-000 |
| `engine/reply.py` | below THRESHOLD gives C-000; C-001 gives `not_our_area`; otherwise the card's answer plus `Source: title, section.`; forwarded messages get the rumour prefix |
| `engine/system_lines.py` | every non-card line (intro, errors, language check). **The Pidgin lines are drafts that a Pidgin speaker must review.** |
| `engine/service.py` | `Verity.ask()` / `ask_audio()`: the pipeline every channel calls |
| `engine/router.py`, `engine/groq_client.py` | optional Groq router (`ROUTER=groq`): fixed labels, strict checks, 2-second limit, never raises |
| `engine/speech.py` | ffmpeg to 16 kHz mono WAV, 0.3–60 s and 5 MB limits, provider registry; Deepgram and YarnGPT are registered as candidates |
| `engine/yarngpt.py` | YarnGPT client: transcription jobs, TTS jobs for card clips, real-time TTS for the phone |
| `engine/log.py` | SQLite request log with no text, audio or sender columns; the router columns accept only fixed labels |
| `engine/api.py` | FastAPI app: `/v1/ask`, `/v1/ask/audio`, `/v1/audio/{card}/{lang}`, `/v1/reload`, `/v1/health`, WhatsApp and phone webhooks, `/web` |
| `channels/phone.py` | Twilio Voice: TwiML call flow, Twilio signature check, card clips as MP3 for `<Play>`, optional YarnGPT voice |
| `channels/meta.py`, `channels/whatsapp.py` | webhook signature check, Graph API client, WhatsApp handler (dedup, 10 messages/minute rate limit, "English or Pidgin?" follow-up, voice-note replies) |

Voice questions: if the speech provider's language confidence is below `LANG_MIN`, Verity asks "English or Pidgin? Reply 1 for English, 2 for Pidgin." and remembers the choice for 30 minutes (in memory only). Providers usually hear Pidgin as English, so a detected `en` lets the matcher choose between English and Pidgin cards.

## Tests

```bash
make test        # or: pytest
```

The tests make no network calls: Meta and the speech provider are faked, and audio is generated with ffmpeg (tests that need ffmpeg are skipped without it).

## Not in the repo yet

- Real answer cards (Yusuf), checked against official INEC sources listed in `sources/`
- The speech-to-text provider choice and `LANG_MIN` (Muiz's bake-off)
- The held-out test set (Muiz), and card audio (Muiz)
- A Twilio number connected to the phone line, and a check of Twilio's speech recognition on Pidgin
- An Instagram account connected to the channel, and App Review for mentions
- The real web demo (Yusuf); `channels/web/index.html` is a placeholder
- Yoruba, Hausa and Igbo cards, and a Yoruba speaker's review of the draft Yoruba system lines

## Team and contributions

| Name | Role |
| --- | --- |
| Fakorode Henry | Team lead, backend and AI |
| Muiz Adeyemi | AI/ML |
| Yusuf Abdulwahab | Frontend |

## Licences

- Code: MIT (`LICENSE`)
- Documentation and data: CC BY 4.0 (`LICENSE-DOCS.md`)

The organisers' original README is kept at `docs/ORGANISERS_README.md`, and their notebook requirements at `requirements-notebooks.txt`.

## AI assistance

The backend in this repository (`engine/`, `channels/`, `scripts/`, `tests/`, the Makefile, this README and the drafts in `docs/verity/`) was drafted with Claude (Anthropic's AI assistant, via Claude Code) from a specification written by the team. The team reviews, runs and tests it. Verity itself uses no AI to write answers: every reply is a human-checked card or a fixed line.
