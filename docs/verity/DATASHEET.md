# Datasheet: Verity answer cards

Covers `data/cards/cards.csv` (the real cards), `data/cards/dev_cards.csv` (dummy cards),
`tests/dev_offtopic.csv` (off-topic questions) and `data/spelling_variants.csv`.

1. **Motivation.** Created by Team Verity for the #AI4Elections Hackathon (Track 3) so that
   every answer Verity gives is a fixed, human-checked text from an official source.
   Not separately funded.

2. **Composition.**
   - **Each record** is one card in one language. Columns:
     `card_id, faq_id, topic, lang, question, paraphrases, answer, source_title, source_url, source_section, checked_on, status, reviewer, audio_file`.
     | Field | Meaning |
     | --- | --- |
     | `card_id` | `C-000` can't confirm; `C-001` partisan refusal; `C-002` a rumour with no INEC statement or published check yet (no question or paraphrases); `C-1NN` the organisers' FAQ-0NN; `C-121+` new questions; `C-9xx` dummy development cards |
     | `faq_id` | The organisers' FAQ ID, if any |
     | `topic` | registration, pvc, voting_day, accessibility, results, security, misinformation, observers, elections, system |
     | `lang` | en, pcm (Nigerian Pidgin), yo, ha, ig |
     | `question`, `paraphrases` | How voters might ask (paraphrases separated by `\|`); these are what the matcher compares against |
     | `answer` | The reply text, 60 words maximum |
     | `source_*` | Title, URL and section of the official source |
     | `checked_on` | Date the answer was last checked against the source |
     | `status` | draft, checked, reviewed, live; only live entries are served |
     | `reviewer` | Native-speaker reviewer (required for reviewed or live non-English entries) |
     | `audio_file` | Optional clip path (default `audio/<card_id>.<lang>.ogg`) |
   - **Counts:** 552 rows: C-000, C-001, C-002, the organisers' C-101 to C-120 and new questions
     C-121 to C-369, each in English and Pidgin. All are `draft` except the 18 reviewed cards below. C-129, C-133, C-230, C-292 and C-313
     were merged into other cards on 10 December 2026 because they answered the same question
     (C-129 became C-101). 260 cards have a drafted English
     answer, quoted from the Electoral Act 2026, the 2026 Regulations and Guidelines for the Conduct
     of Elections, the 2026 Regulations and Guidelines for Political Parties, or INEC's 2025 election
     technology policy (PETAD). The sheet has 1,291 English and 960 Pidgin wordings (questions
     and paraphrases); no wording appears on two cards. Their passages are in `data/cards/evidence.csv`, checked word for word
     by `scripts/check_card_evidence.py`; `data/cards/drafts/review.md` is the reviewer's sheet.
     Their Pidgin answers are empty, except the 18 reviewed cards below. C-103, C-113, C-115
     and C-116 have no answer: the 2026 texts don't cover them. Older documents in `sources/`
     (2006-2023) were not used for answers, since the 2026 texts replace them. Live entries (11 December 2026): 21 English, 21 Pidgin, 21 Yoruba.
     Live on 10 December 2026: 18 cards (C-000, C-001 and the 16 of C-101 to C-120 with an
     English answer) in English, Pidgin and Yoruba, with Abdulwahab Yusuf as reviewer. The Pidgin
     answers were first drafted by an AI assistant (Claude) from the approved English, and the
     reviewer, a Pidgin speaker, approved them without changing the wording.
     Yoruba: 18 rows (C-000, C-001 and the 16 of C-101 to C-120 with an English answer),
     added 10 December 2026. Each question is the developers' Yoruba wording; the organisers'
     FAQ Yoruba wording is the first paraphrase, followed by 3 more (85 Yoruba wordings in all).
     The answers are the developers' Yoruba translations of the English drafts. Abdulwahab Yusuf,
     a native Yoruba speaker, reviewed all 18 against the approved English on 10 December 2026.
     The development set has 6 cards × 2 languages, all marked live for testing.
     `dev_cards_yo.csv` is the same set plus Yoruba rows (test answers), served on Render for
     Yoruba testing; `make export-dev-yo` rebuilds its committed `dev_cards_yo.json`.
     The off-topic set has 20 questions (10 English, 10 Pidgin).
   - **Missing data:** Hausa and Igbo entries do not exist yet, and Yoruba covers only the 18
     reviewed cards; the organisers' FAQ has translations of the questions in those languages but no answers.
   - **Synthetic, public or authorised?** The question list comes from the organisers'
     synthetic FAQ; paraphrases are written by the team; answers are paraphrased from
     public official documents. **No personal or sensitive data.**

3. **Collection process.** Questions: the organisers' FAQ (`data/synthetic/voter_info_faq_multilingual.csv`,
   `en` and `pcm_draft` columns), plus questions the team expects voters to ask.
   Answers: written by the team from official INEC publications and the Electoral Act 2026,
   each recorded in `sources/README.md` with its URL, download date and who downloaded it.
   No scraping, and no use of live INEC systems. Time frame: cards written 2–10 December 2026 (git history of `data/cards/cards.csv`);
   18 live cards were checked on 10 December 2026 (English, Pidgin and Yoruba, by Abdulwahab Yusuf);
   C-115, C-116 and C-122 on 11 December 2026 (English, Pidgin and Yoruba, by Fakorode Henry).
   Source documents cited by the cards (rows of `cards.csv`, 10 December 2026): Electoral Act 2026
   (348 rows), Regulations and Guidelines for the Conduct of Elections 2026 (148), Regulations and
   Guidelines for Political Parties 2026 (20), INEC's contact page (4) and the Policy on Election
   Technology Acquisition and Deployment (PETAD) 2025 (4); 10 rows (C-000, C-001 and the system
   cards) cite no document. Files, URLs and download dates are in `sources/README.md`.

4. **Preprocessing.** `scripts/export_cards.py` validates every row and writes
   `cards.json`. At start-up, card texts are normalised exactly like user questions:
   lowercase, tone marks removed, punctuation removed, spelling variants mapped. No
   anonymisation is needed because there is no personal data.

5. **Uses.**
   - Intended: answering voters' process questions in Verity; evaluating the matcher.
   - Must not be used for: legal advice on individual cases; anything partisan; presenting
     answers without their source; training a generative model to produce new electoral
     guidance.

6. **Distribution.** In this repository, licensed CC BY 4.0 (see `LICENSE-DOCS.md`).
   Official source documents remain their publishers' property. Versioned with git; each
   exported `cards.json` corresponds to a commit of `cards.csv`.

7. **Maintenance.** Owner: Yusuf Abdulwahab (card content), with Fakorode Henry (export and
   engine). Recheck every card against its source before each election cycle and whenever
   INEC publishes new guidance; update `checked_on`. Report errors via GitHub issues on
   https://github.com/HenryTech12/Verity/issues. No retention issue, since the cards hold no personal data.

8. **Known limitations and biases.**
   - Only 18 cards are live, each reviewed by one person; no Hausa or Igbo answers. The fixed
     Pidgin and Yoruba system lines (32 each) were reviewed by Abdulwahab Yusuf on 10 December 2026, with no wording changed.
   - Paraphrases are written by a small team and may not reflect how different regions,
     age groups or less-educated voters phrase questions.
   - Pidgin spelling varies a lot; `spelling_variants.csv` only covers what the team has added.
   - The off-topic set is small (20 questions), so the threshold may let through
     off-topic questions that share words with a card.
   - Disability-related questions (FAQ-009, FAQ-010) need review by people with lived
     experience. Not yet reviewed by anyone with lived experience; this is planned with a disability organisation before real use.

---

# Datasheet: INEC statement cards and fact-check cards (Part E)

Covers `data/inec_statements/statement_cards.csv` (S-cards), `data/factchecks/factcheck_cards.csv`
(F-cards), `data/factchecks/publishers.csv`, `data/factchecks/queries.txt` and the development
cards in `tests/dev_claim_cards.json`.

1. **Motivation.** So that Verity can answer a forwarded rumour by reporting what INEC or an
   independent, verified fact-checker has published about it, with the date and a link,
   without ever giving a verdict of its own.

2. **Composition.** Each record is one claim:
   `card_id` (`S-NNN` or `F-NNN`), the publisher and site, the URL of the statement or check,
   its date, the publisher's rating word (F-cards only, quoted exactly), **our own summary**
   (at most 30 words for S-cards, 25 for F-cards; verdict words such as "fake", "false",
   "true" and "lie" are refused), 3–5 English and up to 5 Pidgin paraphrases of the claim,
   a topic, `checked_on`, `reviewer`, `status` (draft, checked, live) and `expires_on`.
   **No article text, headlines, claimants or private individuals' names.** The headline may be
   kept in `notes` only so the export can warn if a summary copies it.
   - **Counts:** no live S- or F-cards yet. S-001 (the rumour about the chairman's death) is a
     seed **draft** with its URL and date still to fill from INEC's own statement.
     Live on 11 December 2026: 0 S-cards and 0 F-cards in every language. S-002 to S-006 are
     drafts; S-003 to S-006 still need INEC's X post link (news reports confirm each statement
     and its date, but a reviewer must open and check INEC's own post).
   - **Development cards** (`tests/dev_claim_cards.json`, F-901 to F-904, S-901, S-902) are marked
     TEST and are only for tests and choosing the threshold.

3. **Collection process.**
   - **Fact-checks.** `scripts/fetch_factchecks.py` asks Google's Fact Check Tools API
     (`claims:search`) for each query in `queries.txt`, filtered to publishers marked
     `verified` in `publishers.csv`. The API is used **only to discover links**: results go to a
     review sheet in `data/factchecks/tmp/` (gitignored, deleted after 24 hours) with only the
     review URL, publisher, site, review date, rating and claim date. A teammate then opens
     the fact-checker's own page and writes the card from it.
   - **Publishers.** A publisher is used only after a teammate has confirmed its IFCN signatory
     status on the IFCN page (`ifcn_status`, `ifcn_checked_on`, `checked_by`), read its terms
     (`terms_url`, `terms_checked_on`) and recorded any permission it requires. Reuse is
     **link-only** for every publisher: facts (publisher, date, rating word, link) and our own
     summary. **Dubawa:** its terms forbid an unauthorised database of its content, so Dubawa
     cards can't be exported until its written permission is recorded
     (`permission=granted:YYYY-MM-DD`). Status: **not yet requested**, so no Dubawa cards are live.
     FactCheckHub (ICIR): non-commercial use only; the IFCN page showed its badge as expired in
     December 2022, so its current status must be rechecked. **Not done yet:** no publisher has
     been checked and no fact-check card is live (on 13 December 2026 the live service had none).
   - **INEC statements.** From INEC's public news page at https://inecnigeria.org, read by a
     teammate by hand. `scripts/fetch_inec_news.py` can do the reading instead, **only once the
     organisers have confirmed in writing** that an automated once-a-day read of INEC's public
     news pages is acceptable (`INEC_FETCH_APPROVED=true`). When on, it:
     - runs about once a day, offline, on a teammate's machine (never on the server);
     - reads `https://inecnigeria.org/robots.txt` first and stops if it can't read it or if it
       disallows the news pages;
     - identifies itself as `VerityBot/0.1 (+https://github.com/HenryTech12/Verity; contact: …)`,
       with the contact from `INEC_FETCH_CONTACT`;
     - reads only published news pages (the listing or its feed, then new items), 3 seconds
       apart, at most 30 requests, never following redirects; it refuses voter verification,
       the polling-unit locator, IReV, the CVR portal, search, logins and forms;
     - writes a candidates sheet and raw texts to `data/inec_news/` (gitignored); raw texts are
       deleted after 30 days.
   - **Organisers' approval of the automated read:** **not given** as of 13 December 2026, so
     `INEC_FETCH_APPROVED` stays `false` and INEC's news page is read by hand. When approval
     comes, record the date, who confirmed it and a copy of the written confirmation here.

4. **Preprocessing.** `scripts/export_factchecks.py` and `scripts/export_statements.py` validate
   every row (https links on the publisher's own site, dates, word limits, verdict words,
   partisan terms, paraphrase counts and overlaps, publisher checks and permissions) and write
   the gitignored JSON the engine loads. Unfinished drafts are skipped with a warning.

5. **Uses.** Intended: reporting INEC's statement or a published check of a rumour, with its date
   and link. Must not be used for: Verity's own verdicts; republishing articles; training a
   model to rate claims.

6. **Distribution.** The sheets are in this repository (our summaries and paraphrases are
   CC BY 4.0). Statements and fact-checks remain their publishers' property and are only linked.

7. **Maintenance.** During elections, the fetchers run and cards are reviewed once a day.
   Every card has `expires_on`; an expired card stops being used the next day, and
   `/v1/health` reports cards expiring within 14 days. A fact-checker owns its corrections:
   when a check is updated, the team updates the card's date and rating or retires it.
   No personal data, so no retention issue for the cards; the API review sheets and raw INEC
   texts are deleted automatically (24 hours and 30 days).

8. **Known limitations.** Few published checks cover Nigerian process rumours, and fewer in
   Pidgin; a rumour with no check gets C-002 or C-000. An old statement or check can be matched
   to a new, similar rumour (every reply shows its date, and cards expire).

# Datasheet: language detector training data

1. **Purpose.** Train `models/langid.joblib`, which only decides which language a message is in
   (English, Pidgin, Yoruba, Hausa, Igbo). It never writes or chooses answer text.
2. **Sources** (downloaded by `training/download_langid_data.py`, kept in `data/external/`,
   never committed):

   | Source | Used for | Languages | Licence | Size used |
   |---|---|---|---|---|
   | Eng-PidginEdu (`coderGit/Eng_PidginEdu`, plain file `Eng-PidginEdu Dataset.csv`) | training | en, pcm | CC BY 4.0 | 7,443 pairs after cleaning (of a seeded 8,000-pair sample of 26,232) |
   | Wikipedia (`wikimedia/wikipedia`, 20231101 dumps) | training | yo, ha, ig | CC BY-SA 3.0 / GFDL | yo 3,534, ha 4,331, ig 3,812 sentences after cleaning (of 5,000 each) |
   | Organisers' FAQ and our cards | training | all five | CC BY 4.0 (ours) | 100 FAQ texts; card questions and paraphrases |
   | FLORES+ (`openlanguagedata/flores_plus`, gated) | **testing only** | en, yo, ha, ig (no Pidgin) | CC BY-SA 4.0 | 2,009 sentences per language |

3. **FLORES+ terms.** Access was granted after accepting two conditions: not to re-host
   FLORES+ where crawlers can find it, and to keep its contents out of the training data.
   Its card also says it "should not be used as training data". So it is stored only in
   `data/external/flores_test/` (git-ignored), and every training line that matches a FLORES+
   sentence after normalising is removed before training: 0 matched (9–10 December 2026).
4. **How Eng-PidginEdu was made** (from its dataset card): Nigerian secondary-school
   materials, machine-translated with `Davlan/mt5-small-en-pcm`, then corrected by native
   Nigerian Pidgin speakers. The plain `pcm` column is used, never `pcm_augmented` (which
   inserts glossary notes into the Pidgin).
5. **Cleaning** (`training/train_langid.py`). Wikipedia: only full sentences (4+ words,
   ending in . ! or ?), no link fragments, at most 15% digits, and not mostly common English,
   Spanish, French or Italian words. Dropped: yo 1,466, ig 1,188, ha 669 lines. Eng-PidginEdu:
   pairs with a side under 4 words, untranslated pairs, and citation or reference lines are
   dropped (557 pairs). The rules were chosen after reading misclassified held-out lines,
   which were mostly mislabelled (English lines, Spanish titles and lists on the Igbo pages);
   held-out data is development data, and FLORES+ was not used to choose them.
6. **Known limitations.** Eng-PidginEdu is educational and legal text (lowercase English,
   long sentences), unlike short WhatsApp messages; some Pidgin rows drop part of the
   sentence. Wikipedia text is encyclopaedic and partly bot-written. Heavily tone-marked Igbo
   is sometimes taken for Yoruba. English and Pidgin share most words, so short messages are
   the weak spot (about 84% each); below `LANG_MIN` Verity asks "English or Pidgin?".
7. **Personal data.** None: public datasets of published text; no user messages are used.

