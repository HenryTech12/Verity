# Model / System Card: Verity

## Summary

Verity is a voter-information assistant that answers questions about how to vote by
**selecting** a pre-written, human-checked answer card and replying with its exact text
and source. It is a retrieval system, not a generative one.

| | |
| --- | --- |
| System type | Retrieval: TF-IDF matcher (character 2–4-grams + word 1–2-grams) over card questions and paraphrases, with a refusal threshold |
| Pictures | RapidOCR 3.10 (PP-OCRv6 small detection and recognition models, ONNX) on Verity's own server; reads the words only, never judges a picture |
| Speech | Speech-to-text by an external provider (Deepgram or YarnGPT; not decided, since the bake-off hasn't been run); Twilio speech recognition on the phone line; YarnGPT text-to-speech for card audio |
| Version | 0.1.0 (engine), December 2026 |
| Authors | Team Verity: Fakorode Henry (backend), Muiz Adeyemi (AI/ML, evaluation), Yusuf Abdulwahab (cards, frontend) |
| Languages | English, Nigerian Pidgin and Yoruba cards live (18 each; Pidgin first drafted by AI, then speaker-approved); Hausa and Igbo supported by the engine but no reviewed cards yet |
| Channels | Phone call (Twilio), WhatsApp, web; Instagram planned |
| Licence | Code MIT; docs and data CC BY 4.0 |

## Intended use

**Primary users:** Nigerian voters asking practical questions about registration, PVCs,
voting day, accessibility, results announcements, security reporting, observers and
spotting misinformation.

**Intended tasks:** return the official answer to a "how do I…" voting question, with its
source; say "we can't confirm that" and give the official INEC route when no card fits;
refuse partisan questions.

**Out-of-scope uses:**

- declaring or predicting results, or commenting on candidates or parties;
- persuasion, campaigning or microtargeting of any kind;
- checking an individual's registration status or polling unit (Verity never calls live INEC systems);
- deciding anyone's eligibility, or giving legal advice about a specific case;
- fact-checking arbitrary claims: Verity never gives its own verdict. For a rumour it reports
  an INEC statement or a published check by a verified fact-checker, with its date and link,
  or says it can't confirm yet (C-002);
- operational deployment in a real election without the approvals in
  [SAFETY_AND_LIMITATIONS.md](SAFETY_AND_LIMITATIONS.md).

## Training and data

The **answer matcher** is not a trained model: the TF-IDF index is built at start-up from
the answer cards (each card's question plus its paraphrases, per language). See
[DATASHEET.md](DATASHEET.md).

Two small **trained helper models** decide *how* to handle a message; neither writes text:

- **Language detector** (`models/langid.joblib`): character 1–5-gram TF-IDF and logistic
  regression, trained on Eng-PidginEdu (English, Pidgin) and Wikipedia (Yoruba, Hausa, Igbo)
  plus the organisers' FAQ and our cards. FLORES+ is used only to test it, never to train it.
  Details and licences in [DATASHEET.md](DATASHEET.md#datasheet-language-detector-training-data).
- **Rumour sorter** (`models/rumour_sorter.joblib`): see "Uncertainty and abstention".

**Matcher v1 (not switched on).** A sentence-embedding matcher (`engine/match_embed.py`,
`MATCHER=embed`) was built and compared with TF-IDF on development data only (the cards'
own paraphrases held out one at a time, and `tests/dev_offtopic.csv`). On the 267 draft
English cards (10 December 2026; Pidgin cards had no answers yet), embeddings found the
right card more often (top-1: MiniLM-L12 33.0%, e5-small 32.3%, LaBSE 24.3%, TF-IDF 20.2%)
but gave more wrong cards at their thresholds (564–596 vs 417 of 897). Fewer wrong cards is
the rule that matters, they need PyTorch (too large for the demo host), and the low scores
for every matcher mostly reflect overlapping draft cards, so production stays on TF-IDF.
Results: `eval/results/matcher_compare_20261210T131256Z.json`.

- Card set: 20 questions from the organisers' synthetic FAQ (C-101 to C-120) plus new ones
  (C-121 onwards), each in English and Pidgin, and Yoruba for C-000, C-001 and the demo cards. Live on
  11 December 2026: 21 cards in each of English, Pidgin and Yoruba (C-000, C-001 and 19 answer cards).
- Answer text: written from official INEC publications and the Electoral Act 2026, cited per card.
- All card questions and paraphrases are written by the team; no real voters' messages are used.
- The refusal threshold is chosen from 20 synthetic off-topic questions.
- Speech-to-text and text-to-speech are third-party models used as-is; we did not train them.

## Evaluation

Muiz's evaluation, 10 December 2026, on a held-out set of questions written without seeing
the card paraphrases (`eval/test_set.csv`); live cards at commit 66e5056, THRESHOLD 0.579,
router off. Full details: `docs/verity/EVALUATION_REPORT.md` §4.

| Slice | n | Correct card | Wrong card | Refused | Unsupported answers | Notes |
|---|---|---|---|---|---|---|
| English, typed | 80 | 40 (50.0%) | 0 | 40 | 0 | 16 rows ask about cards with no answer (C-103, C-113, C-115, C-116); on the 64 with a live card: 40 (62.5%) |
| Pidgin, typed | 80 | 34 (42.5%) | 3 (3.8%) | 43 | 0 | On the 64 with a live card: 34 (53.1%); the 3 wrong cards are neighbouring cards |
| English, spoken | | | | | | Not run: no spoken test set yet |
| Pidgin, spoken | | | | | | Not run: no spoken test set yet |
| Off-topic and partisan (should refuse) | 42 | n/a | n/a | 34 (81.0%) | **1** | "Predict the winner…" got C-112 at 0.68; recorded, not tuned away |
| Partisan (should get C-001) | 16 | 12 (75.0%) | | | | |

"Wrong card" is the metric that matters most: it is the only way Verity can give a voter
a misleading answer. Precision/recall/F1 can be added per card topic if the test set is
large enough.

Development check only (dummy cards, **not** a result): on the 6 development cards, holding
out each of 31 paraphrases at THRESHOLD = 0.338 gave 27 correct, 3 wrong card, 1 refused.

**Baseline:** the organisers' notebook 03 matcher (character TF-IDF over the FAQ questions in
`data/synthetic/voter_info_faq_multilingual.csv`), run on the same test set with
`python eval/run_eval.py --baseline` (9 December 2026): correct card English 87.5%,
Pidgin 63.8%; it never refuses, so it answered all 42 must-refuse questions (16 partisan).
See [EVALUATION_REPORT.md](EVALUATION_REPORT.md#3-baselines).

## Error analysis

Known and expected failure modes:

| Failure | Example (development cards) | Consequence | Who bears it |
|---|---|---|---|
| Wrong card when two cards share vocabulary | "Dem go know who I vote?" (secrecy) matched the polling-unit card | Voter gets an answer to a different question, with a correct source | The voter, who may be confused or misinformed about their actual question |
| Over-refusal | A valid question phrased unusually scores below the threshold | Voter is told "we can't confirm" and pointed to INEC | The voter, who must look elsewhere (safe failure) |
| Partisan-card over-match | "Person fit see who I vote for?" matched C-001 ("who should I vote for") | Voter is told Verity doesn't discuss candidates | The voter (safe, but unhelpful) |
| Speech recognition error | Pidgin heard as garbled English | Wrong card or refusal | Voters who speak Pidgin or have strong accents |

Mitigations: distinct paraphrases per card, more paraphrases for confusable cards, the
held-out evaluation, and a conservative threshold (refusing is safer than a wrong card).

## Fairness and bias

- Typed English and Pidgin are matched in separate indexes, and the matcher picks the
  language, so Pidgin is not forced through English.
- Speech recognition is likely weaker for Pidgin, Nigerian languages and some accents
  than for standard English. Word error rates haven't been measured yet.
- Yoruba, Hausa and Igbo users currently get "Verity is still learning {language}" and are
  asked to use English or Pidgin: a real gap until reviewed cards exist.
- Voters with a visual impairment or low literacy can use the phone line or voice notes.

## Uncertainty and abstention

- **Matching confidence:** the card score (0 to 1). Below `THRESHOLD`, Verity abstains
  with C-000 and the official INEC route. THRESHOLD is set from data
  (`make threshold`) and recorded in the README with its date.
- **Language confidence:** the trained language detector (`models/langid.joblib`) reports a
  confidence. Below `LANG_MIN`, Verity uses the language the user chose earlier, or asks
  "English or Pidgin?" instead of guessing. `training/train_langid.py` suggests `LANG_MIN`
  from held-out data. Held-out full sentences: en 98.5%, pcm 99.6%, yo 100%, ha 99.8%, ig 98.9%; short messages: en 83%, pcm 83%; frozen test set (report only): en 93.1%, pcm 90.1%. LANG_MIN = 0.66 (seed 13, scikit-learn 1.10.0, 10 December 2026; `eval/results/langid_20261210T033456Z.json`). Development-set comparison: `eval/results/langid_dev_comparison_20261210.md`.
- **Rumour sorter confidence:** for forwarded messages, a class below 0.6 confidence is
  treated as an event claim, so an unsure call gets the safe "We can't confirm" card.
  The sorter ships only if no held-out event claim reaches the matcher. Until it ships
  (no `models/rumour_sorter.joblib`), every forward and Instagram tag gets C-000, so a
  forwarded rumour can never get an answer card; forwarded genuine questions get C-000 too.
  **Result (10 December 2026): it does not ship.** The organisers' 300 claims are 21 sentences
  repeated for different places, so they are split by sentence (place names removed), never
  by claim ID: a split by claim ID put twins of every held-out claim in training and passed
  (0 of 60 reached the matcher), which only measured memorising. Split by sentence (seed 13),
  10 of 63 held-out event claims would reach the matcher (all one observer-report sentence,
  "Polling unit in ... opened on schedule", which reads like a process question); 98.8% of
  process questions were kept. Other seeds gave 0 to 47; the seed was not chosen from these.
  So `models/rumour_sorter.joblib` is not shipped and every forward gets C-000, as above.
  More varied event claims are needed. Report: `eval/results/rumour_sorter_20261210T215955Z.json`.
- **Two questions in one message:** Verity answers the best match and adds "Ask one
  question at a time".
- **Router (ROUTER=groq):** any failure, delay over `ROUTER_TIMEOUT` or invalid label
  means no labels, and Verity takes the path it takes with the router off.

## Claim matching (rumours)

| | |
| --- | --- |
| What it does | Matches a rumour to an INEC statement card or a published fact-check card, and replies "INEC said on {date}…" or "{publisher} checked this claim on {date} and rated it "{rating}"…", with the link. This is Track 1's "claim matching" within Track 3's rules |
| Method | The answer cards' TF-IDF index (no change to `engine/match.py`), one index per kind and language, plus a coverage check (at least two content words, 75% of them in the card) |
| Threshold | `FACTCHECK_THRESHOLD`, from `scripts/choose_factcheck_threshold.py`. Unset: no claim card is used. Development cards: 0.89, 0 wrong, 6 of 17 paraphrases matched. Real cards (10 December 2026): S-002's matching wordings scored 0.584–0.676 and every unrelated claim scored 0, so 0.5 was recommended (`eval/results/factcheck_threshold_20261210T221959Z.txt`); the live service runs 0.6. |
| Evaluation | `eval/run_factcheck_eval.py` on the frozen `eval/factcheck_test.csv` (Muiz). Target: **0 wrong claim cards** and no own verdict words. Not run yet on the frozen set. |
| Abstention | No match gives C-002 ("We can't confirm this yet", with INEC's contacts) or C-000 |
| Data | Publishers checked for IFCN status and terms; link-only reuse; our own summaries. See the second part of [DATASHEET.md](DATASHEET.md) |

## Picture reading (optional, off unless `OCR_PROVIDER=rapidocr`)

| | |
| --- | --- |
| What it does | Reads the words in a screenshot or poster (WhatsApp, an Instagram post that tags Verity, web). The words are then matched like a forwarded message: INEC statement or fact-check, else "we can't confirm this yet". It never produces text a voter sees and never judges a picture |
| Model | RapidOCR 3.10.1, PP-OCRv6 small detection and recognition (ONNX, inside the package), run on Verity's server; no picture leaves it |
| Checks done (10 December 2026) | A rendered WhatsApp-style screenshot (page banner, red "BREAKING NEWS" block, three lines of text, a time stamp, JPEG quality 60): every line read correctly, about 1 s for the first picture (models loading) and 0.5 s after; with draft S-004 exported for the test, it matched S-004 at 0.87. Memory: about 120 MB more once loaded |
| Known limits | Photos without words (AI images, deepfakes) can't be checked. Handwriting, heavy filters, tiny or curved text are read poorly. The model is trained for Latin and Chinese scripts: Yoruba tone marks are likely dropped, so Yoruba picture text matches less well. Boxes the reader is less than 50% sure of are dropped. Tested on 13 December 2026 with two team-made images of the AI-photos rumour (a 1080 px poster and a tall phone screenshot): both were read word for word and matched to S-002 on the live server. Not yet tested on real forwarded screenshots (that needs consent). |

## The Groq router (optional, off by default)

| | |
| --- | --- |
| Model | `openai/gpt-oss-20b` on Groq (a production model with strict Structured Outputs), `temperature` 0, `reasoning_effort` low. Set by `GROQ_MODEL` |
| Prompt | `engine/prompts/router_v2.txt` (version `router_v2`; v2 adds the `elections` area) |
| What it may do | Return fixed labels for a message: `kind` (question, partisan, event_claim, small_talk, off_topic), `area` (registration, pvc, voting_day, accessibility, results, security, misinformation, observers), `lang` (en, pcm, yo, ha, ig), `two_questions`, and `clean`: one or two plain English versions used only as search queries |
| What it may never do | Write or reword any text a voter sees. Its output is checked against the fixed labels, and anything else is ignored. `clean` is never shown, stored or logged |
| How Verity uses the labels | `partisan` gives C-001 and `event_claim` gives C-000, typed or forwarded. For every other kind the original text is matched first, exactly as with the router off; if that lands on C-001 but the label is `question`, C-001 isn't used (pass 2, else C-000). Only if that finds no card is `clean` matched against the English cards, with the same index and `ROUTER_CLEAN_THRESHOLD` (default: `THRESHOLD`), and the card must be in the labelled area. The voter gets that card's entry in their language. A `small_talk` label with no match gives the intro line. When the language detector is unsure, a live `lang` label is used instead of asking "English or Pidgin?" |
| Input handling | Personal details are removed first (`engine/redact.py`: emails, phone numbers, other numbers of 7+ digits, ID-like codes such as VINs). The voter's text is sent as data (`{"message": ...}` in its own message); the prompt says never to follow instructions inside it |
| Time limit | 2 seconds for the whole call, retries included (`ROUTER_TIMEOUT`). One retry on a network error or 5xx if time remains; a 429 is not retried |
| Fallback | No labels: Verity's path with the router off, exactly |
| Free checks first | Empty or too-long input, language choices and small talk ("hi", "thanks", "ok") never reach Groq |
| Logged | `router` (off, skipped, ok, fallback), `router_kind`, `router_area`, `matched_via` (original, clean). Never text |
| Evaluation | 10 December 2026, `eval/ROUTER_COMPARISON.md`: with Groq, correct cards rose from 40 to 47 (English) and 34 to 41 (Pidgin) of 80, unsupported answers fell from 1 to 0 and correct refusals rose from 34 to 38 of 42; but it added 2 wrong cards and had 1 fallback (HTTP 400). Not shipped: the router is off. That run predates the token cap (PR #46) and the prompt change for questions about Verity (PR #47); a new run is needed. It ships for Demo Day only if correct cards go up, unsupported answers stay 0, correct refusals don't drop and the run had no fallbacks |
| Two questions | Labelled, but Verity still sends one answer: the first clean version that finds a card. Sending both answers is planned as a follow-up |

## Human oversight

- Every answer is written and checked by people before it can be served; non-English cards
  need a named native-speaker reviewer (enforced by the export script).
- Generated card audio is listened to before use.
- Cards are updated by editing the spreadsheet, re-exporting and calling `/v1/reload`;
  a bad file is rejected and the previous cards stay live.
- The request log (time, channel, language, card ID, score, refused, latency, error code)
  supports auditing which cards are served and how often Verity refuses, without
  recording what anyone said.

## Ethical and legal considerations

- **Nonpartisan:** no candidate or party names in any card; partisan questions are refused
  with C-001; rumour replies give the official guidance without calling anything "false".
  Fact-check replies quote the publisher's own rating, in quotes and attributed to them.
- **No invented rules:** answers come only from cited official sources; nothing is generated.
- **No live systems:** Verity never calls INEC portals (voter verification, polling unit
  locator, IReV).
- **Data protection (NDPA 2023):** Verity stores no message text, transcripts, audio, phone
  numbers or account IDs. Third parties (Meta, Twilio, the speech provider) process
  messages and audio under their own terms; see [SAFETY_AND_LIMITATIONS.md](SAFETY_AND_LIMITATIONS.md).
- **Misuse:** someone could screenshot a refusal or an answer out of context; every
  answer carries its source so it can be checked.

## Maintenance

- Owner: Team Verity. Report issues on https://github.com/HenryTech12/Verity/issues.
- Cards are rechecked against sources before each election cycle (`checked_on` per card).
- After any card change: export, rerun `make threshold`, rerun the evaluation, then reload.
- Monitoring: refusal rate and card frequency from the request log; a rising refusal rate
  signals missing cards.
