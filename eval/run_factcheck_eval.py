"""Rumour replies evaluation (Part E): INEC statements and published fact-checks.

    python eval/run_factcheck_eval.py --url $BASE [--test eval/factcheck_test.csv] [--delay 0]

eval/factcheck_test.csv (columns id,text,forwarded,expected) is written by Muiz, not by whoever
wrote the claim cards, and is frozen like eval/test_set.csv: it only measures. Never choose
FACTCHECK_THRESHOLD or edit cards because of it (use tests/dev_factcheck.csv for that).

`expected` is an S-xxx or F-xxx card ID, or `none` for a rumour with no INEC statement and no
published check. `forwarded` is true or false (default true). Each row goes to POST /v1/ask with
channel="eval" and no `lang`.

Reports:
- right claim card %: the expected S-/F- card was given;
- can't confirm when expected %: a `none` row got C-002 or C-000;
- wrong claim card: any S-/F- card other than the expected one (the target is 0; exits 1 if not);
- the SHA-256 of the test file, and every row in eval/results/factcheck_<timestamp>.csv.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["id", "text", "forwarded", "expected"]
UNCONFIRMED = {"C-002", "C-000"}


def is_claim(card_id: str | None) -> bool:
    return bool(card_id) and card_id[:2] in ("S-", "F-")


def read_test(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != COLUMNS:
            raise SystemExit(f"{path}: expected columns {','.join(COLUMNS)}")
        rows = [r for r in reader if (r.get("text") or "").strip()]
    for r in rows:
        r["forwarded"] = (r.get("forwarded") or "true").strip().lower() in ("1", "true", "yes", "")
        r["expected"] = r["expected"].strip()
        if r["expected"] != "none" and not is_claim(r["expected"]):
            raise SystemExit(f"{path}: row {r['id']}: expected must be S-xxx, F-xxx or none")
    return rows


def score(rows: list[dict]) -> dict:
    right = sum(1 for r in rows if r["expected"] != "none" and r["got"] == r["expected"])
    claims = sum(1 for r in rows if r["expected"] != "none")
    unconfirmed = sum(1 for r in rows if r["expected"] == "none" and r["got"] in UNCONFIRMED)
    nones = sum(1 for r in rows if r["expected"] == "none")
    wrong = [r for r in rows if is_claim(r["got"]) and r["got"] != r["expected"]]
    return {"claims": claims, "right": right, "nones": nones, "unconfirmed": unconfirmed, "wrong": wrong}


def http_ask(url: str):
    import httpx

    client = httpx.Client(timeout=30)

    def ask(text: str, forwarded: bool) -> dict:
        r = client.post(f"{url.rstrip('/')}/v1/ask", json={"text": text, "channel": "eval", "forwarded": forwarded})
        return r.json()

    return ask


def main(argv=None, ask=None, out_dir: Path = ROOT / "eval" / "results", sleep=time.sleep) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--test", default=str(ROOT / "eval" / "factcheck_test.csv"))
    parser.add_argument("--delay", type=float, default=0.0)
    args = parser.parse_args(argv)
    path = Path(args.test)
    rows = read_test(path)
    print(f"Test set: {path} sha256={hashlib.sha256(path.read_bytes()).hexdigest()}")
    if not rows:
        print("The test set has no rows yet: Muiz writes it (about 30 rows), then it is frozen.")
        return 1
    ask = ask or http_ask(args.url)
    for i, r in enumerate(rows):
        if i and args.delay:
            sleep(args.delay)
        reply = ask(r["text"], r["forwarded"])
        r["got"] = reply.get("card_id") if isinstance(reply, dict) else None
        r["type"] = reply.get("type") if isinstance(reply, dict) else "error"
    s = score(rows)
    pct = lambda n, d: f"{100 * n / d:.1f}%" if d else "n/a"  # noqa: E731
    print(f"Right claim card:             {s['right']}/{s['claims']} ({pct(s['right'], s['claims'])})")
    print(f"Can't confirm when expected:  {s['unconfirmed']}/{s['nones']} ({pct(s['unconfirmed'], s['nones'])})")
    print(f"WRONG claim card (target 0):  {len(s['wrong'])}")
    for r in s["wrong"]:
        print(f"  {r['id']}: got {r['got']}, expected {r['expected']}")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"factcheck_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "forwarded", "expected", "got", "type"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in ("id", "forwarded", "expected", "got", "type")})
    print(f"Wrote {out}")
    return 1 if s["wrong"] else 0


if __name__ == "__main__":
    sys.exit(main())
