# Methodology: Verity

## 1. Approach: retrieval only, no generation

The Track 3 brief allows "retrieval-augmented generation restricted to an approved
corpus (or pure retrieval)". Verity uses **pure retrieval**. We chose it because the
brief's success criterion is a hallucination rate of zero, and the only way to guarantee
that is to never generate answer text.

Every reply is one of:

1. a human-checked **answer card**, quoted word for word, followed by its source;
2. card **C-000**: "We can't confirm that", plus the official INEC route;
3. card **C-001**: "Verity only explains how voting works" (partisan questions, caught by the
   matcher or, before matching, by the fixed patterns in `engine/partisan.py`);
4. a fixed **system line** (greeting, "please ask one question at a time", errors).

## 2. Data

- **Answer cards** (`data/cards/cards.csv`, see [DATASHEET.md](DATASHEET.md)): one row
  per card and language, with the question, paraphrases, answer, source title, section
  and URL, review status and reviewer. Card IDs C-101 to C-120 correspond to the
  organisers' synthetic FAQ (`data/synthetic/voter_info_faq_multilingual.csv`).
- **Sources** (`sources/`): official, published INEC documents and the Electoral Act 2026.
  Verity never calls or scrapes live INEC systems.
- **Development cards** (`data/cards/dev_cards.csv`): dummy cards whose answers say
  "TEST ANSWER for development only", used for testing before the real cards exist.
- **Off-topic questions** (`tests/dev_offtopic.csv`): 20 questions that Verity must refuse
  (10 English, 10 Pidgin), used to choose the refusal threshold.

## 3. Card workflow (human review)

1. A team member writes the answer from an official source and records the exact section.
2. A second person checks it against the source (status `checked`).
3. For Pidgin and other languages, a native speaker reviews it (`reviewed`, with their name).
4. Only `live` cards are served. `scripts/export_cards.py` validates every row (source
   present, answer under 60 words, dates valid, reviewer present for non-English) and
   refuses to export if anything is wrong.

## 4. Matching

Questions and card texts go through the same normalisation: lowercase, tone marks
removed (Yoruba is often typed without them), punctuation removed, and known spelling
variants mapped (`data/spelling_variants.csv`).

For each language, a TF-IDF index covers every card's question and paraphrases, with two
views of the same text:

- character 2–4-grams (robust to misspellings and Pidgin spellings);
- word 1–2-grams, with common English and Pidgin filler words removed, but "no" and
  "not" kept ("I no get PVC" depends on them).

A card's score is 0.5 × character cosine + 0.5 × word cosine, using its best-matching text.
When the language is unknown, every language competes and the winner sets the reply
language.

## 4a. Claim matching (rumours)

A forwarded rumour, or a typed message that no answer card fits, is compared with INEC
statement cards (S-cards) and published fact-check cards (F-cards) in `engine/factchecks.py`.
This covers Track 1's "claim matching" idea within Track 3's rules: Verity matches a claim to
a check **someone else published**, and reports it with its date and link; it never judges the
claim.

- **Same normalisation and index** as the answer cards (character 2–4-grams + word 1–2-grams),
  without changing `engine/match.py`. One index per kind and language, built from each card's
  English and Pidgin paraphrases (and its summary); rebuilt each day so expired cards drop out.
- **Coverage check.** TF-IDF ignores words that aren't in the cards' vocabulary, so "The INEC
  chairman has resigned" scored 0.83 against a card about the chairman's death. A match now
  needs at least two content words in the message (stop words and filler such as "is it
  true" removed) and at least 75% of them in the matched card's texts.
- **Threshold.** `FACTCHECK_THRESHOLD`, separate from `THRESHOLD`. `scripts/choose_factcheck_threshold.py`
  scores the development set (`tests/dev_factcheck.csv` against `tests/dev_claim_cards.json`)
  and suggests the lowest value with no wrong card. On the development cards it suggests
  **0.89**: 0 wrong cards, but only 6 of 17 held-out paraphrases are matched, so it is strict
  by design. Never tuned on `eval/factcheck_test.csv`.
- **Order.** S-card first (with at most one F-card of the same claim as "also checked"),
  then an F-card, then C-002 (or C-000 if C-002 isn't live).
- **Reply language.** The voter's language when known, else English. Scores across the
  English and Pidgin claim indexes aren't comparable, so they don't choose the language.

## 5. Abstention (the threshold)

If the best score is below `THRESHOLD`, Verity replies with C-000. `scripts/choose_threshold.py`
sets it from data: it takes the highest score that any off-topic question reaches against
a real answer card and adds 0.01, so none of the known off-topic questions is answered.
It then holds out each paraphrase in turn and reports how many are still answered
correctly, answered with the wrong card, or refused. The chosen value and date are
recorded in the README.

## 6. Voice

- **WhatsApp voice notes and web audio:** converted with ffmpeg to 16 kHz mono, limited to
  0.3–60 seconds, then transcribed by the speech-to-text provider in `STT_PROVIDER`.
  Candidates: Deepgram and YarnGPT. Not decided yet: the bake-off hasn't been run, and YarnGPT is the one wired up.
  If the provider reports the language with low confidence (below `LANG_MIN`), Verity asks
  "English or Pidgin?". Providers usually hear Pidgin as English, so a detected English
  lets the matcher choose between English and Pidgin cards.
- **Phone line (Twilio):** the caller presses 1 (English) or 2 (Pidgin), then asks; Twilio's
  own speech recognition (Nigerian English, no recording made), then the same matcher in
  the chosen language. After each answer: 1 to hear it again, 2 to ask another (3 per call). Replies are the card's recorded clip, or the card text read aloud by YarnGPT's
  Nigerian voices (or Twilio's voice if YarnGPT fails).
- **Card audio:** generated with YarnGPT text-to-speech from the card's exact text plus
  "This is from [document]." (`make audio`; `--dry-run` first), then listened to by a
  speaker of the language before use. Job IDs are kept in `audio/manifest.json`.

## 6a. Trained helper models (no generation)

- **Language detector** (`training/train_langid.py` → `models/langid.joblib`): character
  1–5-gram TF-IDF and logistic regression (balanced class weights) over English, Pidgin,
  Yoruba, Hausa and Igbo. Training data (`training/download_langid_data.py --all`):
  Eng-PidginEdu for English and Pidgin (a seeded sample of 8,000 pairs), Wikipedia for
  Yoruba, Hausa and Igbo (5,000 sentences each), the organisers' FAQ and our cards. Lines
  that are not real sentences in the labelled language (titles, list items, English or
  Spanish lines on the Yoruba/Igbo pages, untranslated or citation pairs) are dropped; the
  rules were chosen from held-out errors, never from FLORES+ or the test set.
  **FLORES+ is test-only:** its card says it "should not be used as training data", and any
  training line matching a FLORES+ sentence is dropped (0 found). Sources are split 90/10
  by group (one article, one sentence pair, one card stay together). Ships only if held-out
  accuracy is at least 0.95 on at least 50 held-out examples per language.
- **Rumour sorter** (`training/train_rumour_sorter.py` → `models/rumour_sorter.joblib`):
  word and character TF-IDF with balanced logistic regression, trained on the organisers'
  300 claims relabelled by two people into process question / event claim / off-topic or
  partisan (`data/training/claims_relabelled.csv`), plus card questions. 80/20 split.
  It only decides which refusal or card a forwarded message gets; it never writes text.

## 7. Evaluation method

See [EVALUATION_REPORT.md](EVALUATION_REPORT.md). In short:

- a **held-out test set** of voter questions written by someone who has not seen the
  cards' paraphrases, each labelled with the expected card (or C-000 / C-001);
- metrics per language: correct card, wrong card (the costly error), refused;
- **unsupported answers:** by design always zero; checked by confirming every reply's text
  equals a card or a system line;
- off-topic and partisan questions must be refused;
- speech: word error rate per provider and language, and end-to-end correct-card rate for
  spoken questions.

## 8. Tools

Python 3.11+, FastAPI, scikit-learn (TF-IDF), SQLite (request log), ffmpeg; Meta WhatsApp
Cloud API, Twilio Voice, YarnGPT and Deepgram APIs, and (only when `ROUTER=groq`) Groq.
No large language model is used to answer questions. The optional Groq router (off by
default) asks an LLM for fixed labels only: the kind of message (question, partisan, event
claim, small talk, off topic), its area (one of the nine card topics), its language,
whether it holds two questions, and a plain English version used only as a search query.
Verity uses the labels to choose a checked card, C-000 or C-001; the LLM never writes text a
voter sees. The original text is always matched first, as without the router; the plain
English version is tried only when that fails, and its card must be in the labelled area.
A "partisan" label gives C-001 and an "event claim" label gives C-000, for typed messages
as well as forwards. If Groq is slow (over 2 seconds, retries included), down, rate-limited
or returns anything other than valid labels, Verity takes exactly the path it takes with the
router off. The router goes on for Demo Day only if it passes the comparison in
`eval/ROUTER_COMPARISON.md`. Parts of the code were drafted with an AI coding assistant and reviewed,
run and tested by the team (see the README's "AI assistance" section).
