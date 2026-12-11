"""Check the drafted answer cards against the official text they rest on, and write the review sheet.

`data/cards/evidence.csv` lists, for each drafted card, the exact passages its answer comes
from (`doc` is `act`, `regs`, `parties`, `petad`, or `page:<name>` for a page of INEC's website
saved as `sources/inec/pages/<name>.txt`). This script checks that:

- every passage appears word for word in the document's text (whitespace, quote marks and
  case aside), and finds its PDF page;
- every number in the English answer (digits, amounts, times, and number words such as
  "seven" or "three") also appears in one of the card's passages;
- the answer is within the export's 60-word limit.

It then writes `data/cards/drafts/review.md`: one block per card with the question, the answer,
the passages and their pages, and boxes for the reviewer. It checks wording, not meaning: a
person must still confirm each answer against the PDF page before the card goes live.

    python scripts/check_card_evidence.py          # check, and rewrite the review sheet
    python scripts/check_card_evidence.py --check  # check only
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARDS = ROOT / "data" / "cards" / "cards.csv"
EVIDENCE = ROOT / "data" / "cards" / "evidence.csv"
REVIEW = ROOT / "data" / "cards" / "drafts" / "review.md"
DOCS = {
    # Body text of the searchable PDF, margin notes removed (scripts/extract_act_text.py);
    # pages are separated by form feeds.
    "act": ("Electoral Act, 2026", ROOT / "sources" / "inec" / "Electoral-Act-2026.txt", "form_feed"),
    # Tesseract OCR of the scanned PDF, with "=== Page N ===" markers. OCR can misread words
    # and numbers, so the reviewer checks every passage on the PDF page itself.
    "regs": ("Regulations and Guidelines for the Conduct of Elections, 2026",
             ROOT / "sources" / "inec" / "REGULATIONS-AND-GUIDELINES-FOR-2026.ocr.txt", "markers"),
    # pdftotext output of the searchable PDF; pages are separated by form feeds.
    "parties": ("Regulations and Guidelines for Political Parties, 2026",
                ROOT / "sources" / "inec" / "Regulations-and-Guidelines-2026_UPDATED.txt", "form_feed"),
    "petad": ("Policy on Election Technology Acquisition and Deployment (PETAD), 2025",
              ROOT / "sources" / "inec" / "Policy-on-Election-Technology-PETAD-2025.txt", "form_feed"),
}
# Pages of INEC's website, saved as text with their URL and retrieval date at the top.
PAGES = ROOT / "sources" / "inec" / "pages"
for _page in sorted(PAGES.glob("*.txt")):
    DOCS[f"page:{_page.stem}"] = (f"INEC website ({_page.stem})", _page, "single")

WORD_LIMIT = 60
NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "twelve": "12", "fourteen": "14", "twenty": "20",
    "thirty": "30", "sixty": "60", "ninety": "90", "hundred": "100", "once": "1", "twice": "2",
    "quarter": "4", "one-quarter": "4", "two-thirds": "3",
}
_FOLD = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " ", "\ufb01": "fi", "\ufb02": "fl"})


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_FOLD)).strip().lower()


def pages(doc: str) -> list[str]:
    """The document's normalised text, one string per PDF page (index 0 is page 1)."""
    _, path, how = DOCS[doc]
    raw = path.read_text(encoding="utf-8")
    if how == "single":
        parts = [raw]
    elif how == "form_feed":
        parts = raw.split("\f")
    else:
        parts = re.split(r"^=== Page \d+ ===$", raw, flags=re.M)[1:]
    return [norm(p) for p in parts]


def find(quote: str, doc_pages: list[str]) -> int | None:
    """The 1-based page the passage is on (a passage may run over a page break), or None."""
    q = norm(quote)
    for i, page in enumerate(doc_pages):
        if q in page:
            return i + 1
        if i + 1 < len(doc_pages) and q in page + " " + doc_pages[i + 1]:
            return i + 1
    return None


def numbers(text: str) -> set[str]:
    """Digits (with separators removed: 8.30 → 830, ₦100,000 → 100000) and number words."""
    t = norm(text)
    found = {re.sub(r"\D", "", m) for m in re.findall(r"\d[\d,.:]*\d|\d", t)}
    for word in re.findall(r"[a-z]+(?:-[a-z]+)?", t):
        if word in NUMBER_WORDS:
            found.add(NUMBER_WORDS[word])
    return {n for n in found if n}


def read_cards(path: Path = CARDS) -> dict[tuple[str, str], dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return {(r["card_id"], r["lang"]): r for r in csv.DictReader(f)}


def read_evidence(path: Path = EVIDENCE) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["card_id"], []).append(row)
    return out


def check(cards=None, evidence=None) -> tuple[list[str], dict[str, list[tuple[dict, int | None]]]]:
    """(problems, {card_id: [(evidence row, page)]})."""
    cards = read_cards() if cards is None else cards
    evidence = read_evidence() if evidence is None else evidence
    doc_pages = {doc: pages(doc) for doc in DOCS}
    problems: list[str] = []
    located: dict[str, list[tuple[dict, int | None]]] = {}
    for cid, rows in sorted(evidence.items()):
        en = cards.get((cid, "en"))
        if en is None:
            problems.append(f"{cid}: in evidence.csv but not in cards.csv")
            continue
        quoted = set()
        for row in rows:
            if row["doc"] not in DOCS:
                problems.append(f"{cid}: unknown doc {row['doc']!r}")
                continue
            page = find(row["quote"], doc_pages[row["doc"]])
            if page is None:
                problems.append(f"{cid}: passage not found in {row['doc']}: {row['quote'][:70]!r}")
            located.setdefault(cid, []).append((row, page))
            quoted |= numbers(row["quote"])
        missing = numbers(en["answer"]) - quoted
        if missing:
            problems.append(f"{cid}: numbers in the answer not in its passages: {sorted(missing)}")
        if len(en["answer"].split()) > WORD_LIMIT:
            problems.append(f"{cid}: answer is over {WORD_LIMIT} words")
        if en["status"] != "draft" and not en["reviewer"] and not en["checked_on"]:
            problems.append(f"{cid}: status {en['status']} but no checked_on date")
    return problems, located


def review_sheet(cards, located) -> str:
    out = [
        "# Drafted answer cards: review sheet",
        "",
        "Generated by `python scripts/check_card_evidence.py`. **Drafts, not answers yet.** Each answer was",
        "drafted from the passages under it, and the script has checked that every passage appears word",
        "for word in the document's text and that every number in the answer appears in a passage.",
        "It can't check meaning. For each card, open the PDF at the page given, read the passage in",
        "context, and tick one box. Passages from the Regulations come from OCR of a scan: check every",
        "word and number on the PDF page.",
        "",
        "When a card is OK: set its `status` to `live`, fill `checked_on` and `reviewer` in",
        "`data/cards/cards.csv`. Only `live` cards are shown to voters. The Pidgin answers are",
        "still to be written by a Pidgin speaker.",
        "",
    ]
    by_topic: dict[str, list[str]] = {}
    for cid in located:
        by_topic.setdefault(cards[(cid, "en")]["topic"], []).append(cid)
    for topic in sorted(by_topic):
        out += [f"## {topic}", ""]
        for cid in sorted(by_topic[topic]):
            en = cards[(cid, "en")]
            out += [f"### {cid}: {en['question']}", "", f"**Answer:** {en['answer']}", "",
                    f"**Source:** {en['source_title']}, {en['source_section']}", ""]
            for row, page in located[cid]:
                title = DOCS[row["doc"]][0]
                where = ("NOT FOUND" if not page else
                         "saved page" if row["doc"].startswith("page:") else f"PDF page {page}")
                ocr = " (OCR text: confirm against the PDF)" if row["doc"] == "regs" else ""
                out.append(f"> {row['quote']}  ")
                out.append(f"> — {title}, {where}{ocr}")
                out.append("")
            out += ["[ ] OK  [ ] Fix  [ ] Drop", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="check only; don't rewrite the review sheet")
    args = ap.parse_args(argv)
    cards = read_cards()
    problems, located = check(cards)
    for p in problems:
        print(p)
    if not args.check:
        REVIEW.parent.mkdir(parents=True, exist_ok=True)
        REVIEW.write_text(review_sheet(cards, located), encoding="utf-8")
        print(f"Wrote {REVIEW.relative_to(ROOT)}")
    print(f"{len(located)} cards, {sum(len(v) for v in located.values())} passages, {len(problems)} problems.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
