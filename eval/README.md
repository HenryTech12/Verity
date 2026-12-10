# Evaluation

Muiz owns this folder.

| File | What it is |
|---|---|
| `test_set.csv` | Frozen held-out test set: 202 questions (101 en, 101 pcm), SHA-256 `2fc898ed…608f`. It only measures: never change a card, setting or prompt because of a test question. |
| `run_eval.py` | Sends each test question to `POST /v1/ask` (`channel: "eval"`, no `lang`) and reports per language: correct card, wrong card, missed, unsupported answers (target 0; exits 1 otherwise), correct refusals, 95% Wilson intervals, and a leakage check against the cards. `--baseline` runs the organisers' notebook 03 TF-IDF with no server. |
| `factcheck_test.csv` | Frozen rumour test set for `run_factcheck_eval.py` (S-/F- card or `none` per rumour). |
| `run_factcheck_eval.py` | Rumour replies: right claim card, can't-confirm when expected, wrong claim card (target 0). |
| `ROUTER_COMPARISON.md` | Router off vs `ROUTER=groq` on the same cards and THRESHOLD. |
| `results/` | Every run, named with the date (and `--tag`). Commit each one, even a bad one. |

```bash
python eval/run_eval.py --baseline
python eval/run_eval.py --url http://localhost:8000 --tag router-off
```

Related development (never test-set) comparisons: `training/train_langid.py` (language
detector), `scripts/compare_matchers.py` (matcher v1), `scripts/choose_threshold.py`.

The speech-to-text bake-off (`STT_PROVIDER`, word error rate per language) is recorded in
`docs/verity/EVALUATION_REPORT.md` when it is run.
