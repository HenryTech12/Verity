# Safety, Privacy and Limitations Statement: Verity

## 1. Compliance with hackathon rules

- [x] **No live or institutional system accessed or tested.** Verity never calls or scrapes INEC
  portals (voter verification, polling unit locator, IReV). Card answers come from
  published documents, downloaded and listed in `sources/`. The INEC news fetcher
  (`scripts/fetch_inec_news.py`) is **off** until the organisers confirm in writing that an
  automated read of INEC's public news pages is acceptable.
- [x] **Only synthetic, public or authorised data.** Cards are written by the team from public
  official documents; the organisers' synthetic FAQ provides the question list; test
  questions are written by the team. No real voters' messages are collected.
- [x] **Nonpartisan.** No candidate or party names in any card; partisan questions get card
  C-001 ("Verity only explains how voting works"). A fixed pattern check (`engine/partisan.py`)
  sends typed questions about who to vote for, who will win or which party is best to C-001
  before matching, and never sends them to the router. No persuasion, targeting or profiling.
- [x] **Human oversight.** Every answer is written and checked by people before it can be
  served; Verity decides nothing about any person.

## 2. Risk register

| Risk | Who could be harmed | Likelihood | Impact | Mitigation | Residual |
|---|---|---|---|---|---|
| **Wrong card** (answer to a different question) | A voter acting on an answer that doesn't fit their situation | Medium | Medium–High | Conservative refusal threshold set from data; distinct paraphrases; held-out evaluation; every answer shows its source | Low–Medium |
| **Outdated card** (rule or date changed) | Voters relying on old guidance | Medium | High | `checked_on` per card; recheck against sources before each cycle; reload without restart | Medium |
| **Over-refusal** (valid question refused) | Voters who then have to look elsewhere | Medium | Low | Refusal points to the official INEC route; refusal rate monitored | Low |
| **Bias against a language or accent** | Pidgin speakers, Yoruba/Hausa/Igbo speakers, strong accents | High (speech) | Medium | Separate Pidgin index; "English or Pidgin?" check; voice and text both available; per-language evaluation | Medium: no reviewed Yoruba, Hausa or Igbo cards yet |
| **Privacy breach** | Voters whose number or voice is exposed | Low (our side) | High | Verity stores no text, transcripts, audio, phone numbers or IDs; log has no such columns; secrets only in `.env` | Third-party retention (see §3) |
| **Picture misread or mismatched** (a screenshot's text read wrongly, or matched to the wrong INEC statement) | Voters who forward a picture | Medium | Medium | Verity never judges a picture; it only quotes INEC or a named fact-checker, with the link. Each part of the text must pass the claim matcher's coverage check and the strict `FACTCHECK_THRESHOLD`; otherwise "we can't confirm this yet". Unsure text boxes are dropped. Photos without words (deepfakes) are not checked at all | Low |
| **Misuse by bad actors** (screenshot out of context, fake "Verity" accounts) | The public | Medium | Medium | Every answer includes its source; official channels to be listed publicly | Medium |
| **Adversarial manipulation** (spam, forged webhooks, prompt-style tricks) | Service availability, costs | Medium | Low–Medium | Webhook signatures checked (Meta HMAC, Twilio signature); 10 messages/minute per WhatsApp sender; duplicate messages dropped; the LLM's output is limited to fixed labels; anything else is ignored and today's path is used; the voter's text is sent as data, never as instructions | Low |
| **Over-reliance** (treating Verity as INEC) | Voters | Medium | Medium | Footer and replies say answers come from INEC sources; refusals point to INEC; "not approved for operational use" | Medium |
| **Groq slow or down** (ROUTER=groq) | Voters waiting for a reply | Medium | Low | 2-second limit for the whole call, retries included; any failure or invalid label gives exactly the reply the router-off path gives; `/v1/health` shows the last error code; the log counts fallbacks | Low |
| **Wrong router label** (ROUTER=groq) | Voters refused a question Verity could answer | Medium | Low | A label can only lead to C-000, C-001 or a checked card: the original text is matched first, so a wrong area never blocks today's answer; ships only if the eval comparison shows more correct cards and no drop in correct refusals | Low |
| **Wrong fact-check match** (a published check of a different claim) | A voter who believes a rumour was checked when it wasn't | Low–Medium | High | Separate, strict `FACTCHECK_THRESHOLD` (unset means no claim card is used); at least 75% of the message's content words must appear in the card; frozen test set (`eval/factcheck_test.csv`) with a target of **0** wrong cards | Low |
| **Stale fact-check or statement** | Voters given an old check for a changed situation | Medium | Medium | Every reply shows the publisher's or INEC's date; cards have `expires_on` and stop being used after it; `/v1/health` lists cards expiring within 14 days; daily review during elections | Low–Medium |
| **An old INEC statement used for a new rumour** | Voters, INEC | Low–Medium | Medium | Every statement reply starts "INEC said on {date}"; statement cards expire; the matcher requires the rumour's content words to appear in the card | Low–Medium |
| **A fact-checker's own error** | Voters | Low | Medium | Only IFCN-verified publishers; Verity shows their verdict, date and link, never its own; they own corrections, and the team updates or retires the card | Low |
| **Rumours with no check yet** | Voters looking for an answer | High | Low | C-002 "We can't confirm this yet" with INEC's official contacts (or C-000); never a guess | Low |
| **Automated reading of INEC's website** (hackathon rule 2) | The team (disqualification) | Low | High | `fetch_inec_news.py` stays off until the organisers confirm in writing; it reads only public news pages, obeys robots.txt, is rate-limited and never touches voter, results or login systems | Low |
| **Wrong pronunciation in generated audio** | Listeners, especially in Pidgin | Medium | Medium | Clips are listened to before use; text is always sent alongside on WhatsApp | Low–Medium |

## 3. Privacy and data protection

Assessed against Nigeria's Data Protection Act 2023 (NDPA).

**What Verity itself stores:** a request log with time (UTC), channel, language, card ID,
match score, whether it refused, latency and an error code. `RequestLog.log_request` has
no parameter for text, transcripts, audio or sender IDs, so personal data can't be logged
by mistake. Audio is processed in memory and dropped after transcription. A sender's ID
is held in memory only, for at most 30 minutes (the 10-per-minute rate limit, a pending
voice question for 10 minutes, and an "English or Pidgin" choice for 30 minutes), and
never written anywhere. WhatsApp message IDs are kept in memory for 1 hour to drop
duplicates. Phone callers' numbers are never read.

**What third parties process** (under their own terms, not controlled by us):

| Service | What it receives | Notes |
|---|---|---|
| Meta (WhatsApp Cloud API) | Messages, voice notes, pictures, phone numbers | Inherent to using WhatsApp |
| Twilio (phone line) | The call audio and caller's number; Twilio's speech recognition produces the transcript | No recording is requested by Verity. Twilio's retention of call logs and speech results hasn't been checked yet; check it before real use. |
| Speech-to-text provider | The voice note audio | **YarnGPT's documentation says uploaded transcription audio is kept for 12 months and the transcript after that.** No provider has been chosen yet (no bake-off). On 13 December 2026 the live voice-note endpoint returned "couldn't hear that" even for clear speech, so voice notes aren't working until the provider account is fixed. |
| YarnGPT text-to-speech | Card text only (no personal data) | |
| Groq (only when `ROUTER=groq`) | The text of typed messages and of voice-note and call transcripts, to label them, with emails, phone numbers, other numbers of 7+ digits and ID-like codes (VINs) replaced by placeholders first (`engine/redact.py`) | Groq's [Your Data page](https://console.groq.com/docs/your-data) (read 2026-12-09): inference data isn't retained by default; inputs and outputs may be logged for up to 30 days (longer if legally required) when troubleshooting failures or investigating abuse; Zero Data Retention (Data Controls) stops that. Retained data is stored in Google Cloud in the **United States** (Groq cites standard contractual clauses). The docs don't say where requests are processed (reread 2026-12-10; there is no regions page). Sending text to Groq is a cross-border transfer under the NDPA 2023; the privacy page says so, and it must be covered in the NDPA assessment. Groq's [Services Agreement](https://console.groq.com/docs/legal/services-agreement) (22 June 2026), §4.2: Groq may not use inputs or outputs to train or fine-tune any model unless the customer allows it (Verity doesn't). Its [Data Processing Addendum](https://console.groq.com/docs/legal/customer-data-processing-addendum), §2.3: personal data is processed only to provide the service, on instructions or as the law requires, and isn't sold or shared. Switch ZDR on and set `GROQ_ZDR=true` before production use; the Your Data page (2026-12-10) says "All customers may enable Zero Data Retention". |

**Lawful basis and consent:** not yet reviewed by a lawyer. Likely basis: the user
starts the conversation to get public information. Before real use, a short notice at
first contact should say that messages pass through Meta/Twilio and the speech provider,
and that Verity stores nothing about the user.

**Minimisation:** no accounts, no profiles, no personal data fields. **Retention:** request
log only. In the prototype it sits on Render's temporary disk and is wiped at every deploy or restart; for real use, at most 90 days, then deleted. **Access control:** the
`/v1/reload` endpoint needs a secret token; API keys live only in `.env` (never in the
repository).

## 4. Known limitations

- Only answers questions that have a card. Anything else gets "we can't confirm that".
- Claim cards cover only rumours that INEC or a verified fact-checker has already addressed;
  coverage of Pidgin rumours is thin. Everything else gets C-002 or C-000.
- Fact-check replies quote the publisher's own rating word (for example "False"), in quotes
  and attributed. Verity's own lines never use verdict words.
- Typed claims about events: with the router off, only forwards go through the rumour
  check, so a typed claim ("INEC has moved the election") can reach an answer card if it
  shares words with one. With `ROUTER=groq`, an `event_claim` label gives C-000 for typed
  messages too.
- No personal lookups: Verity can't check registration status or find someone's polling unit.
- Chat answers are live in English, Pidgin and Yoruba; the phone line in English and Pidgin only.
  Hausa and Igbo aren't supported yet.
- Matching is lexical (TF-IDF): a question worded very differently from every paraphrase
  may be refused, and two cards with similar wording can be confused.
- Speech recognition for Pidgin and Nigerian languages is weaker than for standard English.
  Word error rates haven't been measured yet.
- The phone line responds turn by turn (a short pause after the caller stops speaking);
  it does not stream.
- WhatsApp test numbers and tokens expire; the prototype runs on test credentials.
- The Pidgin and Yoruba system lines were drafted by the team and checked by one team member,
  without wording changes; no second speaker has checked them.
- Evaluation (10 December 2026, router off): 0 wrong cards in English and 3 of 80 in Pidgin;
  1 of 42 off-topic or partisan questions got an answer card. The test set is small (80 questions
  per language, 42 to refuse), synthetic and typed only, so the 95% intervals are wide
  (for example 39–61% correct in English). No spoken or real-voter test has been run.

## 5. Conditions for further testing

Before any use with real voters:

1. **INEC review and sign-off** of every card and of the "official INEC route" in C-000.
2. **Native-speaker review** of every Pidgin (and later Yoruba, Hausa, Igbo) card, system line and audio clip.
3. **Legal review** of data protection (NDPA 2023), the privacy notice, and third-party processing agreements.
4. **Independent security review** of the deployment (webhook endpoints, secrets, rate limits).
5. **Evaluation at scale:** a held-out test set large enough for per-language results with
   confidence intervals (at least 100 questions per language),
   including real phrasing gathered with consent.
6. **Usability testing** with consenting voters from target groups (low literacy, visual
   impairment, feature-phone users, Pidgin speakers).
7. A plan for keeping cards current, with named owners.

## 6. Statement

"This prototype is not approved for operational electoral deployment."

Signed: Fakorode Henry, for the Verity team, 13 December 2026
