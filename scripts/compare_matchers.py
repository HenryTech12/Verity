"""Compare matcher v0 (TF-IDF) with matcher v1 base models, on development data only.

    python scripts/compare_matchers.py --cards data/cards/dev_cards.json --include-drafts
    python scripts/compare_matchers.py --cards data/cards/cards.json --include-drafts \
        --models intfloat/multilingual-e5-small sentence-transformers/LaBSE

For each matcher it reports, on the cards you give it:
- hold-one-out: each paraphrase is removed from the index in turn and asked as a
  question (no language given, as in production). Top-1 card accuracy.
- off-topic separation: the highest score any off-topic question
  (tests/dev_offtopic.csv) gets against an answer card. THRESHOLD = that + 0.01,
  the same rule as scripts/choose_threshold.py.
- at that THRESHOLD: how many held-out paraphrases are answered correctly
  ("recall"), and how many get a WRONG card (the number that matters most).
- milliseconds per question.

Choose the base model from these numbers. The frozen test set is NOT used here.
Once, at the very end, after the choice is made and THRESHOLD is set:

    python scripts/compare_matchers.py ... --final-test eval/test_set.csv --matcher embed \
        --models <chosen model> --threshold <THRESHOLD>

which scores that one matcher on the test set (the matcher alone: no language
detector or rumour sorter) and writes the result to eval/results/.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.cards import NOT_OUR_AREA, CardStore  # noqa: E402
from engine.match import Matcher  # noqa: E402
from engine.normalize import load_variants, normalize  # noqa: E402

DEFAULT_MODELS = (
    "intfloat/multilingual-e5-small",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "sentence-transformers/LaBSE",
)
REFUSE_CARDS = {"C-000", NOT_OUR_AREA}


def make_matcher(kind: str, model: str | None, store: CardStore, variants: dict, exclude: set | None = None):
    if kind == "tfidf":
        return Matcher(store, variants=variants, exclude=exclude)
    from engine.match_embed import EmbeddingMatcher

    return EmbeddingMatcher(store, variants=variants, exclude=exclude, model=model)


def hold_one_out(kind, model, store, variants) -> list[dict]:
    rows = []
    for lang in store.languages():
        for card, entry in store.usable_entries(lang):
            if card.kind == "cant_confirm":
                continue
            for para in entry.paraphrases:
                key = (card.card_id, lang, normalize(para, variants))
                m = make_matcher(kind, model, store, variants, exclude={key}).best(para)
                rows.append({"lang": lang, "text": para, "expected": card.card_id, "got": m.card_id if m else None,
                             "score": m.score if m else 0.0})
    return rows


def offtopic_top(matcher, store, offtopic: list[str]) -> float:
    scores = []
    for text in offtopic:
        m = matcher.best(text)
        if m is not None and store.card(m.card_id).kind == "answer":
            scores.append(m.score)
    return max(scores) if scores else 0.0


def compare_one(kind, model, store, variants, offtopic) -> dict:
    t0 = time.perf_counter()
    matcher = make_matcher(kind, model, store, variants)
    build_s = time.perf_counter() - t0
    loo = hold_one_out(kind, model, store, variants)
    threshold = round(offtopic_top(matcher, store, offtopic) + 0.01, 3)
    timings = []
    for text in [r["text"] for r in loo[:50]] or offtopic[:20] or ["test"]:
        if kind != "tfidf":  # time a real encoding, not a cache hit from the hold-one-out runs
            from engine import match_embed

            match_embed._vectors.pop((model, normalize(text, variants)), None)
        t = time.perf_counter()
        matcher.best(text)
        timings.append((time.perf_counter() - t) * 1000)
    n = len(loo)
    top1 = sum(r["got"] == r["expected"] for r in loo)
    answered_right = sum(r["got"] == r["expected"] and r["score"] >= threshold for r in loo)
    answered_wrong = sum(r["got"] != r["expected"] and r["got"] not in REFUSE_CARDS and r["score"] >= threshold
                         for r in loo)
    by_lang = {}
    for lang in sorted({r["lang"] for r in loo}):
        rs = [r for r in loo if r["lang"] == lang]
        by_lang[lang] = round(100 * sum(r["got"] == r["expected"] for r in rs) / len(rs), 1)
    return {
        "matcher": kind if kind == "tfidf" else model,
        "held_out_paraphrases": n,
        "top1_pct": round(100 * top1 / n, 1) if n else None,
        "top1_by_lang": by_lang,
        "threshold": threshold,
        "recall_at_threshold_pct": round(100 * answered_right / n, 1) if n else None,
        "wrong_answers_at_threshold": answered_wrong,
        "ms_per_question": round(statistics.median(timings), 1),
        "build_seconds": round(build_s, 1),
    }


def final_test(matcher, rows: list[dict], threshold: float) -> dict:
    """The matcher alone on the frozen test set, with run_eval's outcome rules."""
    out = {}
    for r in rows:
        m = matcher.best(r["text"])
        refused = m is None or m.score < threshold or m.card_id == NOT_OUR_AREA
        exp = r["expected_card"]
        if exp in REFUSE_CARDS:
            outcome = "refused" if refused else "unsupported"
        else:
            outcome = "missed" if refused else ("correct" if m.card_id == exp else "wrong")
        for key in (r["lang"], "overall"):
            out.setdefault(key, {}).setdefault(outcome, 0)
            out[key][outcome] += 1
    return out


def print_table(results: list[dict]) -> None:
    head = ["matcher", "held-out", "top-1 %", "by lang", "THRESHOLD", "recall %", "WRONG", "ms/q"]
    lines = [[r["matcher"], str(r["held_out_paraphrases"]), str(r["top1_pct"]),
              " ".join(f"{k}={v}" for k, v in r["top1_by_lang"].items()), str(r["threshold"]),
              str(r["recall_at_threshold_pct"]), str(r["wrong_answers_at_threshold"]), str(r["ms_per_question"])]
             for r in results]
    widths = [max(len(x[i]) for x in [head] + lines) for i in range(len(head))]
    for row in [head, ["-" * w for w in widths]] + lines:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)))


def write_results(name: str, payload: dict) -> Path:
    out = ROOT / "eval" / "results"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cards", default="data/cards/cards.json")
    p.add_argument("--offtopic", default="tests/dev_offtopic.csv")
    p.add_argument("--variants", default="data/spelling_variants.csv")
    p.add_argument("--include-drafts", action="store_true")
    p.add_argument("--models", nargs="*", default=list(DEFAULT_MODELS))
    p.add_argument("--no-tfidf", action="store_true")
    p.add_argument("--final-test", help="frozen test set: run ONCE, after the model and THRESHOLD are chosen")
    p.add_argument("--matcher", choices=("tfidf", "embed"), help="with --final-test: which matcher")
    p.add_argument("--threshold", type=float, help="with --final-test: THRESHOLD chosen on development data")
    a = p.parse_args(argv)

    store = CardStore.from_file(a.cards, include_drafts=a.include_drafts)
    variants = load_variants(a.variants)
    with open(a.offtopic, newline="", encoding="utf-8") as f:
        offtopic = [r["text"] for r in csv.DictReader(f) if r.get("text")]

    if a.final_test:
        if not a.matcher or a.threshold is None or (a.matcher == "embed" and len(a.models) != 1):
            p.error("--final-test needs --matcher, --threshold and (for embed) exactly one --models")
        model = a.models[0] if a.matcher == "embed" else None
        with open(a.final_test, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        print("FINAL TEST on the frozen test set: run this once, after choosing. Do not tune on it.")
        result = final_test(make_matcher(a.matcher, model, store, variants), rows, a.threshold)
        for key, counts in result.items():
            print(f"  {key:8s} " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        print(f"written: {write_results('matcher_final', {'matcher': a.matcher, 'model': model, 'threshold': a.threshold, 'cards': a.cards, 'result': result})}")
        return 0

    print(f"cards: {a.cards} ({', '.join(store.languages()) or 'no usable cards'})   off-topic questions: {len(offtopic)}")
    runs = ([] if a.no_tfidf else [("tfidf", None)]) + [("embed", m) for m in a.models]
    results = []
    for kind, model in runs:
        print(f"... {kind if kind == 'tfidf' else model}", flush=True)
        results.append(compare_one(kind, model, store, variants, offtopic))
    print()
    print_table(results)
    if results and not results[0]["held_out_paraphrases"]:
        print("\nNo paraphrases to hold out: add paraphrases to the cards (or use the dev cards).")
    print(f"\nwritten: {write_results('matcher_compare', {'cards': a.cards, 'results': results})}")
    print("Pick the model with the fewest WRONG answers first, then the highest recall; then run "
          "scripts/choose_threshold.py --matcher embed with EMBED_MODEL set to it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
