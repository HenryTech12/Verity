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

**[TO FILL by Muiz]**

| Run | Date | Cards file | THRESHOLD | Correct cards | Unsupported answers | Correct refusals | Fallbacks | Results file |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| router-off | | | | | | | n/a | |
| router-groq | | | | | | | | |

Decision: **[TO FILL: ship / don't ship, and why]**
