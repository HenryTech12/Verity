"""Add extra question wordings to cards in data/cards/cards.csv.

Reads a CSV of new wordings (card_id, lang, wording) and appends each one to the
matching card's paraphrases, skipping wordings the card already has. It refuses
any wording that is already on a different card, so no wording points to two
answers. Line endings and column order of cards.csv are kept.

    python scripts/add_wordings.py --wordings data/cards/drafts/new_wordings.csv
    python scripts/add_wordings.py --wordings ... --check   # report only
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

CARDS = Path("data/cards/cards.csv")


def norm(text: str) -> str:
    return " ".join(text.lower().split()).strip(" ?!.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wordings", required=True, type=Path)
    ap.add_argument("--cards", default=CARDS, type=Path)
    ap.add_argument("--check", action="store_true", help="report, change nothing")
    args = ap.parse_args(argv)

    with args.cards.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    by_key = {(r["card_id"], r["lang"]): r for r in rows}
    owner: dict[tuple[str, str], str] = {}
    for r in rows:
        texts = [r["question"]] + r["paraphrases"].split("|")
        for t in texts:
            if t.strip():
                owner.setdefault((r["lang"], norm(t)), r["card_id"])

    added = skipped = 0
    problems: list[str] = []
    with args.wordings.open(encoding="utf-8", newline="") as f:
        for n, w in enumerate(csv.DictReader(f), start=2):
            cid, lang, text = w["card_id"].strip(), w["lang"].strip(), w["wording"].strip()
            if not text:
                continue
            if "|" in text:
                problems.append(f"line {n}: wording contains '|': {text}")
                continue
            row = by_key.get((cid, lang))
            if row is None:
                problems.append(f"line {n}: no card {cid} in {lang}")
                continue
            key = (lang, norm(text))
            if key in owner:
                if owner[key] != cid:
                    problems.append(f"line {n}: '{text}' is already on {owner[key]}, not {cid}")
                else:
                    skipped += 1
                continue
            owner[key] = cid
            row["paraphrases"] = "|".join(p for p in [row["paraphrases"], text] if p)
            added += 1

    for p in problems:
        print(p, file=sys.stderr)
    print(f"{added} wordings added, {skipped} already there, {len(problems)} problems")
    if problems:
        return 1
    if not args.check:
        with args.cards.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n")
            w.writeheader()
            w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
