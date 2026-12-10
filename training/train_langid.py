"""Train the text language detector (Models and data tab, model 2; owner Henry, data: Muiz).

    python training/download_langid_data.py --all   # Eng-PidginEdu, Wikipedia, FLORES+ (test only)
    python training/train_langid.py                 # train, evaluate, write the report
    python training/train_langid.py --save          # also write models/langid.joblib if it passes
    python training/train_langid.py --plus          # research variant with NaijaSenti (never deployed)

Training data (default model), agreed 9 Dec 2026:
- Eng-PidginEdu: English and Pidgin pairs (data/external/eng_pidginedu.csv),
  a seeded sample of MAX_PIDGINEDU_PAIRS so English and Pidgin don't swamp the rest
- Wikipedia: Yoruba, Hausa and Igbo sentences (data/external/wikipedia/<lang>.txt)
- the organisers' FAQ questions in all five languages
- every card question and paraphrase, under its language (data/cards/cards.json)
plus, on the training side only, Yoruba copies without tone marks and short
fragments of 2 to 6 words, because real messages are short.

FLORES+ is TEST ONLY. Its card says it "should not be used as training data",
and we agreed to keep its contents out of the training data. It is read from
data/external/flores_test/ for a separate, independent score (English, Yoruba,
Hausa, Igbo; FLORES+ has no Pidgin), and any training sentence that matches a
FLORES+ sentence is dropped before training.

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
MAX_PIDGINEDU_PAIRS = 8000  # Eng-PidginEdu has ~26k pairs; Wikipedia gives ~5k per language
WIKI_FILES = {"yo": "yo.txt", "ha": "ha.txt", "ig": "ig.txt"}
WIKI_BLOCK = 15  # download_langid_data.py takes up to 15 consecutive sentences per article
FLORES_TEST_FILES = {"en": "en.txt", "yo": "yo.txt", "ha": "ha.txt", "ig": "ig.txt"}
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


# -- cleaning (chosen 9 Dec 2026 after reading held-out errors with --show-errors:
# the "Igbo" Wikipedia lines the model "missed" were mostly English, Spanish, book
# titles and list items, i.e. wrong labels. Held-out data is development data;
# FLORES+ and the frozen test set were not used to choose these rules.)

_FOREIGN_COMMON = frozenset(
    # English
    "the of and to in is was for on that with as by at from his her are were it this an be which or has had have "
    "not but they their its also who one after first many up off all more most our your we you he she my so if can "
    "will would there when what into out over about than then these those some been being do does did no only other "
    "such how why where while because should could may must".split()
    # Spanish / French / Italian, seen in the Igbo held-out errors
    + "el la los las de del se en con un una por para y que le les des du et est sur dans di il della che".split()
)
_CITATION = re.compile(r"\(\d{4}\)|\b(19|20)\d\d\b.*\d|journal of|et al\.?|\bp\.\s*\d|\bv\.\s", re.I)
_WIKI_JUNK = re.compile(r"^\w{2,3}:|#|\[|\]")


def mostly_foreign(text: str, share: float = 0.25) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower())
    return bool(words) and sum(w in _FOREIGN_COMMON for w in words) / len(words) > share


def digit_share(text: str) -> float:
    return sum(ch.isdigit() for ch in text) / max(1, len(text))


def usable_wiki_line(text: str) -> bool:
    """A full sentence in the labelled language, not a title, list item, link or quote in another language."""
    t = text.strip()
    return (len(t.split()) >= 4 and t[-1:] in ".!?" and not _WIKI_JUNK.search(t)
            and digit_share(t) <= 0.15 and not mostly_foreign(t))


def usable_pair(en: str, pcm: str) -> bool:
    """Drop untranslated rows and citation/reference lines from Eng-PidginEdu."""
    if len(en.split()) < 4 or len(pcm.split()) < 4:
        return False
    if overlap_key(en) == overlap_key(pcm):
        return False
    return not any(_CITATION.search(t) or digit_share(t) > 0.1 for t in (en, pcm))


DROPPED: Counter = Counter()  # how many lines each cleaning rule removed, for the report


def from_wikipedia(folder: Path = EXTERNAL / "wikipedia") -> list[dict]:
    """Yoruba, Hausa and Igbo Wikipedia sentences, one per line. Consecutive lines
    mostly come from one article, so blocks of WIKI_BLOCK lines form one group and
    an article's sentences stay on one side of the split."""
    items = []
    for lang, name in WIKI_FILES.items():
        path = folder / name
        if not path.is_file():
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
            if not line.strip():
                continue
            if not usable_wiki_line(line):
                DROPPED[f"wikipedia:{lang}"] += 1
                continue
            items.append({"text": line.strip(), "lang": lang, "group": f"wiki:{lang}:{i // WIKI_BLOCK}",
                          "source": "wikipedia"})
    return items


def from_flores_test(folder: Path = EXTERNAL / "flores_test") -> list[dict]:
    """FLORES+ for TESTING ONLY. Never pass these items to train()."""
    items = []
    for lang, name in FLORES_TEST_FILES.items():
        path = folder / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append({"text": line.strip(), "lang": lang, "group": "flores_test", "source": "flores_test"})
    return items


def overlap_key(text: str) -> str:
    """Lowercase, no tone marks, no punctuation: two lines with the same key are the same sentence."""
    return " ".join(re.sub(r"[\W_]+", " ", strip_marks(text.lower())).split())


def drop_overlap(items: list[dict], test_items: list[dict]) -> tuple[list[dict], int]:
    banned = {overlap_key(it["text"]) for it in test_items}
    kept = [it for it in items if overlap_key(it["text"]) not in banned]
    return kept, len(items) - len(kept)


def from_pidginedu(path: Path = EXTERNAL / "eng_pidginedu.csv", max_pairs: int | None = MAX_PIDGINEDU_PAIRS,
                   seed: int = SEED) -> list[dict]:
    """Eng-PidginEdu pairs. Accepts columns english/pidgin (or en/pcm). A seeded
    sample of `max_pairs` pairs keeps English and Pidgin from swamping the
    smaller languages (and keeps training quick on a laptop)."""
    if not path.is_file():
        return []
    items = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    order = list(range(len(rows)))
    if max_pairs and len(rows) > max_pairs:
        order = sorted(random.Random(seed).sample(order, max_pairs))
    for i in order:
        row = {k.strip().lower(): (v or "").strip() for k, v in rows[i].items() if k}
        en = row.get("english") or row.get("en")
        pcm = row.get("pidgin") or row.get("pcm")
        if not usable_pair(en or "", pcm or ""):
            DROPPED["pidginedu:pairs"] += 1
            continue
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
        # balanced: each language counts equally however many examples it has
        ("clf", LogisticRegression(max_iter=2000, C=10.0, class_weight="balanced", random_state=seed)),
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


def print_errors(detector: LanguageDetector, items: list[dict], per_lang: int) -> None:
    """Misclassified held-out sentences, so a person can tell model errors from
    wrong labels in the data. Held-out data only, never the frozen test set."""
    misses = defaultdict(list)
    for it in items:
        got, conf = detector.detect(it["text"])
        if got != it["lang"]:
            misses[it["lang"]].append((it["source"], got, conf, it["text"]))
    print(f"\nmisclassified held-out sentences (up to {per_lang} per language):")
    for lang in sorted(misses):
        print(f"-- labelled {lang}: {len(misses[lang])} wrong")
        for source, got, conf, text in misses[lang][:per_lang]:
            print(f"   [{source}] -> {got} ({conf:.2f}): {text[:150]}")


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
    p.add_argument("--external", default=str(EXTERNAL), help="folder with the downloaded data (data/external)")
    p.add_argument("--show-errors", type=int, default=0, metavar="N",
                   help="print up to N misclassified held-out sentences per language (for checking label noise)")
    args = p.parse_args(argv)
    external = Path(args.external)

    DROPPED.clear()
    sources = {
        "faq": from_faq(),
        "cards": from_cards(Path(args.cards)),
        "wikipedia": from_wikipedia(external / "wikipedia"),
        "pidginedu": from_pidginedu(external / "eng_pidginedu.csv", seed=args.seed),
    }
    if args.plus:
        sources["naijasenti"] = from_naijasenti(external / "naijasenti")
    flores_test = from_flores_test(external / "flores_test")
    for name, items in sources.items():
        counts = Counter(it["lang"] for it in items)
        print(f"{name:11s} {len(items):6d}  " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"{'flores_test':11s} {len(flores_test):6d}  (test only, never trained on)")
    if DROPPED:
        print("cleaning dropped: " + ", ".join(f"{k}={v}" for k, v in sorted(DROPPED.items())))
    if not sources["wikipedia"] or not sources["pidginedu"]:
        print("warning: Wikipedia or Eng-PidginEdu is missing (run training/download_langid_data.py --all). "
              "A model trained without them will not pass the ship rule.", file=sys.stderr)
    removed = 0
    for name in list(sources):
        sources[name], n = drop_overlap(sources[name], flores_test)
        removed += n
    print(f"FLORES+ overlap: {removed} training sentences matched FLORES+ and were dropped")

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
        "flores_overlap_removed": removed,
        "cleaning_dropped": dict(DROPPED),
    }
    if flores_test:
        flores = evaluate(detector, flores_test)
        flores.pop("_scored")
        report["flores_plus_test"] = flores  # independent test only; not used for LANG_MIN or the ship rule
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
    if "flores_plus_test" in report:
        print("FLORES+ test (independent, test only):", report["flores_plus_test"]["accuracy"],
              "overall", report["flores_plus_test"]["overall"])
    if "frozen_test_set" in report:
        print("frozen test set (report only):", report["frozen_test_set"]["accuracy"])
    print(f"suggested LANG_MIN (held-out, 97% of kept answers right): {lang_min}")
    if args.show_errors:
        print_errors(detector, test_items, args.show_errors)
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
