"""Train the text language detector (Models and data tab, model 2; owner Henry).

    python training/download_data.py            # FLORES-200 and (optionally) NaijaSenti
    python training/train_langid.py             # train, evaluate, write the report
    python training/train_langid.py --save      # also write models/langid.joblib if it passes
    python training/train_langid.py --plus      # research variant with NaijaSenti (never deployed)

Training data (default model):
- FLORES-200: English, Yoruba, Hausa and Igbo (data/external/flores/<code>.txt)
- Eng-PidginEdu: English and Pidgin pairs (data/external/eng_pidginedu.csv)
- the organisers' FAQ questions in all five languages
- every card question and paraphrase, under its language (data/cards/cards.json)
plus, on the training side only, Yoruba copies without tone marks and short
fragments of 2 to 6 words, because real messages are short.

The research variant (--plus) adds NaijaSenti/AfriSenti tweets with @usernames
and links removed. Their licence forbids commercial use and use by state actors
without the creators' approval, so it is saved as models/langid-plus.joblib and
is never the deployed model.

Each source is split 90/10 by group (one sentence's translations, one card, one
FAQ row stay on one side). The model ships only if it is at least 95% accurate on
full sentences in every language. Short-message accuracy is reported separately.
The frozen test set is read only for the final report (--test), never for tuning.
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CARDS_PATH,
    EXTERNAL,
    FAQ_PATH,
    ROOT,
    SEED,
    read_cards,
    read_faq,
    split_by_group,
    strip_marks,
    write_report,
)

from engine import LANGS  # noqa: E402
from engine.langid import LanguageDetector, prepare  # noqa: E402

SHIP_ACCURACY = 0.95
MIN_HELD_OUT = 50  # held-out full sentences per language needed before a model can pass
FLORES_FILES = {"en": "eng_Latn.txt", "yo": "yor_Latn.txt", "ha": "hau_Latn.txt", "ig": "ibo_Latn.txt"}
NAIJASENTI_FILES = {"ha": "hau.txt", "ig": "ibo.txt", "pcm": "pcm.txt", "yo": "yor.txt"}
FAQ_COLUMNS = {"en": "en", "pcm": "pcm_draft", "ha": "ha", "yo": "yo", "ig": "ig"}
URL = re.compile(r"https?://\S+|www\.\S+")
HANDLE = re.compile(r"@\w+")


# ------------------------------------------------------------------ sources

def from_faq(path: Path = FAQ_PATH) -> list[dict]:
    items = []
    for row in read_faq(path):
        for lang, col in FAQ_COLUMNS.items():
            text = (row.get(col) or "").strip()
            if text:
                items.append({"text": text, "lang": lang, "group": f"faq:{row['faq_id']}", "source": "faq"})
    return items


def from_cards(path: Path = CARDS_PATH) -> list[dict]:
    items = []
    for card in read_cards(path):
        for lang, entry in (card.get("langs") or {}).items():
            if lang not in LANGS:
                continue
            for text in [entry.get("question", "")] + list(entry.get("paraphrases") or []):
                if text and text.strip():
                    items.append({"text": text.strip(), "lang": lang, "group": f"card:{card['card_id']}",
                                  "source": "cards"})
    return items


def from_flores(folder: Path = EXTERNAL / "flores") -> list[dict]:
    items = []
    for lang, name in FLORES_FILES.items():
        path = folder / name
        if not path.is_file():
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
            if line.strip():
                # the same sentence id in every language = one group, so translations stay together
                items.append({"text": line.strip(), "lang": lang, "group": f"flores:{i}", "source": "flores"})
    return items


def from_pidginedu(path: Path = EXTERNAL / "eng_pidginedu.csv") -> list[dict]:
    """Eng-PidginEdu pairs. Accepts columns english/pidgin (or en/pcm)."""
    if not path.is_file():
        return []
    items = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.DictReader(f)):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            en = row.get("english") or row.get("en")
            pcm = row.get("pidgin") or row.get("pcm")
            for lang, text in (("en", en), ("pcm", pcm)):
                if text:
                    items.append({"text": text, "lang": lang, "group": f"pidginedu:{i}", "source": "pidginedu"})
    return items


def from_naijasenti(folder: Path = EXTERNAL / "naijasenti") -> list[dict]:
    """Research variant only. Usernames and links are removed before use."""
    items = []
    for lang, name in NAIJASENTI_FILES.items():
        path = folder / name
        if not path.is_file():
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
            text = " ".join(HANDLE.sub(" ", URL.sub(" ", line)).split())
            if len(text.split()) >= 2:
                items.append({"text": text, "lang": lang, "group": f"naijasenti:{lang}:{i}", "source": "naijasenti"})
    return items


# ------------------------------------------------------------------ augmentation

def fragments(text: str, rng: random.Random, n: int = 1) -> list[str]:
    words = text.split()
    if len(words) < 4:
        return []
    out = []
    for _ in range(n):
        size = rng.randint(2, min(6, len(words) - 1))
        start = rng.randint(0, len(words) - size)
        out.append(" ".join(words[start:start + size]))
    return out


def augment(items: list[dict], rng: random.Random) -> list[dict]:
    extra = []
    for it in items:
        if it["lang"] == "yo":
            bare = strip_marks(it["text"])
            if bare != it["text"]:
                extra.append({**it, "text": bare, "source": it["source"] + "+no_marks"})
        for frag in fragments(it["text"], rng):
            extra.append({**it, "text": frag, "source": it["source"] + "+fragment"})
    return items + extra


# ------------------------------------------------------------------ model

def build_pipeline(seed: int = SEED):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline

    return Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 5), sublinear_tf=True, preprocessor=prepare)),
        ("clf", LogisticRegression(max_iter=2000, C=10.0, random_state=seed)),
    ])


def train(items: list[dict], seed: int = SEED) -> LanguageDetector:
    pipe = build_pipeline(seed)
    pipe.fit([it["text"] for it in items], [it["lang"] for it in items])
    return LanguageDetector(pipe)


def evaluate(detector: LanguageDetector, items: list[dict]) -> dict:
    """Accuracy per language, the confusion counts, and (confidence, right) pairs."""
    per = defaultdict(lambda: [0, 0])
    confusion: Counter = Counter()
    scored = []
    for it in items:
        got, conf = detector.detect(it["text"])
        right = got == it["lang"]
        per[it["lang"]][0] += right
        per[it["lang"]][1] += 1
        confusion[(it["lang"], got)] += 1
        scored.append((conf or 0.0, right))
    accuracy = {lang: round(ok / n, 4) for lang, (ok, n) in sorted(per.items())}
    total = sum(n for _, n in per.values())
    overall = round(sum(ok for ok, _ in per.values()) / total, 4) if total else None
    return {
        "n": {lang: n for lang, (_, n) in sorted(per.items())},
        "accuracy": accuracy,
        "overall": overall,
        "confusion": {f"{a}->{b}": c for (a, b), c in sorted(confusion.items(), key=str) if a != b},
        "_scored": scored,
    }


def suggest_lang_min(scored: list[tuple[float, bool]], target: float = 0.97) -> float | None:
    """Lowest confidence cut-off at which the answers kept are at least `target` accurate.
    Taken from held-out data only, never from the test set."""
    for cut in [i / 100 for i in range(30, 100)]:
        kept = [right for conf, right in scored if conf >= cut]
        if kept and sum(kept) / len(kept) >= target:
            return cut
    return None


def read_test_set(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{"text": r["text"], "lang": r["lang"]} for r in csv.DictReader(f) if r.get("text")]


# ------------------------------------------------------------------ main

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Train the Verity text language detector.")
    p.add_argument("--plus", action="store_true", help="research variant with NaijaSenti (never deployed)")
    p.add_argument("--save", action="store_true", help="write the model file if it passes the ship rule")
    p.add_argument("--force", action="store_true", help="write the model file even if it fails (not for the demo)")
    p.add_argument("--out", help="model path (default models/langid.joblib, or models/langid-plus.joblib)")
    p.add_argument("--test", default=str(ROOT / "eval/test_set.csv"), help="frozen test set, report only")
    p.add_argument("--cards", default=str(CARDS_PATH))
    p.add_argument("--seed", type=int, default=SEED)
    args = p.parse_args(argv)

    sources = {
        "faq": from_faq(),
        "cards": from_cards(Path(args.cards)),
        "flores": from_flores(),
        "pidginedu": from_pidginedu(),
    }
    if args.plus:
        sources["naijasenti"] = from_naijasenti()
    for name, items in sources.items():
        counts = Counter(it["lang"] for it in items)
        print(f"{name:11s} {len(items):6d}  " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if not sources["flores"] or not sources["pidginedu"]:
        print("warning: FLORES-200 or Eng-PidginEdu is missing (run training/download_data.py). "
              "A model trained without them will not pass the ship rule.", file=sys.stderr)

    rng = random.Random(args.seed)
    train_items, test_items = [], []
    for items in sources.values():
        tr, te = split_by_group(items, 0.1, args.seed)
        train_items += tr
        test_items += te
    train_items = augment(train_items, rng)
    if len({it["lang"] for it in train_items}) < 2:
        print("Not enough data to train.", file=sys.stderr)
        return 1

    detector = train(train_items, args.seed)
    full = evaluate(detector, test_items)
    short_items = [{**it, "text": frag} for it in test_items for frag in fragments(it["text"], rng)]
    short = evaluate(detector, short_items)
    lang_min = suggest_lang_min(full.pop("_scored") + short.pop("_scored"))

    report = {
        "model": "langid-plus" if args.plus else "langid",
        "seed": args.seed,
        "sources": {k: len(v) for k, v in sources.items()},
        "train_size": len(train_items),
        "held_out_full_sentences": full,
        "held_out_short_messages": short,
        "suggested_lang_min": lang_min,
    }
    test_path = Path(args.test)
    if test_path.is_file():
        frozen = evaluate(detector, read_test_set(test_path))
        frozen.pop("_scored")
        report["frozen_test_set"] = frozen

    languages = [lang for lang in LANGS if lang in full["accuracy"]]
    too_few = [lang for lang in languages if full["n"][lang] < MIN_HELD_OUT]
    passes = bool(languages) and not too_few and all(full["accuracy"][lang] >= SHIP_ACCURACY for lang in languages)
    report["too_few_held_out"] = too_few
    report["ships"] = passes and not args.plus

    print("\nheld-out full sentences:", full["accuracy"], "overall", full["overall"])
    print("held-out short messages (target, not a rule):", short["accuracy"], "overall", short["overall"])
    print("most common confusions:", dict(sorted(full["confusion"].items(), key=lambda kv: -kv[1])[:6]))
    if "frozen_test_set" in report:
        print("frozen test set (report only):", report["frozen_test_set"]["accuracy"])
    print(f"suggested LANG_MIN (held-out, 97% of kept answers right): {lang_min}")
    verdict = "passes" if passes else "does NOT pass"
    if too_few:
        print(f"too little held-out data to judge (< {MIN_HELD_OUT} sentences): {', '.join(too_few)}")
    print(f"ship rule (>= {SHIP_ACCURACY:.0%} per language on >= {MIN_HELD_OUT} held-out sentences): {verdict}")
    print(f"report: {write_report(report['model'], report)}")

    if args.save or args.force:
        out = Path(args.out or ROOT / ("models/langid-plus.joblib" if args.plus else "models/langid.joblib"))
        if passes or args.force:
            detector.save(out)
            print(f"model written to {out}")
        else:
            print("model not written: it does not pass the ship rule (use --force only for experiments)")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
