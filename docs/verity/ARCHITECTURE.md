# Architecture and Technical Design: Verity

## 1. Overview

Verity answers voters' "how do I vote?" questions on the phone, WhatsApp and the web by
selecting a human-checked answer card. Every channel calls the same pipeline
(`engine/service.py`).

```mermaid
flowchart LR
  P[Caller on any phone] --> TW[Twilio Voice<br/>speech recognition] --> PH[channels/phone.py]
  W[WhatsApp user] --> META[Meta Cloud API] --> WA[channels/whatsapp.py]
  IGU[Instagram comment or mention] --> IGAPI[Instagram API<br/>poll + webhook] --> IG[channels/instagram.py]
  IG --> S
  B[Web page] --> API[engine/api.py]
  PH --> S[Verity service]
  WA --> S
  API --> S
  WA -. voice note .-> STT[Speech-to-text<br/>Deepgram or YarnGPT]
  WA -. picture .-> OCR[Picture reading<br/>RapidOCR, on this server]
  OCR --> S
  API -. audio .-> STT
  STT --> S
  S --> LID[Language detector<br/>models/langid.joblib]
  S -. forwarded .-> TRI[Rumour sorter<br/>models/rumour_sorter.joblib]
  S --> M[Matcher<br/>TF-IDF, or embed v1]
  M --> C[(cards.json<br/>human-checked)]
  S --> R[Reply: card text + source,<br/>or refusal]
  S --> L[(Request log<br/>no personal data)]
  PH -. card text .-> TTS[YarnGPT voice]
  CSV[cards.csv<br/>shared spreadsheet] -- export + validate --> C
```

## 2. Components

| Component | Responsibility | Tech | Owner |
|---|---|---|---|
| `data/cards/cards.csv` | The answer cards (shared spreadsheet) | CSV | Yusuf |
| `scripts/export_cards.py` | Validate the sheet and write `cards.json` | Python | Henry |
| `engine/normalize.py` | Same text normalisation for cards and questions | Python, unicodedata | Henry |
| `engine/cards.py` | Load cards; decide which entries are usable (live) | Python | Henry |
| `engine/match.py` | Per-language TF-IDF index; best card and score; `MATCHER=embed` plugs in v1 | scikit-learn | Henry (v1: Muiz) |
| `engine/langid.py` | Trained language detector (character n-grams + logistic regression) | scikit-learn, joblib | Henry |
| `engine/triage.py` | Trained rumour sorter for forwarded messages (3 classes) | scikit-learn, joblib | Henry (labels: team) |
| `training/` | Data download and training scripts for both models | Python | Henry |
| `engine/router.py`, `engine/groq_client.py`, `engine/redact.py`, `engine/prompts/router_v1.txt` | Optional Groq router (`ROUTER=groq`, off by default): fixed labels only, never text for voters | httpx | Henry |
| `engine/reply.py` | Threshold, refusal cards, source line, rumour prefix, audio | Python | Henry |
| `engine/system_lines.py` | Every non-card line, in English, Pidgin and Yoruba | Python | Henry (Pidgin and Yoruba review: Abdulwahab Yusuf, 10 December 2026) |
| `engine/service.py` | The pipeline every channel calls | Python | Henry |
| `engine/speech.py` | ffmpeg conversion, limits, speech provider registry | ffmpeg, httpx | Henry; provider choice Muiz |
| `engine/ocr.py` | Picture reading: checks, shrinks, reads lines (RapidOCR) | rapidocr, onnxruntime, Pillow | Henry |
| `engine/yarngpt.py` | YarnGPT transcription and voices | httpx | Henry |
| `engine/log.py` | Request log without personal data | SQLite | Henry |
| `engine/api.py` | HTTP API, webhooks, static web page | FastAPI | Henry |
| `channels/whatsapp.py`, `channels/meta.py` | WhatsApp webhook, dedup, rate limit, replies | FastAPI, httpx | Henry |
| `channels/phone.py` | Twilio call flow (TwiML), signature check, audio | FastAPI | Henry |
| `channels/instagram.py`, `channels/instagram_api.py` | Instagram: comment poller, mentions/comments webhook, ID-only seen store | FastAPI, httpx, SQLite | Henry |
| `channels/web/` | Web demo | HTML/JS | Yusuf |
| `eval/` | Held-out test set and evaluation script | Python | Muiz |
| `audio/` | Card clips | Ogg Opus | Muiz |

## 3. Data flow

1. **Input:** typed text (web, WhatsApp), a voice note (WhatsApp, web), a picture (WhatsApp,
   an Instagram post that tags Verity, web) or speech on a call. A picture's text is read on
   this server (`engine/ocr.py`) and then handled as a forwarded message: each line and each
   run of up to 3 lines is tried against INEC statements and fact-checks, then the whole text
   goes the forwarded way (C-002 or C-000 when nothing matches). Pictures never get the
   language question.
2. **Speech:** voice notes are converted in memory to 16 kHz mono WAV (0.3–60 s, 5 MB max)
   and sent to the speech provider. Calls are transcribed by Twilio.
3. **Language:** chosen by the caller's key press on the phone; otherwise detected by the
   trained detector. Confident (at least `LANG_MIN`) and live: that language. Confident but
   not live (Yoruba, Hausa, Igbo): "Verity is still learning…". Unsure: the language the
   WhatsApp user chose earlier, else "English or Pidgin?", unless no card passes THRESHOLD
   in any language ("Hu", "asdf"): then C-000 straight away, in English. With no model file every live
   language competes and the matcher chooses.
4. **Partisan check:** a typed question matching the fixed patterns in `engine/partisan.py`
   (who or which party to vote for or support, who will win, which candidate is best) gets
   C-001 here, before the router and the matcher. Forwards keep their own path below.
5. **Router (only when `ROUTER=groq`):** after the free checks (input limits, small talk,
   a language that isn't live), Groq is asked once for fixed labels, within 2 seconds, after emails, phone
   numbers, long numbers and ID-like codes are replaced with placeholders (`engine/redact.py`).
   `partisan` gives C-001; `event_claim` gives C-000, typed or forwarded. If the language
   detector is unsure, a live `lang` label replaces the "English or Pidgin?" question. No
   labels (slow, down, invalid) means the steps below run exactly as with the router off.
6. **Match:** normalise, score every card, take the best. **Forwarded messages** also go
   through the rumour sorter: an event claim (or an unsure call, below 0.6) gets C-000; an
   off-topic or partisan message gets C-001 only if the match is C-001, else C-000; a
   process question gets the matched card with the rumour prefix. With no model file,
   every forwarded message is treated as an event claim and gets C-000 (the plan's
   fallback, "treat forwards as event claims"); `/v1/health` shows `models.rumour_sorter`.
   With labels, a forward gets C-000 if either the sorter or the labels call it an event claim.
7. **Decide:** below THRESHOLD gives C-000; C-001 gives the partisan refusal; otherwise the
   card's answer plus "Source: title, section." (with the rumour prefix for forwarded messages).
   With labels and no card from the original text: a `question` label tries its plain
   English version against the English cards (same index, `ROUTER_CLEAN_THRESHOLD`), and
   keeps the card only if it is in the labelled area; the voter gets that card's entry in
   their language. A `small_talk` label gives the intro line.
8. **Output:** text, plus the card's audio clip for voice questions; on the phone, the clip
   or the text spoken by YarnGPT or Twilio. The phone call goes: language key (1 English,
   2 Pidgin) → question → answer → menu (1 hear it again, 2 ask another), up to 3
   questions per call. The call's state travels in Twilio's action URLs; nothing is stored.
9. **Log:** time, channel, language, card ID, score, refused, latency, error code, and the
   router's labels (`router`, `router_kind`, `router_area`, `matched_via`), never text.

**Where personal data appears:** message text, audio, transcripts and sender IDs exist only
in memory during a request (sender IDs up to 30 minutes, for rate limits and the language
question). They are never written to disk or the log. Third parties (Meta, Twilio, the
speech provider) process them under their own terms; see
[SAFETY_AND_LIMITATIONS.md](SAFETY_AND_LIMITATIONS.md).

## 4. Models and logic

- **Matcher:** TF-IDF, 0.5 × character 2–4-gram cosine + 0.5 × word 1–2-gram cosine
  (English/Pidgin filler words removed, "no" and "not" kept). One index per language.
- **No LLM writes text:** nothing a voter sees is generated. The optional Groq router's
  output is limited to fixed labels checked against fixed lists; anything else is ignored.
  The voter's text is sent to it as data, never as instructions.
- **Guardrails:** refusal threshold (C-000); partisan card (C-001); fixed rumour prefix with
  no "false/fake/lie"; 500-character input limit; "one question at a time" hint.
- **Fallbacks:** speech failure gives "Sorry, I couldn't hear that…"; unknown language gives
  "Verity is still learning…"; YarnGPT failure on the phone falls back to Twilio's voice;
  a bad cards file on reload keeps the previous cards live.

## 5. Human oversight points

| Where | Who | What |
|---|---|---|
| Writing each card | Card author | From an official source, with section |
| Checking each card | Second team member | Against the source (`checked`) |
| Non-English cards | Native-speaker reviewer | Named in the sheet (`reviewed`) |
| Card audio | A speaker of the language | Listens before the clip is used |
| Going live | Team lead | Sets `live`, exports, records THRESHOLD, reloads |

If no reviewer is available, the card stays `draft` and is never served; questions about
it get C-000.

## 6. Security and privacy design

- **Authentication:** Meta webhooks are checked with HMAC-SHA256 (`X-Hub-Signature-256`);
  Twilio webhooks with Twilio's HMAC-SHA1 signature (`X-Twilio-Signature`); `/v1/reload`
  needs a secret token. All comparisons are constant-time.
- **Secrets:** only in `.env`, which is gitignored; `.env.example` has blank values.
- **Logging:** no text, audio or sender fields exist in the log table.
- **Encryption in transit:** HTTPS to Meta, Twilio and YarnGPT; the public endpoint must be served over HTTPS (tunnel or host).
- **Dependencies:** pinned minimum versions in `requirements.txt`; no LLM SDKs.

| Threat (STRIDE) | Component | Mitigation | Residual risk |
|---|---|---|---|
| Spoofing: forged webhook | WhatsApp, phone routes | Signature check; 403 otherwise | Low |
| Tampering: edited cards | `cards.csv` | Git history; export validation; review statuses | Low |
| Repudiation | Card changes | Git commits by named authors | Low |
| Information disclosure | Logs, audio | No personal data stored; audio served only for known card IDs | Low |
| Denial of service / cost: message floods | WhatsApp, speech provider | 10 messages/minute per sender; duplicate IDs dropped; 5 MB / 60 s audio limits | Medium: no rate limit on the public `/v1/ask` yet |
| Elevation of privilege | `/v1/reload` | Secret token | Low |

## 7. Deployment and operations

- **Local:** `make install`, `make run-dev` (dummy cards) or `make export && make run`.
- **Needs:** Python 3.11+ and ffmpeg; no database server or GPU. On Render (512 MB instance), the backend used about 125–205 MB of memory with the development cards loaded (Render metrics, 10 December 2026).
- **Public:** one small server or container behind HTTPS, with `PUBLIC_BASE_URL` set.
  The demo runs on Render: the backend as a web service (https://verity-wg3x.onrender.com, deployed
  from `main`) and the web app in `verity-frontend/` as a static site
  (https://verity-web-bje9.onrender.com, `VITE_API_BASE_URL` set to the backend). The backend's
  `CORS_ORIGINS` lists the static site.
- **Monitoring:** `GET /v1/health` (cards live, languages, missing audio); refusal rate and
  latency from the request log.
- **Offline:** none; the phone line is the low-bandwidth option (works on any phone, no data).

## 8. Scalability and sustainability

- Matching is in memory and takes milliseconds; one small server can handle many requests.
- **Cost drivers:** speech-to-text and text-to-speech per use; Twilio per minute; WhatsApp
  per conversation. Card audio is generated once and cached; phone voice lines are cached.
- **Scaling limits:** in-memory rate-limit and language state is per process; several
  servers would need a shared store (without persisting personal data).
- **Handover:** all code MIT, cards CC BY 4.0; cards are a plain spreadsheet that INEC or a
  civil-society partner could maintain.

## 9. Decisions log (ADR)

| Date | Decision | Alternatives | Reason |
|---|---|---|---|
| 2026-12-02 | Pure retrieval of human-checked cards | RAG with an LLM | Zero unsupported answers; no invented rules |
| 2026-12-02 | TF-IDF (characters + words) | Multilingual embeddings | Works offline, fast, explainable, handles Pidgin spellings; embeddings can be compared later |
| 2026-12-02 | No storage of text, audio or sender IDs | Store for analytics | Data minimisation (NDPA 2023) |
| 2026-12-02 | Rumours get official guidance, never "false" | Fact-check verdicts | Avoids amplifying the claim and false certainty |
| 2026-12-08 | Twilio built-in speech recognition on the phone | Record + external STT; streaming | Simplest, no recording created; streaming too risky before the deadline |
| 2026-12-08 | YarnGPT for Nigerian voices; never its translation option | Twilio voice only | More natural for Nigerian listeners; translation would create unreviewed text |
| 2026-12-09 | Optional Groq router: labels only, off by default | LLM-written answers; RAG | Better matching of messy questions without generated text; any failure falls back to retrieval as before; ships only if the eval comparison passes |
| Open | Speech-to-text provider (Deepgram or YarnGPT) | | Not decided: the bake-off hasn't been run. YarnGPT is wired up; on 13 December 2026 the live voice-note endpoint was failing (see Safety and Limitations) |
