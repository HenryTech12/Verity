"""Fetch the language-detector data into data/external/ (never committed).

    python training/download_langid_data.py --all

Agreed method (Henry, 9 Dec 2026): FLORES+ asks that it "should not be used as
training data", so it is downloaded for TESTING ONLY, into its own folder.

    TRAIN  en, pcm      Eng-PidginEdu (coderGit/Eng_PidginEdu, CC BY 4.0)
           yo, ha, ig   Wikipedia (wikimedia/wikipedia 20231101.*, CC BY-SA 3.0 / GFDL)
    TEST   en, yo, ha, ig  FLORES+ (openlanguagedata/flores_plus, gated, CC BY-SA 4.0)
           (FLORES+ has no Nigerian Pidgin.)

Output
    data/external/eng_pidginedu.csv            columns: en,pcm
    data/external/wikipedia/{yo,ha,ig}.txt     one sentence per line
    data/external/flores_test/{en,yo,ha,ig}.txt   TEST ONLY: one sentence per line

FLORES+ terms you accepted: do not re-host it where crawlers can find it, and
keep its contents out of the training data. data/external/ must stay out of git,
and --check (run automatically by --all) removes any FLORES+ sentence that
also appears in the training files.

Needs: pip install -r training/requirements.txt, and a Hugging Face login with
the FLORES+ terms accepted:  python -c "import huggingface_hub; huggingface_hub.login()"
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "external"

PIDGINEDU_REPO = "coderGit/Eng_PidginEdu"
WIKI_DATASET = "wikimedia/wikipedia"
WIKI_CONFIGS = {"yo": "20231101.yo", "ha": "20231101.ha", "ig": "20231101.ig"}
FLORES_DATASET = "openlanguagedata/flores_plus"
FLORES_CONFIGS = {"en": "eng_Latn", "yo": "yor_Latn", "ha": "hau_Latn", "ig": "ibo_Latn"}
FLORES_SPLITS = ("dev", "devtest")

MIN_WORDS, MAX_WORDS = 3, 40
PER_ARTICLE = 15  # spread sentences over many articles, not a few long ones

_SENT_END = re.compile(r"(?<=[.!?])\s+")
_URLISH = re.compile(r"https?://|www\.|\{|\}|\|")
# If most words are common English words, a "Yoruba" Wikipedia sentence is really English.
_EN_COMMON = frozenset(
    "the of and to in is was for on that with as by at from his her are were it this an be which "
    "or has had have not but they their its also who one after first".split()
)


# ----------------------------------------------------------------- helpers

def normalise(text: str) -> str:
    """For overlap checks only: lowercase, no tone marks, no punctuation, single spaces."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[\W_]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def looks_english(sentence: str) -> bool:
    words = re.findall(r"[a-z']+", sentence.lower())
    return bool(words) and sum(w in _EN_COMMON for w in words) / len(words) > 0.3


def sentences_from_article(text: str, limit: int = PER_ARTICLE) -> list[str]:
    out = []
    for para in text.split("\n"):
        for s in _SENT_END.split(para.strip()):
            s = s.strip()
            n = len(s.split())
            if not (MIN_WORDS <= n <= MAX_WORDS) or _URLISH.search(s) or looks_english(s):
                continue
            if sum(ch.isdigit() for ch in s) > len(s) * 0.2:
                continue
            out.append(s)
            if len(out) >= limit:
                return out
    return out


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  wrote {len(lines):>6} lines  {path.relative_to(ROOT)}")


def read_lines(path: Path) -> list[str]:
    return [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.is_file() else []


def _load_dataset(*args, **kwargs):  # replaced in tests
    from datasets import load_dataset

    return load_dataset(*args, **kwargs)


# ----------------------------------------------------------------- Eng-PidginEdu

def pick_pidginedu_file(files: list[str]) -> str:
    """Prefer the plain parallel corpus; the glossary-augmented file is the fallback
    (we only ever read its plain `pcm` column, never `pcm_augmented`)."""
    csvs = [f for f in files if f.lower().endswith(".csv")]
    augmented = [f for f in csvs if "augment" in f.lower()]
    # a CSV named "glossary" without "augment" is the term table, not sentences
    plain = [f for f in csvs if "augment" not in f.lower() and "glossary" not in f.lower()]
    if plain:
        return sorted(plain, key=len)[0]
    if augmented:
        return augmented[0]
    raise SystemExit(f"No CSV found in {PIDGINEDU_REPO}: {files}")


def convert_pidginedu(src: Path, dest: Path) -> int:
    with open(src, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = {c.strip().lower(): c for c in reader.fieldnames or []}
        en_col = cols.get("en") or cols.get("english")
        pcm_col = cols.get("pcm") or cols.get("pidgin")
        if not en_col or not pcm_col:
            raise SystemExit(f"{src.name}: expected en/pcm columns, found {reader.fieldnames}")
        rows = [(r[en_col].strip(), r[pcm_col].strip()) for r in reader if r[en_col].strip() and r[pcm_col].strip()]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["en", "pcm"])
        w.writerows(rows)
    print(f"  wrote {len(rows):>6} pairs  {dest.relative_to(ROOT)}  (from {src.name}, plain pcm column)")
    return len(rows)


def download_pidginedu() -> None:
    from huggingface_hub import hf_hub_download, list_repo_files

    print("Eng-PidginEdu")
    name = pick_pidginedu_file(list_repo_files(PIDGINEDU_REPO, repo_type="dataset"))
    path = Path(hf_hub_download(PIDGINEDU_REPO, name, repo_type="dataset"))
    convert_pidginedu(path, OUT / "eng_pidginedu.csv")


# ----------------------------------------------------------------- Wikipedia

def collect_wikipedia(rows, per_lang: int) -> list[str]:
    seen, out = set(), []
    for row in rows:
        for s in sentences_from_article(row.get("text") or ""):
            key = normalise(s)
            if key and key not in seen:
                seen.add(key)
                out.append(s)
        if len(out) >= per_lang:
            break
    return out[:per_lang]


def download_wikipedia(per_lang: int) -> None:
    print(f"Wikipedia (up to {per_lang} sentences per language, streamed)")
    for lang, config in WIKI_CONFIGS.items():
        rows = _load_dataset(WIKI_DATASET, config, split="train", streaming=True)
        sents = collect_wikipedia(rows, per_lang)
        if len(sents) < per_lang // 2:
            print(f"  warning: only {len(sents)} usable {lang} sentences")
        write_lines(OUT / "wikipedia" / f"{lang}.txt", sents)


# ----------------------------------------------------------------- FLORES+ (test only)

def download_flores() -> None:
    print("FLORES+ (TEST ONLY: never train on these files)")
    for lang, config in FLORES_CONFIGS.items():
        lines = []
        for split in FLORES_SPLITS:
            lines += [r["text"].strip() for r in _load_dataset(FLORES_DATASET, config, split=split)]
        write_lines(OUT / "flores_test" / f"{lang}.txt", lines)


# ----------------------------------------------------------------- overlap check

def training_texts() -> dict[Path, list[str]]:
    files = {p: read_lines(p) for p in sorted((OUT / "wikipedia").glob("*.txt"))}
    return files


def check_overlap(fix: bool = True) -> int:
    """Remove any FLORES+ sentence from the training files (FLORES+ terms)."""
    flores = {normalise(l) for p in (OUT / "flores_test").glob("*.txt") for l in read_lines(p)}
    flores.discard("")
    if not flores:
        print("overlap check: no FLORES+ test files yet; nothing to check")
        return 0
    total = 0
    for path, lines in training_texts().items():
        keep = [l for l in lines if normalise(l) not in flores]
        dropped = len(lines) - len(keep)
        total += dropped
        if dropped and fix:
            write_lines(path, keep)
    pe = OUT / "eng_pidginedu.csv"
    if pe.is_file():
        with open(pe, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        keep = [r for r in rows if normalise(r["en"]) not in flores and normalise(r["pcm"]) not in flores]
        dropped = len(rows) - len(keep)
        total += dropped
        if dropped and fix:
            with open(pe, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["en", "pcm"])
                w.writeheader()
                w.writerows(keep)
    print(f"overlap check: {total} training lines matched FLORES+ and were {'removed' if fix else 'found'}; "
          "FLORES+ contents are not in the training data")
    return total


# ----------------------------------------------------------------- main

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--all", action="store_true", help="everything below, then --check")
    p.add_argument("--pidginedu", action="store_true")
    p.add_argument("--wikipedia", action="store_true")
    p.add_argument("--flores", action="store_true", help="test-only copy of FLORES+ (gated; log in first)")
    p.add_argument("--check", action="store_true", help="remove FLORES+ sentences from training files")
    p.add_argument("--per-lang", type=int, default=5000, help="Wikipedia sentences per language")
    a = p.parse_args(argv)
    if not any((a.all, a.pidginedu, a.wikipedia, a.flores, a.check)):
        p.print_help()
        return 1
    if a.all or a.pidginedu:
        download_pidginedu()
    if a.all or a.wikipedia:
        download_wikipedia(a.per_lang)
    if a.all or a.flores:
        download_flores()
    if a.all or a.check or a.flores:
        check_overlap()
    print("Done. data/external/ is not committed; FLORES+ files are for testing only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
