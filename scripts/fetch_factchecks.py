"""Find published fact-checks of election claims (offline, run by the team).

Usage:
    python scripts/fetch_factchecks.py [--max-age-days 730] [--queries data/factchecks/queries.txt]
                                       [--publishers data/factchecks/publishers.csv] [--dry-run] [--cleanup]

It asks Google's Fact Check Tools API for claim reviews by each IFCN-verified publisher in
publishers.csv, and writes a short-lived review sheet, data/factchecks/tmp/review_<YYYYMMDD>.csv,
for the team. Nothing from the API goes live and nothing from it is kept for long:

- The API is used only to DISCOVER links. The sheet holds the review URL, publisher, site,
  review date, rating and claim date: never the claim text, the headline or the claimant.
- Google's APIs terms (section 5(e)) forbid permanent copies of API content, so every run first
  deletes review sheets older than 24 hours, and --cleanup deletes them all now. Finish a sheet
  the same day.
- A reviewer opens each review_url, confirms the date and rating on the publisher's own page,
  writes the claim summary in our own words, and only then adds a row to factcheck_cards.csv.
- No voter message is ever sent to Google. The server never calls this API.

GOOGLE_FACTCHECK_API_KEY is read from .env (or the environment) by this script only.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]

# https://developers.google.com/fact-check/tools/api/reference/rest/v1alpha1/claims/search
# GET https://factchecktools.googleapis.com/v1alpha1/claims:search with query, languageCode,
# reviewPublisherSiteFilter, maxAgeDays, pageSize, pageToken. The response is
# {"claims": [Claim], "nextPageToken": string}; an empty token means no more results.
API_URL = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
# The API key is the standard `key` query parameter ("API key. ... Required unless you provide an
# OAuth 2.0 token."), from the service's discovery document:
# https://factchecktools.googleapis.com/$discovery/rest?version=v1alpha1
# Request URLs carry the key, so they are never printed: errors report their kind only.
KEY_PARAM = "key"
PAGE_SIZE = 50
MAX_PAGES = 3
DELAY_SECONDS = 1.0
BACKOFF_SECONDS = (2.0, 4.0, 8.0)  # waits after a 429; then the query is skipped
TMP_DIR = ROOT / "data" / "factchecks" / "tmp"
TMP_MAX_AGE = timedelta(hours=24)

# The only columns written. No claim text, headline or claimant (see the docstring).
REVIEW_COLUMNS = ["review_url", "publisher", "site", "review_date", "rating", "claim_date"]

# A claim is kept only if its text (held in memory, never written) mentions a query term or one
# of these words. Lower case, matched as whole words.
ELECTION_WORDS = (
    "inec", "election", "elections", "electoral", "vote", "votes", "voter", "voters", "voting",
    "pvc", "bvas", "irev", "ballot", "ballots", "polling", "collation", "rigging", "rigged",
    "governorship", "presidential", "by-election", "returning officer", "result", "results",
)


def read_publishers(path: str | Path) -> list[dict]:
    """publishers.csv rows (lines starting with # are comments)."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(lines)]


def verified_sites(publishers: list[dict]) -> list[str]:
    """Only publishers a team member confirmed as current IFCN signatories."""
    return [p["site"].lower() for p in publishers if p.get("ifcn_status") == "verified" and p.get("site")]


def read_queries(path: str | Path) -> list[str]:
    with open(path, encoding="utf-8") as fh:
        return [ln.strip() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]


def host_on_site(url: str, site: str) -> bool:
    """True when url is on `site` or one of its subdomains."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    site = site.lower()
    return host == site or host.endswith("." + site)


def site_for(url: str, sites: list[str]) -> str | None:
    for site in sites:
        if host_on_site(url, site):
            return site
    return None


def canonical_url(url: str) -> str:
    """For de-duplication: no fragment, no trailing slash, lower-case host."""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, ""))


def day(timestamp: str | None) -> str:
    """RFC 3339 timestamp -> YYYY-MM-DD ("" if missing or unreadable)."""
    value = (timestamp or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    return ""


def election_related(texts: list[str], queries: list[str]) -> bool:
    blob = " ".join(t for t in texts if t).lower()
    if not blob:
        return False
    for term in [*queries, *ELECTION_WORDS]:
        if re.search(r"(?<!\w)" + re.escape(term.lower()) + r"(?!\w)", blob):
            return True
    return False


def cleanup(tmp_dir: Path, now: datetime, everything: bool = False) -> list[Path]:
    """Delete review sheets older than 24 hours (or all of them). Returns what was deleted."""
    removed = []
    if not tmp_dir.is_dir():
        return removed
    for path in sorted(tmp_dir.iterdir()):
        if not path.is_file():
            continue
        age = now - datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        if everything or age > TMP_MAX_AGE:
            path.unlink()
            removed.append(path)
    return removed


class Fetcher:
    def __init__(self, http, api_key: str, sleep=time.sleep, delay: float = DELAY_SECONDS):
        self.http = http
        self.api_key = api_key
        self.sleep = sleep
        self.delay = delay
        self.calls = 0
        self.problems: list[str] = []

    def _get(self, params: dict) -> dict | None:
        for attempt in range(len(BACKOFF_SECONDS) + 1):
            if self.calls:
                self.sleep(self.delay)
            self.calls += 1
            try:
                response = self.http.get(API_URL, params={**params, KEY_PARAM: self.api_key}, timeout=30)
            except Exception as exc:  # noqa: BLE001 - report the kind only: a URL could carry secrets
                self.problems.append(f"network error ({type(exc).__name__})")
                return None
            if response.status_code == 429 and attempt < len(BACKOFF_SECONDS):
                wait = BACKOFF_SECONDS[attempt]
                print(f"  rate limited (429); waiting {wait:.0f}s")
                self.sleep(wait)
                continue
            if response.status_code != 200:
                self.problems.append(f"HTTP {response.status_code}")
                return None
            try:
                return response.json()
            except ValueError:
                self.problems.append("a response that wasn't JSON")
                return None
        self.problems.append("still rate limited after backing off")
        return None

    def search(self, query: str, site: str, max_age_days: int) -> list[dict]:
        """Up to MAX_PAGES pages of claims for one query and one publisher site."""
        params = {
            "query": query,
            "reviewPublisherSiteFilter": site,
            "languageCode": "en",
            "maxAgeDays": max_age_days,
            "pageSize": PAGE_SIZE,
        }
        claims: list[dict] = []
        for _ in range(MAX_PAGES):
            data = self._get(params)
            if not isinstance(data, dict):
                break
            claims.extend(c for c in data.get("claims") or [] if isinstance(c, dict))
            token = data.get("nextPageToken")
            if not token:
                break
            params = {**params, "pageToken": token}
        return claims


def collect(claims_by_query: list[tuple[str, str, list[dict]]], sites: list[str], queries: list[str]):
    """Turn API claims into review rows. Returns (rows, stats).

    Each Claim has text, claimant, claimDate and claimReview[]; each ClaimReview has
    publisher {name, site}, url, title, reviewDate, textualRating and languageCode
    (https://developers.google.com/fact-check/tools/api/reference/rest/v1alpha1/claims).
    The claimant, claim text and title are never copied into a row.
    """
    rows: dict[str, dict] = {}
    stats = Counter()
    found = Counter()
    for _query, _site, claims in claims_by_query:
        for claim in claims:
            claim_text = claim.get("text") or ""
            for review in claim.get("claimReview") or []:
                if not isinstance(review, dict):
                    continue
                stats["reviews"] += 1
                url = (review.get("url") or "").strip()
                site = site_for(url, sites)
                if not url.lower().startswith("https://") or site is None:
                    stats["dropped: not on a verified publisher's site"] += 1
                    continue
                found[site] += 1
                if not election_related([claim_text, review.get("title") or ""], queries):
                    stats["dropped: not about elections"] += 1
                    continue
                key = canonical_url(url)
                if key in rows:
                    stats["dropped: duplicate review URL"] += 1
                    continue
                publisher = review.get("publisher") or {}
                rows[key] = {
                    "review_url": url,
                    "publisher": (publisher.get("name") or "").strip(),
                    "site": site,
                    "review_date": day(review.get("reviewDate")),
                    "rating": (review.get("textualRating") or "").strip(),
                    "claim_date": day(claim.get("claimDate")),
                }
    kept = sorted(rows.values(), key=lambda r: (r["review_date"], r["review_url"]), reverse=True)
    stats["kept"] = len(kept)
    return kept, stats, found


def write_review(rows: list[dict], tmp_dir: Path, today: datetime) -> Path:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out = tmp_dir / f"review_{today:%Y%m%d}.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=REVIEW_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in REVIEW_COLUMNS})
    return out


def api_key_from_env(env_file: str | Path = ROOT / ".env") -> str:
    value = os.environ.get("GOOGLE_FACTCHECK_API_KEY")
    if value is None and Path(env_file).is_file():
        from dotenv import dotenv_values

        value = dotenv_values(env_file).get("GOOGLE_FACTCHECK_API_KEY")
    return (value or "").strip()


def main(argv=None, http=None, sleep=time.sleep, now: datetime | None = None, tmp_dir: Path = TMP_DIR,
         api_key: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--max-age-days", type=int, default=730)
    parser.add_argument("--queries", default=str(ROOT / "data" / "factchecks" / "queries.txt"))
    parser.add_argument("--publishers", default=str(ROOT / "data" / "factchecks" / "publishers.csv"))
    parser.add_argument("--dry-run", action="store_true", help="print the requests; call nothing")
    parser.add_argument("--cleanup", action="store_true", help="delete every review sheet now, then stop")
    args = parser.parse_args(argv)
    now = now or datetime.now(timezone.utc)

    removed = cleanup(tmp_dir, now, everything=args.cleanup)
    what = "every review sheet" if args.cleanup else "review sheets older than 24 hours"
    print(f"Retention: deleted {len(removed)} file(s) ({what}) in {tmp_dir}.")
    for path in removed:
        print(f"  deleted {path.name}")
    if args.cleanup:
        return 0

    sites = verified_sites(read_publishers(args.publishers))
    queries = read_queries(args.queries)
    if not sites:
        print("No publisher in publishers.csv has ifcn_status=verified, so nothing is queried. "
              "Confirm each one on IFCN's signatories list first.")
        return 1
    plan = [(q, s) for q in queries for s in sites]
    print(f"{len(queries)} queries x {len(sites)} verified publishers ({', '.join(sites)}) = {len(plan)} searches, "
          f"up to {MAX_PAGES} pages each.")

    if args.dry_run:
        for query, site in plan:
            print(f"  GET {API_URL}?query={query!r}&reviewPublisherSiteFilter={site}&languageCode=en"
                  f"&maxAgeDays={args.max_age_days}&pageSize={PAGE_SIZE}")
        print("Dry run: nothing was called.")
        return 0

    key = api_key if api_key is not None else api_key_from_env()
    if not key:
        print("GOOGLE_FACTCHECK_API_KEY is not set in .env.")
        return 1
    if http is None:
        import httpx

        http = httpx.Client()
    fetcher = Fetcher(http, key, sleep=sleep)
    results = []
    for query, site in plan:
        claims = fetcher.search(query, site, args.max_age_days)
        results.append((query, site, claims))
    rows, stats, found = collect(results, sites, queries)
    out = write_review(rows, tmp_dir, now)

    print(f"API calls: {fetcher.calls}")
    for site in sites:
        print(f"  {site}: {found[site]} review(s) found")
    print(f"Reviews seen: {stats['reviews']}; kept: {stats['kept']}")
    for reason in sorted(k for k in stats if k.startswith("dropped")):
        print(f"  {reason}: {stats[reason]}")
    if fetcher.problems:
        print(f"Problems: {', '.join(sorted(set(fetcher.problems)))}")
    print(f"Wrote {out} (newest first). It is deleted by the next run after 24 hours: finish the review today.")
    print("For each row: open review_url, confirm the date and rating on the publisher's page, write the claim "
          "summary in our own words, then add it to data/factchecks/factcheck_cards.csv with verified_on_page.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
