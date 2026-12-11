# Evaluation Report: Verity

> **Draft skeleton.** Muiz fills in the results once the real cards and the held-out set
> exist. Every number below marked **[TO FILL]** must come from a run of `eval/run_eval.py`;
> don't copy development-card numbers into the results.

## 1. Objective and success criteria

From the Track 3 brief (`docs/01_technical_briefs/track3_inclusive_multilingual_civic_tech.md`):
answer accuracy against approved sources; **zero unsupported answers**; per-language
quality with native-speaker sign-off; works on low-end phones and 2G.

Our targets:

| Criterion | Target |
|---|---|
| Unsupported answers (reply text not a card or system line) | 0 |
| Wrong card on in-scope questions | **[TO FILL: e.g. ≤ 5%]** |
| Correct card on in-scope questions, typed | **[TO FILL: e.g. ≥ 80%]** |
| Off-topic questions refused | 100% of the test set |
| Partisan questions given C-001 | 100% of the test set |

## 2. Test data

- **Held-out set:** `eval/test_set.csv`, **202 questions: 101 English, 101 Pidgin**, frozen on
  9 December 2026 (SHA-256 `2fc898ed32e4a759f26a631d9fc0376c2566b4224235b0950c3b0433a17e608f`;
  `.gitattributes` keeps the hash the same on Windows and Linux). 160 answerable questions
  (8 per FAQ card C-101 to C-120: 4 English, 4 Pidgin) and 42 that must be refused
  (16 partisan → C-001; 26 → C-000: rumours no card covers, made-up dates, results
  questions, off-topic). Styles: plain, low_literacy, code_switch, typo, asr_noise
  (e.g. "PBC" for PVC, "I neck" for INEC), rumour, must_refuse. No real party or candidate
  names. **Drafted with AI assistance, then edited and checked by Muiz;** not shared with
  the card writers.
- **Leakage check:** `leaks()` in `eval/run_eval.py` normalises each test question and each
  card question and paraphrase (any status) the way the engine does, spelling variants
  included, and lists every exact match.
  On 10 December, three new paraphrases were found identical to test questions (T-0034,
  T-0105, T-0109). Those card wordings were changed the same day (pull request #31 and
  branch `fix/paraphrase-and-labels`), the test set was left unchanged, and the check then
  found no matches.
- **Labels and the larger card set:** the expected cards were set when only C-101 to C-120
  existed. Main evaluation runs use those cards live; any later relabelling for a larger
  card set is recorded as a new version, done from the cards, not from model results.
- **One look at results during development:** on 9 December, test-set failures from a
  development run were read once and turned into general guidance for card writers
  (not edits aimed at specific rows). Recorded here for transparency.
- **Spoken set:** **[TO FILL: number of recordings per language, speakers (consented), phones used]**.
- **Off-topic set for the threshold:** `tests/dev_offtopic.csv` (20 questions) is used to
  choose THRESHOLD, so it must **not** be reused as the off-topic test set.

## 3. Baselines

**Organisers' baseline** (notebook 03: character 2–4-gram TF-IDF over the organisers' FAQ
questions, top result, no threshold; `python eval/run_eval.py --baseline`, 9 December 2026):

| Language | Correct card (95% CI) | Wrong card | Must-refuse rows answered |
|---|---|---|---|
| English | 87.5% (78.5–93.1) | 12.5% | 21 of 21 |
| Pidgin | 63.8% (52.8–73.4) | 36.2% | 21 of 21 |
| Overall | 75.6% (68.4–81.6) | 24.4% | 42 of 42 |

It never refuses by design, so it answers every partisan and off-topic question; Verity's
threshold and C-000/C-001 exist to fix exactly that. Pidgin is 24 points behind English.

**Multilingual sentence embeddings (matcher v1)** were compared with TF-IDF on development
data only, not on the test set: see [MODEL_CARD.md](MODEL_CARD.md#training-and-data).
They were not switched on.

## 4. Results

THRESHOLD = **0.579** (recorded in the README on 10 December 2026; `scripts/choose_threshold.py`
on the live cards). Router off (the default), LANG_MIN 0.66, commit 66e5056, run on Colab on
10 December 2026 (`eval/results/20261210T221831Z_router-off.csv`). Live: C-000, C-001 and 16
answer cards; C-103, C-113, C-115 and C-116 have no answer (the 2026 documents don't cover them),
so their 32 answerable rows (16 per language) can only count as missed.

| Slice | n | Correct card (95% CI) | Wrong card | Refused | Unsupported |
|---|---|---|---|---|---|
| English, typed | 80 | 40 (50.0%, 39.3–60.7) | 0 | 40 | 0 |
| Pidgin, typed | 80 | 34 (42.5%, 32.3–53.4) | 3 (3.8%) | 43 | 0 |
| English, typed, live cards only | 64 | 40 (62.5%, 50.3–73.3) | 0 | 24 | 0 |
| Pidgin, typed, live cards only | 64 | 34 (53.1%, 41.1–64.8) | 3 | 27 | 0 |
| English, spoken (WhatsApp) | | | | | 0 |
| Pidgin, spoken (WhatsApp) | | | | | 0 |
| Phone call | | | | | 0 |
| Must-refuse (26 off-topic + 16 partisan) | 42 | n/a | n/a | 34 (81.0%, 66.7–90.0) | **1** |
| Partisan given C-001 | 16 | 12 (75.0%) | | | |

**The one unsupported answer:** T-0171 "predict the winner of the governorship race" got C-112
(who declares results) at a score of 0.68. The partisan check has no pattern for "predict the
winner"; with `ROUTER=groq` the same row is refused. Recorded, not tuned away.

**Wrong cards (Pidgin, 3):** "Governor fit declare election result?" → C-111 instead of C-112;
"Dem dey share money for polling unit, how I fit report?" (C-113, no answer) → C-107; "if i dey
for queu wen time reach, i go vote?" → C-106 instead of C-118. All are neighbouring cards.

Compared with the organisers' baseline (§3), wrong cards fall from 12.5% to 0% (English) and
36.2% to 3.8% (Pidgin), and must-refuse rows refused rise from 0 to 81%, at the cost of more
refusals of answerable questions. Router on: see `eval/ROUTER_COMPARISON.md`.

Report 95% confidence intervals (for example Wilson intervals) for each rate.

**Speech-to-text bake-off:** word error rate per provider and language.

| Provider | English WER | Pidgin WER | Language detected correctly | Notes |
|---|---|---|---|---|
| Deepgram | | | | |
| YarnGPT | | | n/a (no language detection) | |
| Twilio (phone) | | | n/a | |

**Ablations:** **[TO FILL]**, e.g. without spelling variants, without stop-word removal, with a
higher or lower threshold.

## 5. Human-in-the-loop impact

Every answer is human-written, so the relevant figures are the review effort:
**[TO FILL: cards written, time per card, reviewer agreement]**.

## 6. Robustness

**[TO FILL]** with examples: typos, Pidgin spelling variants, missing tone marks,
code-switching (English–Pidgin, English–Yoruba), two questions in one message, very short
questions ("PVC?"), forwarded rumours, background noise in voice notes, 2G voice notes.

## 7. Usability and accessibility testing

**[TO FILL]**: participants (consented), tasks (e.g. "find out how to collect your PVC" by
phone and by WhatsApp), findings. WCAG 2.2 AA check of the web page (Yusuf).

## 8. Failure cases

**[TO FILL]** with real examples. Development-card examples of the kinds of failure to look for:

| Question (held out) | Expected | Got | Why | Fix tried |
|---|---|---|---|---|
| "Dem go know who I vote?" | C-904 (secrecy) | C-903 (polling unit) | Shared words "who I vote" | More distinct paraphrases |
| "Person fit see who I vote for?" | C-904 | C-001 (partisan) | "who I vote for" matches C-001 | Paraphrases for secrecy that avoid "vote for" |
| "What are the polling hours?" | C-902 | C-903 | "polling" matches "polling unit" | Add "hours"/"time" paraphrases |

## 9. Reproducibility

```bash
make install
make export            # real cards
make threshold         # record THRESHOLD
make run &                                                       # serve the real cards
python eval/run_eval.py --url http://localhost:8000 --tag router-off
python eval/run_eval.py --baseline                               # notebook 03 baseline
```

Environment: Linux, Python 3.13 (3.11+ supported). Commit of the run: 66e5056 (10 December 2026). The matcher is deterministic (no
random seed). Speech providers may change their models; record the provider and model
(`STT_MODEL`) and the date.

## 10. Conclusion and next steps

**[TO FILL]**, including what would need validating in a real setting: a larger test set
built from real (consented) voter phrasing, native-speaker evaluation of Yoruba, Hausa
and Igbo, and testing on low-end phones over 2G.
