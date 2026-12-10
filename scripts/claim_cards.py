"""Shared rules for claim cards: published fact-checks (F-xxx) and INEC statements (S-xxx).

scripts/export_factchecks.py and scripts/export_statements.py use this module to turn the
team's spreadsheets into the JSON the engine loads (engine/factchecks.py). Nothing is written
if any row breaks a rule; each error names the row and the rule.

Link, don't copy: a card holds only the publisher, the link, the date, the publisher's own
rating word and a short summary written by our team in our own words. Never the article text
or headline.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.export_cards import TOPICS, _valid_date  # noqa: E402

FACTCHECK_COLUMNS = [
    "fc_id", "status", "publisher", "site", "review_url", "review_date", "rating",
    "claim_summary_en", "claim_summary_pcm", "paraphrases_en", "paraphrases_pcm", "topic",
    "checked_on", "reviewer", "expires_on", "verified_on_page", "notes",
]
STATEMENT_COLUMNS = [
    "s_id", "status", "statement_date", "url", "summary_en", "summary_pcm",
    "paraphrases_en", "paraphrases_pcm", "topic", "checked_on", "reviewer", "expires_on",
]
STATUSES = ("draft", "checked", "live")
FC_ID = re.compile(r"^F-\d{3}$")
S_ID = re.compile(r"^S-\d{3}$")
INEC_SITE = "inecnigeria.org"
# INEC also issues statements as posts on its official X account (@inecnigeria).
INEC_X = re.compile(r"^https://(?:www\.)?(?:x|twitter)\.com/inecnigeria/status/\d+/?$", re.IGNORECASE)
FC_SUMMARY_WORDS = 25
S_SUMMARY_WORDS = 30
PARAPHRASES_EN = (3, 5)
PARAPHRASES_PCM = (0, 5)
OVERLAP_WARN = 8  # consecutive words shared with the publisher's headline
_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|org|ng|net|gov)\b", re.IGNORECASE)
# Verity never gives a verdict of its own: the verdict is only ever the publisher's quoted rating
# (F-cards) or INEC's own statement, so our summaries never use verdict words.
VERDICT_WORDS = ("fake", "false", "true", "lie", "lies", "hoax", "untrue", "debunked")
PERMISSION = re.compile(r"^(not_needed|granted:\d{4}-\d{2}-\d{2})$")


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.skipped: list[str] = []


def read_sheet(path: str | Path, columns: list[str]) -> list[dict]:
    """Rows of a card spreadsheet. Raises ValueError when the header doesn't match."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        numbered = [(n, ln) for n, ln in enumerate(fh, 1) if ln.strip() and not ln.lstrip().startswith("#")]
    if not numbered:
        raise ValueError("The file has no header.\nExpected: " + ",".join(columns))
    header = next(csv.reader([numbered[0][1]]))
    if header != columns:
        raise ValueError("The header does not match.\nExpected: " + ",".join(columns) + "\nFound:    " + ",".join(header))
    rows = []
    for n, ln in numbered[1:]:
        r = next(csv.reader([ln]))
        if any(c.strip() for c in r):
            row = dict(zip(columns, r + [""] * (len(columns) - len(r))))
            row["_line"] = n
            rows.append(row)
    return rows


def read_publishers(path: str | Path) -> dict[str, dict]:
    from scripts.fetch_factchecks import read_publishers as read

    return {row["site"].lower(): row for row in read(path)}


def read_partisan_terms(path: str | Path | None) -> list[str]:
    """data/partisan_terms.csv, if it exists: one term per row (first column; header `term`)."""
    if not path or not Path(path).is_file():
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        terms = [row[0].strip().lower() for row in csv.reader(fh) if row and row[0].strip()]
    return [t for t in terms if t not in ("term", "terms") and not t.startswith("#")]


def words(text: str) -> list[str]:
    return re.findall(r"[\w'’-]+", text.lower())


def has_word(text: str, word: str) -> bool:
    return re.search(r"(?<![\w-])" + re.escape(word.lower()) + r"(?![\w-])", text.lower()) is not None


def shared_run(a: str, b: str) -> int:
    """The longest run of consecutive words two texts share."""
    wa, wb = words(a), words(b)
    best = 0
    prev = [0] * (len(wb) + 1)
    for x in wa:
        cur = [0] * (len(wb) + 1)
        for j, y in enumerate(wb, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def headline_from(notes: str) -> str:
    """The publisher's headline, if the reviewer pasted it into notes as `headline: ...`."""
    m = re.search(r"headline:\s*(.+?)(?:\s*\|\s*|$)", notes or "", re.IGNORECASE)
    return m.group(1).strip() if m else ""


def https_on(url: str, site: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == site or host.endswith("." + site))


def split_paraphrases(value: str) -> list[str]:
    return [p.strip() for p in (value or "").split("|") if p.strip()]


def check_summary(err, warn, field: str, text: str, limit: int, partisan: list[str], headline: str = "") -> None:
    n = len(text.split())
    if n > limit:
        err(f"{field} has {n} words; the limit is {limit}")
    if _URL.search(text):
        err(f"{field} must not contain a URL or web address")
    for term in partisan:
        if has_word(text, term):
            err(f"{field} uses the partisan term {term!r}")
    for word in VERDICT_WORDS:
        if has_word(text, word):
            err(f"{field} uses the verdict word {word!r}; Verity never gives its own verdict "
                "(the rating or INEC's statement does)")
    if headline:
        if words(text) == words(headline):
            err(f"{field} is the publisher's headline; write the summary in our own words")
        elif shared_run(text, headline) >= OVERLAP_WARN:
            warn(f"{field} repeats {shared_run(text, headline)} consecutive words of the publisher's headline; "
                 "rewrite it in our own words")


def check_common(row: dict, err, warn, today: date, date_field: str) -> None:
    status = row["status"] or "draft"
    for field in (date_field, "checked_on", "expires_on", "verified_on_page"):
        value = row.get(field, "")
        if value and not _valid_date(value):
            err(f"{field} {value!r} must be a date like 2026-12-10")
    if row["topic"] and row["topic"] not in TOPICS:
        err(f"topic {row['topic']!r} must be one of {', '.join(TOPICS)}")
    en = split_paraphrases(row["paraphrases_en"])
    pcm = split_paraphrases(row["paraphrases_pcm"])
    if not PARAPHRASES_EN[0] <= len(en) <= PARAPHRASES_EN[1]:
        err(f"paraphrases_en needs {PARAPHRASES_EN[0]} to {PARAPHRASES_EN[1]} paraphrases separated by |; found {len(en)}")
    if len(pcm) > PARAPHRASES_PCM[1]:
        err(f"paraphrases_pcm allows at most {PARAPHRASES_PCM[1]} paraphrases; found {len(pcm)}")
    if status == "live" and not (row["checked_on"] and row["reviewer"]):
        err("a live card needs checked_on and reviewer")
    if row["expires_on"] and _valid_date(row["expires_on"]) and date.fromisoformat(row["expires_on"]) < today:
        warn(f"expired on {row['expires_on']}; the server will not use it")


def build(rows: list[dict], kind: str, publishers: dict[str, dict] | None = None, partisan=(),
          include_drafts: bool = False, today: date | None = None) -> tuple[list[dict], Report]:
    """Validate rows and build the JSON cards. kind is "factcheck" or "statement"."""
    today = today or date.today()
    report = Report()
    cards: list[dict] = []
    seen: set[str] = set()
    id_field, id_re = ("fc_id", FC_ID) if kind == "factcheck" else ("s_id", S_ID)
    columns = FACTCHECK_COLUMNS if kind == "factcheck" else STATEMENT_COLUMNS
    for index, raw in enumerate(rows):
        n = raw.get("_line", index + 2)  # the file's line number (comments and the header count)
        row = {c: (raw.get(c) or "").strip() for c in columns}
        cid = row[id_field]
        where = f"line {n} ({cid or '?'})"
        row_errors: list[str] = []

        def err(problem: str) -> None:
            row_errors.append(f"{where}: {problem}")

        def warn(problem: str) -> None:
            report.warnings.append(f"{where}: {problem}")

        if not id_re.match(cid):
            err(f"{id_field} {cid!r} must look like {'F-001' if kind == 'factcheck' else 'S-001'}")
        if cid in seen:
            err(f"{id_field} appears more than once")
        seen.add(cid)
        status = row["status"] or "draft"
        if status not in STATUSES:
            err(f"status {status!r} must be one of {', '.join(STATUSES)}")
        if status == "draft" and not include_drafts:
            report.skipped.append(f"{where}: draft")
            report.errors.extend(row_errors)
            continue

        if kind == "factcheck":
            summary, date_field, url_field = "claim_summary_en", "review_date", "review_url"
        else:
            summary, date_field, url_field = "summary_en", "statement_date", "url"
        if status == "draft" and not (row[summary] and row[url_field] and row[date_field]):
            # A draft the team hasn't finished (e.g. S-001 before its URL and date are checked).
            warn(f"draft without {summary}, {url_field} or {date_field}; skipped")
            report.skipped.append(f"{where}: unfinished draft")
            report.errors.extend(row_errors)
            continue

        check_common(row, err, warn, today, date_field)
        if not row[date_field]:
            err(f"{date_field} is required")
        if not row[summary]:
            err(f"{summary} is required")
        if kind == "factcheck":
            site = row["site"].lower()
            pub = (publishers or {}).get(site)
            if pub is None:
                err(f"site {site!r} is not in publishers.csv")
            else:
                if pub.get("ifcn_status") != "verified":
                    err(f"publisher {site} has ifcn_status={pub.get('ifcn_status') or 'blank'}; "
                        "only IFCN-verified publishers may be used")
                if not pub.get("terms_checked_on"):
                    err(f"publisher {site} has no terms_checked_on: a teammate must read its terms first")
                if not PERMISSION.match(pub.get("permission") or ""):
                    err(f"publisher {site} has permission={pub.get('permission') or 'blank'}; it must be not_needed "
                        "or granted:YYYY-MM-DD (e.g. Dubawa needs its written permission first)")
            if not https_on(row["review_url"], site):
                err(f"review_url must be an https link on {site or 'the publisher site'}")
            if not row["publisher"]:
                err("publisher is required")
            if not row["rating"]:
                err("rating is required, exactly as the publisher wrote it")
            if not row["verified_on_page"]:
                err("verified_on_page is required: confirm the date and rating on the publisher's own page")
            headline = headline_from(row["notes"])
            check_summary(err, warn, "claim_summary_en", row["claim_summary_en"], FC_SUMMARY_WORDS, partisan, headline)
            if row["claim_summary_pcm"]:
                check_summary(err, warn, "claim_summary_pcm", row["claim_summary_pcm"], FC_SUMMARY_WORDS, partisan, headline)
        else:
            if not (https_on(row["url"], INEC_SITE) or INEC_X.match(row["url"] or "")):
                err(f"url must be an https link on {INEC_SITE} (or a subdomain), or a post on INEC's X account (https://x.com/inecnigeria/status/...)")
            check_summary(err, warn, "summary_en", row["summary_en"], S_SUMMARY_WORDS, partisan)
            if row["summary_pcm"]:
                check_summary(err, warn, "summary_pcm", row["summary_pcm"], S_SUMMARY_WORDS, partisan)

        report.errors.extend(row_errors)
        if row_errors:
            continue
        if kind == "factcheck":
            card = {
                "id": cid, "kind": "factcheck", "status": status,
                "publisher": row["publisher"], "site": row["site"].lower(), "url": row["review_url"],
                "date": row["review_date"], "rating": row["rating"],
                "summary": {"en": row["claim_summary_en"], "pcm": row["claim_summary_pcm"]},
            }
        else:
            card = {
                "id": cid, "kind": "statement", "status": status,
                "publisher": "INEC", "site": INEC_SITE, "url": row["url"],
                "date": row["statement_date"], "rating": None,
                "summary": {"en": row["summary_en"], "pcm": row["summary_pcm"]},
            }
        card.update({
            "paraphrases": {"en": split_paraphrases(row["paraphrases_en"]),
                            "pcm": split_paraphrases(row["paraphrases_pcm"])},
            "topic": row["topic"] or None,
            "checked_on": row["checked_on"] or None,
            "reviewer": row["reviewer"] or None,
            "expires_on": row["expires_on"] or None,
        })
        cards.append(card)
    cards.sort(key=lambda c: c["id"])
    return cards, report


def run_export(argv, kind: str, default_in: str, default_out: str, doc: str) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=doc.splitlines()[0])
    parser.add_argument("--in", dest="inp", default=default_in)
    parser.add_argument("--out", default=default_out)
    parser.add_argument("--include-drafts", action="store_true")
    if kind == "factcheck":
        parser.add_argument("--publishers", default=str(ROOT / "data" / "factchecks" / "publishers.csv"))
    parser.add_argument("--partisan-terms", default=str(ROOT / "data" / "partisan_terms.csv"))
    args = parser.parse_args(argv)
    try:
        rows = read_sheet(args.inp, FACTCHECK_COLUMNS if kind == "factcheck" else STATEMENT_COLUMNS)
    except ValueError as exc:
        print(exc)
        return 1
    publishers = read_publishers(args.publishers) if kind == "factcheck" else None
    cards, report = build(rows, kind, publishers, read_partisan_terms(args.partisan_terms),
                          include_drafts=args.include_drafts)
    for w in report.warnings:
        print(f"warning: {w}")
    if report.errors:
        print(f"{len(report.errors)} error(s); nothing written:")
        for e in report.errors:
            print(f"  {e}")
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    live = sum(1 for c in cards if c["status"] == "live")
    print(f"Exported {len(cards)} card(s) ({live} live, {len(report.skipped)} skipped). Wrote {out}")
    return 0
