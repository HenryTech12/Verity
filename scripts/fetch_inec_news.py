"""Collect new INEC press releases for the team to turn into statement cards (offline, about once a day).

Usage:
    python scripts/fetch_inec_news.py [--pages 3] [--dry-run] [--listing-url URL]
    python scripts/fetch_inec_news.py --source inecnews     # INEC's official newspaper, inecnews.com

APPROVAL GATE (hackathon rule 2: "No testing of, or access to, live electoral systems or
institutional infrastructure"). Nothing is fetched unless INEC_FETCH_APPROVED=true is set in
.env, which the team sets only after the organisers have confirmed IN WRITING that an automated
once-a-day read of INEC's public news pages is acceptable (record the date and who confirmed in
docs/verity/DATASHEET.md). Until then the script prints the manual procedure and stops.

When approved, it reads only INEC's published news pages, politely:
- robots.txt first: a 200 is obeyed; a 404 means there is none; anything else (403, 5xx, a
  timeout, a redirect) stops the run and prints the manual procedure.
- A clear User-Agent naming the project and a contact (INEC_FETCH_CONTACT in .env, set by the
  team), at least 3 seconds between requests, at most 30 requests per run.
- Only news and press-release pages and PDF links on inecnigeria.org, and posts on
  inecnews.com (INEC's official newspaper, read through its RSS feed). Never the voter
  registration or verification portal (cvr.), the polling-unit locator, IReV, result portals,
  or anything behind a form or a login.
- It never runs on the server.

Output (all under data/inec_news/, which is gitignored; nothing tracked is written):
- raw/<date>_<slug>.txt: the main text of each new item, for the reviewer. Deleted after 30 days
  (every run deletes older files first). INEC owns this text: summaries go in our own words.
- candidates_<YYYYMMDD>.csv: url, title, date, excerpt, flags, pdf_links and empty columns for
  the team (use, summary_en, paraphrases_en, paraphrases_pcm, topic, notes), newest first.
- seen.txt: URLs already collected.

The default listing URL must be confirmed by hand in a browser before the first approved run:
the site has moved between inecnigeria.org and wp1.inecnigeria.org before.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "inec_news"

BOT_NAME = "VerityBot/0.1"
PROJECT_URL = "https://github.com/HenryTech12/Verity"
ROBOTS_URL = "https://inecnigeria.org/robots.txt"
# To confirm by hand before the first approved run (see the docstring).
DEFAULT_LISTING_URL = "https://inecnigeria.org/news-all/"
DELAY_SECONDS = 3.0
MAX_REQUESTS = 30
RAW_MAX_AGE = timedelta(days=30)
EXCERPT_CHARS = 400

ALLOWED_HOSTS = {"inecnigeria.org", "www.inecnigeria.org", "wp1.inecnigeria.org"}
# INEC's official newspaper: a WordPress news site with no portals, so any post page is allowed,
# but never its admin, login, API or search pages.
NEWSPAPER_HOSTS = {"inecnews.com", "www.inecnews.com"}
NEWSPAPER_BLOCKED = re.compile(r"wp-admin|wp-login|wp-json|xmlrpc|login|account|[?&](s|search|p)=", re.IGNORECASE)
SOURCES = {"inecnigeria": DEFAULT_LISTING_URL, "inecnews": "https://inecnews.com/"}
# Never fetched, whatever links to them: registration and verification, the polling-unit
# locator, results viewing, logins and forms.
BLOCKED = re.compile(
    r"cvr|irev|verif|locator|result-?view|portal|login|wp-admin|signin|sign-in|register|account|[?&](s|search)=",
    re.IGNORECASE,
)
NEWS_PATH = re.compile(r"/(news|press|feed|category/news|statement)", re.IGNORECASE)

FLAG_WORDS = ("fake", "rumour", "rumor", "disregard", "postponed", "rescheduled", "timetable", "pvc",
              "registration", "collation", "result", "chairman")
# Items that look like rules or dates may need a new or updated ANSWER card, not just a statement card.
RULE_WORDS = ("timetable", "schedule", "guidelines", "regulations", "registration", "deadline", "date",
              "rescheduled", "postponed", "fixed for", "will hold", "commence")
TEAM_COLUMNS = ["use", "summary_en", "paraphrases_en", "paraphrases_pcm", "topic", "notes"]
CANDIDATE_COLUMNS = ["url", "title", "date", "excerpt", "flags", "pdf_links", *TEAM_COLUMNS]

MANUAL = """Manual procedure (until the organisers confirm an automated read is acceptable):
  1. Open INEC's news page in a browser: https://inecnigeria.org (News / Press releases).
  2. Look at press releases published since the last check.
  3. For each one about a rumour, a date or a rule, add a row to today's candidates sheet by hand:
     url, title, date, and your own notes. Never copy the text into the repository.
  4. Statement cards go in data/inec_statements/statement_cards.csv (summary in our own words).
     A new date or rule may need an answer card in data/cards/cards.csv instead.
  Never open voter verification, the polling-unit locator, IReV or any login from a script."""


class Stop(Exception):
    """End the run (the message says why)."""


def _env(name: str, env_file: Path = ROOT / ".env") -> str:
    value = os.environ.get(name)
    if value is None and env_file.is_file():
        from dotenv import dotenv_values

        value = dotenv_values(env_file).get(name)
    return (value or "").strip()


def approved() -> bool:
    return _env("INEC_FETCH_APPROVED").lower() in ("1", "true", "yes", "on")


def user_agent(contact: str) -> str:
    return f"{BOT_NAME} (+{PROJECT_URL}; contact: {contact})"


def allowed(url: str) -> bool:
    """Only https news, press-release and PDF pages on INEC's public site."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme == "https" and host in NEWSPAPER_HOSTS:
        path = parts.path.lower()
        if NEWSPAPER_BLOCKED.search(url):
            return False
        return path.endswith(".pdf") or not path.startswith("/wp-content/")
    if parts.scheme != "https" or host not in ALLOWED_HOSTS or BLOCKED.search(url):
        return False
    return parts.path.lower().endswith(".pdf") or bool(NEWS_PATH.search(parts.path))


def canonical(url: str) -> str:
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, parts.query, ""))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "item"


def flags_for(text: str) -> list[str]:
    low = text.lower()
    found = [w for w in FLAG_WORDS if re.search(rf"\b{re.escape(w)}", low)]
    if any(w in low for w in RULE_WORDS):
        found.append("RULES_OR_DATES: may need an answer card")
    return found


def cleanup(raw_dir: Path, now: datetime) -> list[Path]:
    removed = []
    if raw_dir.is_dir():
        for path in sorted(raw_dir.iterdir()):
            if path.is_file() and now - datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc) > RAW_MAX_AGE:
                path.unlink()
                removed.append(path)
    return removed


class PoliteClient:
    """Every request: the User-Agent, no redirects followed, 3 s apart, at most 30 a run."""

    def __init__(self, http, agent: str, sleep=time.sleep, delay: float = DELAY_SECONDS, cap: int = MAX_REQUESTS):
        self.http, self.agent, self.sleep, self.delay, self.cap = http, agent, sleep, delay, cap
        self.count = 0
        self.fetched: list[str] = []

    def get(self, url: str, check: bool = True):
        if check and not allowed(url):
            raise ValueError(f"refusing to fetch {url}")
        if self.count >= self.cap:
            raise Stop(f"Stopped at the cap of {self.cap} requests for one run.")
        if self.count:
            self.sleep(self.delay)
        self.count += 1
        self.fetched.append(url)
        return self.http.get(url, headers={"User-Agent": self.agent}, follow_redirects=False, timeout=30)


def robots_url(listing_url: str) -> str:
    """robots.txt of the site the listing page is on."""
    parts = urlsplit(listing_url)
    return ROBOTS_URL if parts.hostname in ALLOWED_HOSTS else f"https://{parts.hostname}/robots.txt"


def read_robots(client: PoliteClient, url: str = ROBOTS_URL) -> RobotFileParser | None:
    """The parsed robots.txt, None for a 404 (there is none), or Stop for anything else."""
    try:
        response = client.get(url, check=False)
    except Stop:
        raise
    except Exception as exc:  # noqa: BLE001 - a timeout or a network error stops the run
        raise Stop(f"robots.txt could not be read ({type(exc).__name__}).") from exc
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise Stop(f"robots.txt answered HTTP {response.status_code}.")
    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser


def may_fetch(robots: RobotFileParser | None, agent: str, url: str) -> bool:
    return robots is None or robots.can_fetch(agent, url)


def soup(html_text: str):
    from bs4 import BeautifulSoup  # requirements-tools.txt

    return BeautifulSoup(html_text, "html.parser")


def feed_link(page_html: str, base: str) -> str | None:
    tag = soup(page_html).find("link", attrs={"rel": "alternate", "type": "application/rss+xml"})
    return urljoin(base, tag["href"]) if tag and tag.get("href") else None


def parse_feed(xml_text: str) -> list[dict]:
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime

    items = []
    for item in ET.fromstring(xml_text).iter("item"):
        url = (item.findtext("link") or "").strip()
        when = (item.findtext("pubDate") or "").strip()
        try:
            day = parsedate_to_datetime(when).date().isoformat() if when else ""
        except (TypeError, ValueError):
            day = ""
        items.append({"url": url, "title": (item.findtext("title") or "").strip(), "date": day})
    return items


def parse_listing(page_html: str, base: str, listing_url: str) -> list[dict]:
    """News items on a listing page: links under the listing path (not other listing pages)."""
    page = soup(page_html)
    prefix = urlsplit(listing_url).path
    items, seen = [], set()
    for a in page.find_all("a", href=True):
        url = canonical(urljoin(base, a["href"]))
        path = urlsplit(url).path
        if not path.startswith(prefix) or path.rstrip("/") == prefix.rstrip("/") or "/page/" in path:
            continue
        title = " ".join(a.get_text(" ").split())
        if not title or url in seen:
            continue
        seen.add(url)
        container = a.find_parent(["article", "li", "div"])
        time_tag = container.find("time") if container else None
        day = (time_tag.get("datetime") or time_tag.get_text() or "")[:10] if time_tag else ""
        items.append({"url": url, "title": title, "date": day if re.match(r"\d{4}-\d{2}-\d{2}$", day) else ""})
    return items


def main_text(page_html: str, base: str = "https://inecnigeria.org/") -> tuple[str, list[str]]:
    """The item's main text and the PDF links in it."""
    page = soup(page_html)
    body = (page.find("article") or page.find(class_=re.compile("entry-content|post-content"))
            or page.find("main") or page.body)
    if body is None:
        return "", []
    for tag in body.find_all(["script", "style", "nav", "form", "footer"]):
        tag.decompose()
    text = " ".join(body.get_text(" ").split())
    pdfs = sorted({urljoin(base, a["href"]) for a in body.find_all("a", href=True)
                   if a["href"].lower().split("?")[0].endswith(".pdf")})
    return text, [p for p in pdfs if allowed(p)]


def listing_pages(listing_url: str, pages: int) -> list[str]:
    base = listing_url if listing_url.endswith("/") else listing_url + "/"
    return [base] + [f"{base}page/{n}/" for n in range(2, pages + 1)]


def run(args, http, sleep, now: datetime, out_dir: Path) -> int:
    raw_dir = out_dir / "raw"
    removed = cleanup(raw_dir, now)
    print(f"Retention: deleted {len(removed)} raw file(s) older than 30 days in {raw_dir}.")
    if not args.approved:
        print("INEC_FETCH_APPROVED is not true: nothing is fetched.")
        print(MANUAL)
        return 0
    if not args.contact:
        print("Set INEC_FETCH_CONTACT in .env (the contact the team wants in the User-Agent) first.")
        return 1
    if not allowed(args.listing_url):
        print(f"The listing URL {args.listing_url} is not an allowed INEC news page.")
        return 1
    if http is None:
        import httpx

        http = httpx.Client()
    agent = user_agent(args.contact)
    client = PoliteClient(http, agent, sleep=sleep)
    try:
        robots = read_robots(client, robots_url(args.listing_url))
        targets = listing_pages(args.listing_url, args.pages)
        blocked = [u for u in targets if not may_fetch(robots, agent, u)]
        if blocked:
            raise Stop(f"robots.txt disallows {blocked[0]} for {BOT_NAME}.")
        if args.dry_run:
            print(f"robots.txt allows the news pages. Dry run: would fetch, {DELAY_SECONDS:.0f}s apart and at most "
                  f"{MAX_REQUESTS - client.count} more requests:")
            for url in targets:
                print(f"  {url}")
            print("  then each new item page listed there (or the page's feed, if it has one).")
            return 0
        items = collect_items(client, robots, agent, args.listing_url, targets)
        return save_items(client, robots, agent, items, out_dir, now)
    except Stop as exc:
        print(f"Stopped: {exc}")
        print(MANUAL)
        return 1


def collect_items(client, robots, agent: str, listing_url: str, targets: list[str]) -> list[dict]:
    first = client.get(targets[0])
    if first.status_code != 200:
        raise Stop(f"the news page answered HTTP {first.status_code}.")
    feed = feed_link(first.text, targets[0])
    if feed and allowed(feed) and may_fetch(robots, agent, feed):
        response = client.get(feed)
        if response.status_code == 200:
            print(f"Using the feed {feed}")
            return [i for i in parse_feed(response.text) if allowed(i["url"])]
    items = parse_listing(first.text, targets[0], listing_url)
    for url in targets[1:]:
        response = client.get(url)
        if response.status_code != 200:
            break
        items += parse_listing(response.text, url, listing_url)
    unique: dict[str, dict] = {}
    for item in items:
        if allowed(item["url"]):
            unique.setdefault(canonical(item["url"]), item)
    return list(unique.values())


def save_items(client, robots, agent: str, items: list[dict], out_dir: Path, now: datetime) -> int:
    seen_path = out_dir / "seen.txt"
    seen = set(seen_path.read_text(encoding="utf-8").split()) if seen_path.is_file() else set()
    new = [i for i in items if canonical(i["url"]) not in seen]
    rows, pdf_count, stopped = [], 0, ""
    for item in new:
        if not may_fetch(robots, agent, item["url"]):
            continue
        try:
            response = client.get(item["url"])
        except Stop as exc:
            stopped = str(exc)
            break
        if response.status_code != 200:
            continue
        text, pdfs = main_text(response.text, item["url"])
        pdf_count += len(pdfs)
        day = item["date"] or now.date().isoformat()
        raw = out_dir / "raw" / f"{day}_{slug(item['title'])}.txt"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(f"URL: {item['url']}\nTitle: {item['title']}\nDate: {item['date']}\n\n{text}\n", encoding="utf-8")
        rows.append({"url": item["url"], "title": item["title"], "date": item["date"],
                     "excerpt": text[:EXCERPT_CHARS], "flags": "; ".join(flags_for(f"{item['title']} {text}")),
                     "pdf_links": " ".join(pdfs), **{c: "" for c in TEAM_COLUMNS}})
        seen.add(canonical(item["url"]))
    rows.sort(key=lambda r: r["date"], reverse=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"candidates_{now:%Y%m%d}.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CANDIDATE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    seen_path.write_text("\n".join(sorted(seen)) + "\n", encoding="utf-8")
    flagged = sum(1 for r in rows if r["flags"])
    print(f"Requests: {client.count}. New items: {len(rows)} (of {len(items)} listed); flagged: {flagged}; "
          f"PDF links: {pdf_count}.")
    if stopped:
        print(f"Stopped early: {stopped} The rest will be collected on the next run.")
    print(f"Wrote {out} and {len(rows)} raw text(s) in {out_dir / 'raw'} (gitignored; raw texts are deleted after 30 days).")
    return 0


def main(argv=None, http=None, sleep=time.sleep, now: datetime | None = None, out_dir: Path = OUT_DIR,
         is_approved=None, contact=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pages", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true", help="read robots.txt only and list what would be fetched")
    parser.add_argument("--listing-url", default=None, help="news page to start from (default: the --source's page)")
    parser.add_argument("--source", choices=sorted(SOURCES), default="inecnigeria",
                        help="inecnigeria (press releases) or inecnews (INEC's official newspaper)")
    args = parser.parse_args(argv)
    args.listing_url = args.listing_url or SOURCES[args.source]
    args.approved = approved() if is_approved is None else is_approved
    args.contact = _env("INEC_FETCH_CONTACT") if contact is None else contact
    return run(args, http, sleep, now or datetime.now(timezone.utc), out_dir)


if __name__ == "__main__":
    sys.exit(main())
