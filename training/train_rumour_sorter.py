"""Train the rumour sorter (Models and data tab, model 3; owner Henry, labels Yusuf and Muiz).

    python training/train_rumour_sorter.py --make-template   # writes data/training/claims_relabelled.csv
    # Yusuf and Muiz fill labeller_1 and labeller_2 for all 300 posts, then agree the `class` column
    python training/train_rumour_sorter.py                   # train, evaluate, write the report
    python training/train_rumour_sorter.py --save            # also write models/rumour_sorter.joblib if it passes

Classes: process_question, event_claim, off_topic_or_partisan.
Training data:
- event claims and the rest: the organisers' 300 claims, relabelled into these classes
  (their true/false labels are kept only for analysis and never used)
- process_question: every card question and paraphrase, and the organisers' FAQ questions
- off_topic_or_partisan: tests/dev_offtopic.csv and the C-001 paraphrases

Split before training: the claims 80/20 by sentence template (place names removed), cards and FAQ rows by card,
off-topic rows one by one. The frozen test set is never used.

Model: logistic regression on TF-IDF features (words 1-2 and characters 2-5). The
spec prefers the matcher's sentence embeddings; switch the features once matcher
v1 is in. Ships only if, on the held-out 20%, no event claim would reach an
answer card (unsure calls count as event claims) and the share of process
questions kept for the matcher stays high (reported, not a fixed rule).
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CARDS_PATH, FAQ_PATH, ROOT, SEED, read_cards, read_claims, read_faq, split_by_group, write_report  # noqa: E402

from engine.triage import CLASSES, EVENT, OFF_TOPIC, PROCESS, RumourSorter, route  # noqa: E402

LABELS_PATH = ROOT / "data/training/claims_relabelled.csv"
TEMPLATE_COLUMNS = ["claim_id", "language", "channel", "text", "original_label", "labeller_1", "labeller_2", "class"]
OFFTOPIC_PATH = ROOT / "tests/dev_offtopic.csv"


# ------------------------------------------------------------------ labels

PLACE = re.compile(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)? LGA-\d+\b")


def claim_template(text: str) -> str:
    """The claim with its place name removed. The 300 claims are about 21 sentences repeated
    for different places, so they are split by this, never by claim_id: a held-out claim
    must not have a twin in training that differs only in the state or LGA."""
    return PLACE.sub("<PLACE>", text.strip())


def make_template(path: Path = LABELS_PATH) -> int:
    if path.exists():
        print(f"{path} already exists; not overwriting it.", file=sys.stderr)
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TEMPLATE_COLUMNS)
        w.writeheader()
        for c in read_claims():
            w.writerow({"claim_id": c["claim_id"], "language": c.get("language", ""), "channel": c.get("channel", ""),
                        "text": c["text"], "original_label": c.get("label", "")})
    print(f"wrote {path}: fill labeller_1 and labeller_2 with one of {', '.join(CLASSES)}, "
          "then agree the final `class` column together.")
    return 0


def read_labels(path: Path = LABELS_PATH) -> tuple[list[dict], list[str]]:
    """(labelled items, problems). Rows without an agreed class are skipped and counted."""
    items, problems, unlabelled, disagreements = [], [], 0, 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            label = (row.get("class") or "").strip()
            if row.get("labeller_1") and row.get("labeller_2") and row["labeller_1"] != row["labeller_2"]:
                disagreements += 1
            if not label:
                unlabelled += 1
                continue
            if label not in CLASSES:
                problems.append(f"row {n}: class {label!r} is not one of {', '.join(CLASSES)}")
                continue
            items.append({"text": row["text"], "label": label, "group": f"claim:{claim_template(row['text'])}",
                          "source": "claims", "lang": row.get("language", "")})
    if unlabelled:
        problems.append(f"{unlabelled} rows have no agreed class yet (skipped)")
    if disagreements:
        print(f"labellers disagreed on {disagreements} rows (settled in `class`)")
    return items, problems


def process_items(cards_path: Path = CARDS_PATH) -> list[dict]:
    items = []
    for row in read_faq(FAQ_PATH):
        for col in ("en", "pcm_draft"):
            if (row.get(col) or "").strip():
                group = "card:C-1" + row["faq_id"][-2:]
                items.append({"text": row[col].strip(), "label": PROCESS, "group": group, "source": "faq"})
    for card in read_cards(cards_path):
        label = OFF_TOPIC if card.get("kind") == "not_our_area" else PROCESS
        if card.get("kind") == "cant_confirm":
            continue
        for entry in (card.get("langs") or {}).values():
            for text in [entry.get("question", "")] + list(entry.get("paraphrases") or []):
                if text and text.strip():
                    items.append({"text": text.strip(), "label": label, "group": f"card:{card['card_id']}",
                                  "source": "cards"})
    return items


def offtopic_items(path: Path = OFFTOPIC_PATH) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [{"text": r["text"], "label": OFF_TOPIC, "group": f"offtopic:{i}", "source": "offtopic"}
            for i, r in enumerate(rows) if r.get("text")]


# ------------------------------------------------------------------ model

def build_pipeline(seed: int = SEED):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    features = FeatureUnion([
        ("words", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), lowercase=True, sublinear_tf=True)),
        ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), lowercase=True, sublinear_tf=True)),
    ])
    return Pipeline([("features", features),
                     ("clf", LogisticRegression(max_iter=2000, C=5.0, class_weight="balanced", random_state=seed))])


def train(items: list[dict], seed: int = SEED) -> RumourSorter:
    pipe = build_pipeline(seed)
    pipe.fit([it["text"] for it in items], [it["label"] for it in items])
    return RumourSorter(pipe)


def evaluate(sorter: RumourSorter, items: list[dict]) -> dict:
    """Routes held-out items as the pipeline would (unsure -> event_claim)."""
    confusion: Counter = Counter()
    leaks = []
    for it in items:
        routed = route(*sorter.classify(it["text"]))
        confusion[(it["label"], routed)] += 1
        if it["label"] == EVENT and routed == PROCESS:
            leaks.append(it["text"])
    n = Counter(it["label"] for it in items)
    kept = confusion[(PROCESS, PROCESS)]
    return {
        "n": dict(n),
        "routing": {f"{a}->{b}": c for (a, b), c in sorted(confusion.items())},
        "event_claims_reaching_matcher": len(leaks),
        "event_claims_reaching_matcher_examples": leaks[:10],
        "process_questions_kept_pct": round(100 * kept / n[PROCESS], 1) if n[PROCESS] else None,
    }


# ------------------------------------------------------------------ main

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Train the Verity rumour sorter.")
    p.add_argument("--make-template", action="store_true", help="write the labelling sheet for the 300 claims")
    p.add_argument("--labels", default=str(LABELS_PATH))
    p.add_argument("--cards", default=str(CARDS_PATH))
    p.add_argument("--save", action="store_true", help="write the model file if it passes the ship rule")
    p.add_argument("--out", default=str(ROOT / "models/rumour_sorter.joblib"))
    p.add_argument("--seed", type=int, default=SEED)
    args = p.parse_args(argv)

    if args.make_template:
        return make_template(Path(args.labels))
    if not Path(args.labels).is_file():
        print(f"{args.labels} is missing: run with --make-template and label the claims first.", file=sys.stderr)
        return 1
    claims, problems = read_labels(Path(args.labels))
    for problem in problems:
        print(problem, file=sys.stderr)
    if not claims or not any(c["label"] == EVENT for c in claims):
        print("No labelled event claims yet: nothing to train on.", file=sys.stderr)
        return 1

    sources = {"claims": claims, "process": process_items(Path(args.cards)), "offtopic": offtopic_items()}
    train_items, test_items = [], []
    for name, items in sources.items():
        tr, te = split_by_group(items, 0.2, args.seed)
        train_items += tr
        test_items += te
        print(f"{name:9s} train {len(tr):4d}  held out {len(te):4d}  " +
              ", ".join(f"{k}={v}" for k, v in sorted(Counter(i["label"] for i in items).items())))
    if len({it["label"] for it in train_items}) < len(CLASSES):
        print(f"Every class needs training examples: {', '.join(CLASSES)}.", file=sys.stderr)
        return 1

    sorter = train(train_items, args.seed)
    held = evaluate(sorter, test_items)
    passes = held["event_claims_reaching_matcher"] == 0
    report = {"model": "rumour_sorter", "seed": args.seed, "features": "tfidf",
              "sources": {k: len(v) for k, v in sources.items()}, "held_out": held, "ships": passes}

    print("\nheld-out routing (unsure counts as event_claim):", held["routing"])
    print(f"event claims that would reach the matcher: {held['event_claims_reaching_matcher']} (must be 0)")
    for text in held["event_claims_reaching_matcher_examples"]:
        print(f"  {text}")
    print(f"process questions kept for the matcher: {held['process_questions_kept_pct']}%")
    print(f"ship rule: {'passes' if passes else 'does NOT pass'}")
    print(f"report: {write_report('rumour_sorter', report)}")

    if args.save:
        if not passes:
            print("model not written: an event claim would reach the matcher")
            return 1
        sorter.save(args.out)
        print(f"model written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
