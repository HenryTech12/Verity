"""Suggest FACTCHECK_THRESHOLD from a development set (like scripts/choose_threshold.py).

Usage:
    python scripts/choose_factcheck_threshold.py --dev tests/dev_factcheck.csv
        [--factchecks data/factchecks/factcheck_cards.json] [--statements data/inec_statements/statement_cards.json]
        [--cards-json tests/dev_claim_cards.json] [--include-drafts]

The development set has columns text,expected: an F-xxx or S-xxx card ID for a paraphrase of
that card's claim, or `none` for an unrelated rumour or a near miss (a different state, a
different official, the same topic but a different claim).

Suggested threshold = the highest score any `none` row gets against any claim card, plus 0.02.
Pointing someone to the wrong fact-check is worse than "we can't confirm this yet", so it errs
high; the script also prints how many paraphrases still pass. Scores are those the server uses:
the TF-IDF score of a match that also passes the coverage gate (engine.factchecks.MIN_COVERAGE).

Never tune on eval/factcheck_test.csv: it is frozen and only measures (eval/run_factcheck_eval.py).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.factchecks import FACTCHECK, STATEMENT, FactCheckMatcher, FactCheckStore, parse_claim_cards  # noqa: E402
from engine.normalize import load_variants  # noqa: E402

MARGIN = 0.02


def load_store(factchecks=None, statements=None, cards_json=None, include_drafts=False) -> FactCheckStore:
    cards = []
    if cards_json:
        data = json.loads(Path(cards_json).read_text(encoding="utf-8"))
        cards += parse_claim_cards(data.get("statements", []), STATEMENT)
        cards += parse_claim_cards(data.get("factchecks", []), FACTCHECK)
    else:
        from engine.factchecks import load_claim_cards

        cards += load_claim_cards(statements, STATEMENT) + load_claim_cards(factchecks, FACTCHECK)
    return FactCheckStore(cards, include_drafts=include_drafts)


def top(matcher: FactCheckMatcher, text: str):
    """The best claim match of either kind (card id, score), or (None, 0.0)."""
    found = [m for m in (matcher.best(text, STATEMENT), matcher.best(text, FACTCHECK)) if m is not None]
    if not found:
        return None, 0.0
    best = max(found, key=lambda m: m.score)
    return best.card.id, best.score


def score_rows(matcher: FactCheckMatcher, rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        card_id, score = top(matcher, row["text"])
        out.append({**row, "got": card_id, "score": score})
    return out


def suggest(scored: list[dict]) -> dict:
    nones = [r for r in scored if r["expected"] == "none"]
    positives = [r for r in scored if r["expected"] != "none"]
    worst = max(nones, key=lambda r: r["score"], default=None)
    threshold = min(1.0, round((worst["score"] if worst else 0.0) + MARGIN, 3))
    passing = [r for r in positives if r["got"] == r["expected"] and r["score"] >= threshold]
    wrong = [r for r in positives if r["got"] not in (None, r["expected"]) and r["score"] >= threshold]
    return {"threshold": threshold, "worst_none": worst, "positives": len(positives), "passing": len(passing),
            "wrong": wrong, "missed": [r for r in positives if r not in passing and r not in wrong]}


def read_dev(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = [{"text": r["text"].strip(), "expected": r["expected"].strip()} for r in csv.DictReader(fh)]
    return [r for r in rows if r["text"]]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dev", default=str(ROOT / "tests" / "dev_factcheck.csv"))
    parser.add_argument("--factchecks", default=str(ROOT / "data" / "factchecks" / "factcheck_cards.json"))
    parser.add_argument("--statements", default=str(ROOT / "data" / "inec_statements" / "statement_cards.json"))
    parser.add_argument("--cards-json", help="a combined JSON of development cards (tests/dev_claim_cards.json)")
    parser.add_argument("--variants", default=str(ROOT / "data" / "spelling_variants.csv"))
    parser.add_argument("--include-drafts", action="store_true")
    args = parser.parse_args(argv)

    store = load_store(args.factchecks, args.statements, args.cards_json, args.include_drafts)
    if not store.usable_cards():
        print("No usable claim cards: export some first (scripts/export_factchecks.py, scripts/export_statements.py).")
        return 1
    matcher = FactCheckMatcher(store, variants=load_variants(args.variants))
    rows = read_dev(args.dev)
    unknown = sorted({r["expected"] for r in rows if r["expected"] != "none" and r["expected"] not in store.cards})
    if unknown:
        print(f"warning: the dev set expects cards that aren't loaded: {', '.join(unknown)}")
    result = suggest(score_rows(matcher, rows))

    worst = result["worst_none"]
    if worst:
        print(f"Highest score for a `none` row: {worst['score']:.3f} ({worst['got']}) for {worst['text']!r}")
    print(f"Suggested FACTCHECK_THRESHOLD={result['threshold']:.3f}")
    print(f"Paraphrases that still reach their card: {result['passing']}/{result['positives']}")
    for r in result["wrong"]:
        print(f"  WRONG CARD at this threshold: {r['text']!r} -> {r['got']} ({r['score']:.3f}), expected {r['expected']}")
    for r in result["missed"]:
        print(f"  missed (C-002/C-000 instead): {r['text']!r} -> {r['got'] or 'nothing'} ({r['score']:.3f}), "
              f"expected {r['expected']}")
    if result["wrong"]:
        print("Some paraphrases reach the WRONG card: add near misses to the dev set or fix the cards' paraphrases.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
