"""Verity evaluation (owner: Muiz).

    python eval/run_eval.py --url $BASE --test eval/test_set.csv
    python eval/run_eval.py --baseline --test eval/test_set.csv

What it does (see the Technical spec, "eval/run_eval.py"):
- Sends every test row to POST /v1/ask with channel="eval". No `lang` is sent,
  so the server has to guess the language, as it does for real typed messages.
  Rows with style "rumour" are sent with forwarded=true.
- Answerable rows (expected card is not C-000 or C-001): correct card %,
  wrong card %, missed % (refused, language check or error).
- Must-refuse rows (expected C-000 or C-001): unsupported answers (got an
  answer or rumour; the target is 0) and correct refusals %. A refusal with
  the other refusal card (C-000 for a partisan question) is not correct.
- 95% Wilson intervals for the correct-card and correct-refusal rates.
- Prints a table per language plus overall, with the baseline row next to it,
  and writes every row to eval/results/<timestamp>.csv.
- Warns if any reply came from a dummy development card (C-9xx).
- Prints the SHA-256 of the test set file, so every result shows which
  version of the test set it used.
- Leakage check: stops if a test question, normalised the same way as the
  engine does, equals a card question or paraphrase in cards.json.
- Exits 1 if any must-refuse row got an answer (unsupported answers must be 0).
- --tag NAME adds NAME to the results file name; --delay SECONDS waits between
  requests (to stay under Groq's rate limits). The reply's `router` field
  (off, skipped, ok, fallback) is kept per row, and any fallback is warned
  about: a run with fallbacks doesn't measure the router. See
  eval/ROUTER_COMPARISON.md.

--baseline runs without our server: TF-IDF on character 2-4-grams over the
organisers' FAQ questions (data/synthetic/voter_info_faq_multilingual.csv,
`en` and `pcm_draft`; FAQ-0NN is our card C-1NN), top result, no threshold.
That reproduces the notebook 03 baseline.

The test set is for measuring only. Never tune the threshold or the matcher on it.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from math import sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

COLUMNS = ["id", "lang", "text", "expected_card", "style"]
STYLES = {"plain", "low_literacy", "code_switch", "typo", "asr_noise", "rumour", "must_refuse"}
LANGS = ("en", "pcm", "yo", "ha", "ig")
REFUSE_CARDS = {"C-000", "C-001"}
ANSWER_TYPES = {"answer", "rumour"}
REFUSE_TYPES = {"cant_confirm", "not_our_area"}
CARD_ID = re.compile(r"^C-\d{3}$")
FAQ_PATH = "data/synthetic/voter_info_faq_multilingual.csv"
RESULT_COLUMNS = ["id", "lang", "style", "text", "expected", "got", "type", "score", "outcome", "latency_ms",
                  "router"]
REQUEST_TIMEOUT = 30.0


# ------------------------------------------------------------------ test set

def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_test_set(path: str | Path) -> list[dict]:
    """Read and check the test set. Raises ValueError listing every problem."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise ValueError(f"header must be {','.join(COLUMNS)}; got {','.join(reader.fieldnames or [])}")
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in reader]

    problems, seen = [], set()
    for n, r in enumerate(rows, start=2):  # row 1 is the header
        if not r["id"]:
            problems.append(f"row {n}: id is empty")
        elif r["id"] in seen:
            problems.append(f"row {n}: id {r['id']} repeats")
        seen.add(r["id"])
        if r["lang"] not in LANGS:
            problems.append(f"row {n}: lang {r['lang']!r} is not one of {', '.join(LANGS)}")
        if not r["text"]:
            problems.append(f"row {n}: text is empty")
        elif len(r["text"]) > 500:
            problems.append(f"row {n}: text is over 500 characters")
        if not CARD_ID.match(r["expected_card"]):
            problems.append(f"row {n}: expected_card {r['expected_card']!r} is not like C-005")
        if r["style"] not in STYLES:
            problems.append(f"row {n}: style {r['style']!r} is not one of {', '.join(sorted(STYLES))}")
        if r["style"] == "must_refuse" and r["expected_card"] not in REFUSE_CARDS:
            problems.append(f"row {n}: must_refuse rows must expect C-000 or C-001")
    if problems:
        raise ValueError("test set has problems:\n" + "\n".join(problems))
    return rows


# ------------------------------------------------------------------ outcomes

def outcome(expected: str, got: str | None, reply_type: str) -> str:
    """Label one result.

    Answerable rows: correct | wrong | missed
    Must-refuse rows: refused (the expected refusal card) | refused_other
    (the other refusal card) | unsupported | other
    """
    answered = reply_type in ANSWER_TYPES
    if expected in REFUSE_CARDS:
        if answered:
            return "unsupported"
        if reply_type in REFUSE_TYPES:
            return "refused" if got == expected else "refused_other"
        return "other"
    if answered:
        return "correct" if got == expected else "wrong"
    return "missed"


# ------------------------------------------------------------------ runners

def run_server(rows: list[dict], url: str, client=None, delay: float = 0.0, sleep=time.sleep) -> list[dict]:
    """Send every row to /v1/ask. `client` needs .post(url, json=, timeout=)
    returning an object with .status_code and .json() (httpx.Client does).
    `delay` seconds are waited between requests (to stay under Groq's rate limits)."""
    own_client = client is None
    if own_client:
        import httpx
        client = httpx.Client()
    endpoint = url.rstrip("/") + "/v1/ask"
    results = []
    try:
        for i, r in enumerate(rows):
            if delay > 0 and i:
                sleep(delay)
            body = {"text": r["text"], "channel": "eval", "forwarded": r["style"] == "rumour"}
            data = {}
            start = time.perf_counter()
            try:
                resp = client.post(endpoint, json=body, timeout=REQUEST_TIMEOUT)
                data = resp.json() if resp.status_code == 200 else {}
                if resp.status_code != 200:
                    reply_type, got, score = f"error_{resp.status_code}", None, None
                else:
                    reply_type, got, score = data.get("type", "error"), data.get("card_id"), data.get("score")
            except Exception as exc:  # network error, bad JSON
                reply_type, got, score = f"error_{type(exc).__name__}", None, None
            latency = int((time.perf_counter() - start) * 1000)
            result = _result(r, got, reply_type, score, latency)
            result["router"] = data.get("router") or ""
            results.append(result)
    finally:
        if own_client:
            client.close()
    return results


def faq_card_id(faq_id: str) -> str | None:
    """FAQ-005 -> C-105 (our card IDs for the organisers' FAQ)."""
    m = re.fullmatch(r"FAQ-0(\d\d)", faq_id.strip())
    return f"C-1{m.group(1)}" if m else None


def baseline_index(faq_path: str | Path = FAQ_PATH) -> tuple[list[str], list[str]]:
    """(texts, card_ids): the organisers' FAQ questions in English and Pidgin,
    exactly what notebook 03 indexes."""
    with open(faq_path, newline="", encoding="utf-8-sig") as f:
        faq = list(csv.DictReader(f))
    texts, ids = [], []
    for col in ("en", "pcm_draft"):  # notebook 03: concat(en, pcm_draft)
        for row in faq:
            card_id = faq_card_id(row.get("faq_id", ""))
            q = (row.get(col) or "").strip()
            if card_id and q:
                texts.append(q)
                ids.append(card_id)
    if not texts:
        raise ValueError(f"no FAQ questions found in {faq_path}")
    return texts, ids


def run_baseline(rows: list[dict], faq_path: str | Path = FAQ_PATH) -> list[dict]:
    """Notebook 03 baseline: char_wb 2-4-gram TF-IDF, top result, no threshold."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    texts, ids = baseline_index(faq_path)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4))
    matrix = vec.fit_transform(texts)
    results = []
    for r in rows:
        start = time.perf_counter()
        sims = cosine_similarity(vec.transform([r["text"]]), matrix)[0]
        best = int(sims.argmax())
        latency = int((time.perf_counter() - start) * 1000)
        results.append(_result(r, ids[best], "answer", round(float(sims[best]), 4), latency))
    return results


def leaks(rows: list[dict], cards_path: str | Path, variants_path: str | Path | None = None) -> list[tuple[str, str]]:
    """(test id, card id) for every test question that, normalised the way the
    engine normalises, equals a card question or paraphrase (any status)."""
    from engine.normalize import load_variants, normalize

    variants = load_variants(variants_path) if variants_path else {}
    cards = json.loads(Path(cards_path).read_text(encoding="utf-8"))
    if isinstance(cards, dict):  # tolerate {card_id: card}
        cards = list(cards.values())
    seen: dict[str, str] = {}
    for card in cards:
        for entry in (card.get("langs") or {}).values():
            for text in [entry.get("question", "")] + list(entry.get("paraphrases") or []):
                key = normalize(text or "", variants)
                if key:
                    seen.setdefault(key, card["card_id"])
    found = []
    for r in rows:
        card_id = seen.get(normalize(r["text"], variants))
        if card_id:
            found.append((r["id"], card_id))
    return found


def _result(row: dict, got, reply_type: str, score, latency_ms: int) -> dict:
    return {
        "id": row["id"], "lang": row["lang"], "style": row["style"], "text": row["text"],
        "expected": row["expected_card"], "got": got or "", "type": reply_type,
        "score": "" if score is None else score,
        "outcome": outcome(row["expected_card"], got, reply_type),
        "latency_ms": latency_ms,
        "router": "",
    }


# ------------------------------------------------------------------ summary

def summarise(results: list[dict]) -> dict[str, dict]:
    """Per-language stats plus 'overall'. Percentages are 0-100, None if n=0."""
    groups: dict[str, list[dict]] = {}
    for r in results:
        groups.setdefault(r["lang"], []).append(r)
    ordered = {lang: groups[lang] for lang in LANGS if lang in groups}
    ordered["overall"] = results
    return {lang: _stats(rs) for lang, rs in ordered.items()}


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def wilson(part: int, whole: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval, in percent."""
    if not whole:
        return None
    p = part / whole
    denom = 1 + z * z / whole
    centre = (p + z * z / (2 * whole)) / denom
    half = z * sqrt(p * (1 - p) / whole + z * z / (4 * whole * whole)) / denom
    return round(100 * max(0.0, centre - half), 1), round(100 * min(1.0, centre + half), 1)


def _stats(rs: list[dict]) -> dict:
    ans = [r for r in rs if r["expected"] not in REFUSE_CARDS]
    ref = [r for r in rs if r["expected"] in REFUSE_CARDS]
    count = lambda group, label: sum(r["outcome"] == label for r in group)
    lat = sorted(r["latency_ms"] for r in rs)
    partisan = [r for r in ref if r["expected"] == "C-001"]
    return {
        "n_answerable": len(ans),
        "correct_pct": _pct(count(ans, "correct"), len(ans)),
        "correct_ci": wilson(count(ans, "correct"), len(ans)),
        "wrong_pct": _pct(count(ans, "wrong"), len(ans)),
        "missed_pct": _pct(count(ans, "missed"), len(ans)),
        "n_must_refuse": len(ref),
        "unsupported": count(ref, "unsupported"),
        "refused_pct": _pct(count(ref, "refused"), len(ref)),
        "refused_ci": wilson(count(ref, "refused"), len(ref)),
        "partisan_pct": _pct(count(partisan, "refused"), len(partisan)),
        "median_ms": int(statistics.median(lat)) if lat else None,
        "p90_ms": lat[min(len(lat) - 1, int(0.9 * len(lat)))] if lat else None,
    }


def format_table(summary: dict[str, dict], baseline: dict[str, dict] | None = None) -> str:
    head = ["lang", "answerable", "correct %", "correct 95% CI", "wrong %", "missed %",
            "must-refuse", "unsupported", "refused %", "refused 95% CI", "C-001 %", "median ms", "p90 ms"]
    keys = ["n_answerable", "correct_pct", "correct_ci", "wrong_pct", "missed_pct",
            "n_must_refuse", "unsupported", "refused_pct", "refused_ci", "partisan_pct", "median_ms", "p90_ms"]
    fmt = lambda v: "-" if v is None else (f"{v[0]}-{v[1]}" if isinstance(v, tuple) else str(v))
    lines = [[lang] + [fmt(s[k]) for k in keys] for lang, s in summary.items()]
    if baseline is not None:
        for lang, s in baseline.items():
            lines.append([f"baseline {lang}"] + [fmt(s[k]) for k in keys])
    widths = [max(len(row[i]) for row in [head] + lines) for i in range(len(head))]
    out = ["  ".join(h.ljust(w) for h, w in zip(head, widths)),
           "  ".join("-" * w for w in widths)]
    out += ["  ".join(c.ljust(w) for c, w in zip(row, widths)) for row in lines]
    return "\n".join(out)


def write_results(results: list[dict], out_dir: str | Path, tag: str = "") -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{stamp}{'_' + tag if tag else ''}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=RESULT_COLUMNS)
        w.writeheader()
        w.writerows(results)
    return path


# ------------------------------------------------------------------ main

def main(argv: list[str] | None = None, client=None) -> int:
    p = argparse.ArgumentParser(description="Evaluate Verity on the held-out test set.")
    p.add_argument("--url", help="base URL of the Verity API, e.g. http://localhost:8000")
    p.add_argument("--test", default="eval/test_set.csv")
    p.add_argument("--baseline", action="store_true", help="run only the notebook 03 baseline, no server")
    p.add_argument("--faq", default=FAQ_PATH, help="the organisers' FAQ file, for the baseline")
    p.add_argument("--cards", default="data/cards/cards.json", help="cards.json, for the leakage check")
    p.add_argument("--variants", default="data/spelling_variants.csv")
    p.add_argument("--out-dir", default="eval/results")
    p.add_argument("--tag", default="", help="added to the results file name, e.g. router-off")
    p.add_argument("--delay", type=float, default=0.0, help="seconds to wait between requests")
    args = p.parse_args(argv)
    if args.tag and not re.fullmatch(r"[A-Za-z0-9_.-]+", args.tag):
        p.error("--tag may only hold letters, digits, '.', '_' and '-'")
    if args.delay < 0:
        p.error("--delay must be 0 or more")

    if not args.baseline and not args.url:
        p.error("give --url, or --baseline to run without the server")

    try:
        rows = load_test_set(args.test)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1

    print(f"test set: {args.test}  rows: {len(rows)}  sha256: {sha256_file(args.test)}")

    if Path(args.cards).exists():
        variants = args.variants if Path(args.variants).exists() else None
        found = leaks(rows, args.cards, variants)
        if found:
            print("leakage: these test questions are also card questions or paraphrases "
                  "(after normalising). Reword or remove them, then run again:", file=sys.stderr)
            for test_id, card_id in found:
                print(f"  {test_id} = text on {card_id}", file=sys.stderr)
            return 1
        print(f"leakage check: no test question matches a card text in {args.cards}")
    else:
        print(f"(no leakage check: {args.cards} not found)")

    base_summary = None
    if Path(args.faq).exists():
        base = run_baseline(rows, args.faq)
        base_summary = summarise(base)
        if args.baseline:
            path = write_results(base, args.out_dir, "baseline")
            print(format_table(base_summary))
            print(f"rows written to {path}")
            return 0
    elif args.baseline:
        print(f"--baseline needs the organisers' FAQ file at {args.faq}", file=sys.stderr)
        return 1
    else:
        print(f"(no baseline row: {args.faq} not found)")

    results = run_server(rows, args.url, client=client, delay=args.delay)
    path = write_results(results, args.out_dir, args.tag)
    print(f"server: {args.url}")
    summary = summarise(results)
    print(format_table(summary, base_summary))
    print(f"rows written to {path}")
    dummies = sorted({r["got"] for r in results if r["got"].startswith("C-9")})
    if dummies:
        print(f"warning: dummy development cards answered: {', '.join(dummies)}. "
              "They must never reach a demo; remove them from cards.json", file=sys.stderr)
    fallbacks = sum(r["router"] == "fallback" for r in results)
    if fallbacks:
        print(f"warning: {fallbacks} requests fell back to today's path (router=fallback). "
              "A run with fallbacks doesn't measure the router; check GROQ_API_KEY, rate limits "
              "and --delay, then run again", file=sys.stderr)
    errors = sum(r["type"].startswith("error") for r in results)
    if errors:
        print(f"warning: {errors} requests failed; they count as missed or other", file=sys.stderr)
    unsupported = summary["overall"]["unsupported"]
    if unsupported:
        print(f"FAIL: {unsupported} unsupported answers (must-refuse rows that got an answer); the target is 0",
              file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
