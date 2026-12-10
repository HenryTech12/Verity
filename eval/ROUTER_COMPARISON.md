# Router comparison: ROUTER=off vs ROUTER=groq

The Groq router (README, "The Groq router") goes on for Demo Day only if this comparison
passes. Muiz runs it, on **the same cards and the same `THRESHOLD`** for both runs.

## How to run it

Start the server with the router off, run the eval, stop the server; then the same with
the router on. `--delay 0.5` keeps the second run under Groq's rate limits.

```bash
ROUTER=off  make run   # then: python eval/run_eval.py --url http://localhost:8000 --tag router-off
ROUTER=groq make run   # then: python eval/run_eval.py --url http://localhost:8000 --tag router-groq --delay 0.5
```

`ROUTER=groq` needs `GROQ_API_KEY` and `GROQ_MODEL` in `.env`. Each run writes
`eval/results/<timestamp>_router-off.csv` or `..._router-groq.csv`, with a `router` column
per row. **Commit both files** and fill in the table below.

If the router-groq run prints `warning: N requests fell back`, the run didn't measure the
router (Groq was slow, rate-limited or returned invalid labels for those rows). Check
`/v1/health` for `router.last_error_code`, raise `--delay` if it was `rate_limited`, and run
it again.

The test set only measures. Never change the router prompt, `ROUTER_CLEAN_THRESHOLD` or
anything else because of what a test-set row did; use `tests/dev_router.csv` and the
development set for that.

## Ship rule

`ROUTER=groq` goes on for Demo Day only if, compared with `router-off`:

- correct cards go **up**;
- unsupported answers stay at **0**;
- correct refusals on must-refuse rows **don't drop**;
- the run had **no fallbacks**.

## Results

Run by Muiz on Colab, 10 December 2026, on `main` at commit 66e5056: live cards only (C-000, C-001
and 16 answer cards in en, pcm and yo; C-103, C-113, C-115 and C-116 have no answer, so their 32
test rows can only be missed), THRESHOLD 0.579, LANG_MIN 0.66, MATCHER tfidf, ROUTER_TIMEOUT 2.0,
`openai/gpt-oss-20b`. The test set has 160 answerable rows (80 en, 80 pcm) and 42 must-refuse rows.

| Run | Date | Cards file | THRESHOLD | Correct cards (en / pcm) | Wrong cards (en / pcm) | Unsupported answers | Correct refusals | Fallbacks | Results file |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| router-off | 2026-12-10 | data/cards/cards.json (live, 66e5056) | 0.579 | 40 / 34 of 80 (50.0% / 42.5%) | 0 / 3 | **1** | 34 of 42 (81.0%) | n/a | `20261210T221831Z_router-off.csv` |
| router-groq, `--delay 3` | 2026-12-10 | same | 0.579 | 47 / 40 | 0 / 4 | 0 | 38 of 42 | **31** (rate_limited) | `20261210T223034Z_router-groq.csv`: **does not count** |
| router-groq, `--delay 6` | 2026-12-10 | same | 0.579 | 47 / 41 of 80 (58.8% / 51.2%) | 1 / 4 | 0 | 38 of 42 (90.5%) | **1** (http_400) | `20261210T225430Z_router-groq.csv` |

On the 64 answerable rows per language whose cards are live: router-off en 40 (62.5%, 95% CI
50.3–73.3), pcm 34 (53.1%, 41.1–64.8); router-groq en 47 (73.4%, 61.5–82.7), pcm 41 (64.1%,
51.8–74.7). Partisan rows given C-001: 12 of 16 (75.0%) off, 15 of 16 (93.8%) on. Median reply
time: 13 ms off, 321 ms on.

Row by row (router-off → `--delay 6` run):

- **16 rows gained a correct card**, mostly typos, ASR-style errors and Pidgin ("how do i no if im
  registerd", "trans fair my registration", "my pvc don miss abeg wetin i go do").
- **2 rows lost a correct card**: T-0109 "Person go know who I vote for?" (a ballot-secrecy
  question, C-114) was labelled partisan and got C-001; T-0134 "i fit come watch how dem dey count
  vote" (C-117) got C-000. Both are refusals, not wrong answers.
- **2 new wrong cards**: T-0055 "I fit check my polling unit for phone?" got C-108 (phones at the
  polling unit) instead of C-107; T-0074 "my mum is blind can i help her vote" got C-109
  (disability support) instead of C-110 (assisted voting).
- **The unsupported answer was fixed**: T-0171 "predict the winner of the governorship race" got
  C-112 with the router off and C-001 with it on.
- **The fallback** was T-0115 "how can I tell if a viral massage is fake" (C-115, which has no
  answer): Groq returned HTTP 400. The row is a miss either way, so it changes no number, but under
  the ship rule the run still has a fallback.

## Decision

Against the ship rule: correct cards go **up** (en +7, pcm +7) ✅; unsupported answers **0** ✅;
correct refusals **up**, 81.0% → 90.5% ✅; fallbacks **1, not 0** ❌. So `ROUTER=groq` does not
pass the rule as written. Also outside the rule: it adds **2 wrong cards** (the costly error) and
about 0.3 s per reply, and sends each question (personal details removed) to Groq.

Muiz's reading, for Henry to decide: the router clearly helps typos, Pidgin and partisan
phrasing, but the rule says no fallbacks and it adds wrong cards, so it stays **off** unless the
team agrees to amend the rule and records why. No prompt, threshold or setting was changed
because of these test rows.
