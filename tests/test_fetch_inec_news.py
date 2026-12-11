"""scripts/fetch_inec_news.py with fake HTTP (E11.1): nothing reaches INEC."""

import csv
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts import fetch_inec_news as fin

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
CONTACT = "team@example.org"
LISTING = "https://inecnigeria.org/news-all/"


class Resp:
    def __init__(self, status=200, text=""):
        self.status_code = status
        self.text = text


class FakeHTTP:
    def __init__(self, pages=None, robots=(404, "")):
        self.pages = dict(pages or {})
        self.pages.setdefault(fin.ROBOTS_URL, robots)
        self.calls = []

    def get(self, url, headers=None, follow_redirects=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "follow_redirects": follow_redirects})
        status, text = self.pages.get(url, (404, ""))
        if isinstance(status, Exception):
            raise status
        return Resp(status, text)


def listing_html(*items, feed=None):
    head = f'<link rel="alternate" type="application/rss+xml" href="{feed}">' if feed else ""
    arts = "".join(
        f'<article><a href="{url}">{title}</a><time datetime="{day}T09:00:00+01:00">{day}</time></article>'
        for url, title, day in items)
    return f"<html><head>{head}</head><body>{arts}" \
           '<a href="https://cvr.inecnigeria.org/">Register or verify</a>' \
           '<a href="https://inecnigeria.org/news-all/page/2/">Older</a></body></html>'


ITEM = ("<html><body><nav>menu</nav><article><h1>Press release</h1><p>The Commission urges the public to "
        "disregard the rumour about its chairman. The timetable is unchanged.</p>"
        '<a href="/wp-content/uploads/2026/12/timetable.pdf">Timetable (PDF)</a>'
        '<a href="https://irev.inecnigeria.org/x.pdf">IReV</a></article></body></html>')


def run(http, *argv, approved=True, contact=CONTACT, out_dir=None, sleeps=None):
    sleeps = [] if sleeps is None else sleeps
    code = fin.main(["--listing-url", LISTING, *argv], http=http, sleep=sleeps.append, now=NOW,
                    out_dir=out_dir, is_approved=approved, contact=contact)
    return code, sleeps


@pytest.fixture
def out(tmp_path):
    return tmp_path / "inec_news"


def test_not_approved_fetches_nothing_and_prints_the_manual_procedure(out, capsys):
    http = FakeHTTP()
    assert run(http, approved=False, out_dir=out)[0] == 0
    assert http.calls == []
    printed = capsys.readouterr().out
    assert "INEC_FETCH_APPROVED is not true" in printed and "Manual procedure" in printed


def test_approval_defaults_to_false(monkeypatch, tmp_path):
    monkeypatch.delenv("INEC_FETCH_APPROVED", raising=False)
    monkeypatch.setattr(fin, "ROOT", tmp_path)
    assert fin._env("INEC_FETCH_APPROVED", tmp_path / ".env") == ""
    assert fin.approved() is False
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "INEC_FETCH_APPROVED=false" in example and "confirmed in writing" in example


def test_needs_a_contact_for_the_user_agent(out, capsys):
    http = FakeHTTP()
    assert run(http, contact="", out_dir=out)[0] == 1 and http.calls == []
    assert "INEC_FETCH_CONTACT" in capsys.readouterr().out


@pytest.mark.parametrize("robots", [(403, ""), (500, ""), (503, ""), (301, ""), (302, ""), (TimeoutError(), "")])
def test_robots_failure_stops_the_run(out, capsys, robots):
    http = FakeHTTP(robots=robots)
    assert run(http, out_dir=out)[0] == 1
    assert [c["url"] for c in http.calls] == [fin.ROBOTS_URL]
    assert "Manual procedure" in capsys.readouterr().out


def test_robots_disallow_stops_the_run(out, capsys):
    http = FakeHTTP(robots=(200, "User-agent: *\nDisallow: /news-all/\n"))
    assert run(http, out_dir=out)[0] == 1
    assert [c["url"] for c in http.calls] == [fin.ROBOTS_URL]
    assert "disallows" in capsys.readouterr().out


def test_dry_run_fetches_only_robots(out, capsys):
    http = FakeHTTP(robots=(200, "User-agent: *\nDisallow: /wp-admin/\n"))
    assert run(http, "--dry-run", out_dir=out)[0] == 0
    assert [c["url"] for c in http.calls] == [fin.ROBOTS_URL]
    printed = capsys.readouterr().out
    assert LISTING in printed and f"{LISTING}page/2/" in printed
    assert not out.exists() or not any(out.rglob("*.csv"))


def site(items_pages=1):
    a = "https://inecnigeria.org/news-all/press-release-on-chairman/"
    b = "https://inecnigeria.org/news-all/timetable-for-by-election/"
    pages = {
        LISTING: (200, listing_html((a, "Press release on the chairman", "2026-12-09"),
                                    (b, "Timetable for by-election", "2026-12-08"))),
        f"{LISTING}page/2/": (200, listing_html()),
        f"{LISTING}page/3/": (200, listing_html()),
        a: (200, ITEM),
        b: (200, "<html><body><article><p>The by-election will hold on a new date.</p></article></body></html>"),
    }
    return pages, a, b


def test_listing_run_writes_candidates_raw_texts_and_seen(out, capsys):
    pages, a, b = site()
    http = FakeHTTP(pages)
    code, sleeps = run(http, out_dir=out)
    assert code == 0
    urls = [c["url"] for c in http.calls]
    assert urls[0] == fin.ROBOTS_URL and a in urls and b in urls
    # user agent on every request, no redirects followed, 3 s between requests
    assert all(c["headers"]["User-Agent"] == f"VerityBot/0.1 (+https://github.com/HenryTech12/Verity; contact: {CONTACT})"
               for c in http.calls)
    assert all(c["follow_redirects"] is False for c in http.calls)
    assert sleeps == [fin.DELAY_SECONDS] * (len(http.calls) - 1)
    rows = list(csv.DictReader(open(out / "candidates_20261210.csv", encoding="utf-8")))
    assert [r["url"] for r in rows] == [a, b]  # newest first
    assert list(rows[0]) == fin.CANDIDATE_COLUMNS
    assert "disregard" in rows[0]["flags"] and "chairman" in rows[0]["flags"]
    assert "RULES_OR_DATES" in rows[1]["flags"]
    assert rows[0]["pdf_links"] == "https://inecnigeria.org/wp-content/uploads/2026/12/timetable.pdf"
    assert rows[0]["excerpt"].startswith("Press release The Commission urges")
    assert all(r["use"] == "" and r["summary_en"] == "" for r in rows)
    raw = sorted((out / "raw").iterdir())
    assert [p.name for p in raw] == ["2026-12-08_timetable-for-by-election.txt", "2026-12-09_press-release-on-the-chairman.txt"]
    assert raw[1].read_text().startswith(f"URL: {a}\nTitle: Press release on the chairman\nDate: 2026-12-09")
    assert "menu" not in raw[1].read_text()
    assert set((out / "seen.txt").read_text().split()) == {a, b}
    assert "PDF links: 1" in capsys.readouterr().out


def test_blocked_links_are_never_fetched(out):
    pages, a, b = site()
    http = FakeHTTP(pages)
    run(http, out_dir=out)
    for call in http.calls:
        assert not any(x in call["url"] for x in ("cvr.", "irev", "login", "locator", "verif")), call["url"]


@pytest.mark.parametrize("url,ok", [
    ("https://inecnigeria.org/news-all/press-release/", True),
    ("https://wp1.inecnigeria.org/news/statement-x/", True),
    ("https://inecnigeria.org/wp-content/uploads/2026/guidelines.pdf", True),
    ("https://cvr.inecnigeria.org/", False),
    ("https://inecnigeria.org/news-all/cvr-portal/", False),
    ("https://irev.inecnigeria.org/elections", False),
    ("https://inecnigeria.org/polling-unit-locator/", False),
    ("https://inecnigeria.org/news-all/pu-locator-update/", False),
    ("https://inecnigeria.org/wp-login.php", False),
    ("https://inecnigeria.org/news-all/?s=chairman", False),
    ("https://inecnigeria.org/voter-verification/", False),
    ("http://inecnigeria.org/news-all/x/", False),
    ("https://inecnigeria.org.evil.com/news/", False),
    ("https://inecnigeria.org/about-us/", False),
])
def test_allowed_urls(url, ok):
    assert fin.allowed(url) is ok


def test_client_refuses_disallowed_urls():
    client = fin.PoliteClient(FakeHTTP(), "ua", sleep=lambda s: None)
    with pytest.raises(ValueError):
        client.get("https://cvr.inecnigeria.org/")


def test_request_cap_holds(out, capsys):
    many = [(f"https://inecnigeria.org/news-all/item-{i}/", f"Item {i}", f"2026-11-{10 + i:02d}") for i in range(40)]
    pages = {LISTING: (200, listing_html(*many))}
    pages.update({u: (200, "<article><p>x</p></article>") for u, _, _ in many})
    http = FakeHTTP(pages)
    assert run(http, "--pages", "1", out_dir=out)[0] == 0
    assert len(http.calls) == fin.MAX_REQUESTS
    assert "Stopped early" in capsys.readouterr().out
    assert len((out / "seen.txt").read_text().split()) == fin.MAX_REQUESTS - 2  # robots + listing


def test_feed_is_used_when_the_page_has_one(out, capsys):
    feed = "https://inecnigeria.org/feed/"
    a = "https://inecnigeria.org/news-all/feed-item/"
    rss = (f'<?xml version="1.0"?><rss><channel><item><title>Feed item</title><link>{a}</link>'
           "<pubDate>Tue, 08 Dec 2026 10:00:00 +0100</pubDate></item>"
           "<item><title>Portal</title><link>https://cvr.inecnigeria.org/</link></item></channel></rss>")
    http = FakeHTTP({LISTING: (200, listing_html(feed=feed)), feed: (200, rss), a: (200, ITEM)})
    assert run(http, out_dir=out)[0] == 0
    urls = [c["url"] for c in http.calls]
    assert feed in urls and f"{LISTING}page/2/" not in urls
    rows = list(csv.DictReader(open(out / "candidates_20261210.csv", encoding="utf-8")))
    assert [(r["url"], r["date"]) for r in rows] == [(a, "2026-12-08")]
    assert "Using the feed" in capsys.readouterr().out


def test_seen_urls_are_skipped(out):
    pages, a, b = site()
    out.mkdir(parents=True)
    (out / "seen.txt").write_text(a + "\n")
    http = FakeHTTP(pages)
    run(http, out_dir=out)
    assert a not in [c["url"] for c in http.calls] and b in [c["url"] for c in http.calls]


def test_old_raw_files_are_deleted_on_every_run(out):
    raw = out / "raw"
    raw.mkdir(parents=True)
    old, fresh = raw / "old.txt", raw / "fresh.txt"
    for p, days in ((old, 31), (fresh, 3)):
        p.write_text("x")
        t = (NOW - timedelta(days=days)).timestamp()
        os.utime(p, (t, t))
    run(FakeHTTP(), approved=False, out_dir=out)  # even when not approved
    assert not old.exists() and fresh.exists()


def test_nothing_is_written_to_tracked_files(out):
    pages, a, b = site()
    run(FakeHTTP(pages), out_dir=out)
    written = [p for p in out.rglob("*") if p.is_file()]
    assert written and all(out in p.parents for p in written)
    for rel in ("data/inec_news/candidates_20261210.csv", "data/inec_news/raw/2026-12-09_x.txt", "data/inec_news/seen.txt"):
        assert subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT).returncode == 0
    assert fin.OUT_DIR == ROOT / "data" / "inec_news"


# --- inecnews.com (INEC's official newspaper) ---

NEWS_HOME = "https://inecnews.com/"
NEWS_ROBOTS = "https://inecnews.com/robots.txt"
NEWS_FEED = "https://inecnews.com/feed/"
NEWS_POST = "https://inecnews.com/inec-fixes-date-for-pvc-collection/"


def news_feed(*items):
    entries = "".join(f"<item><title>{t}</title><link>{u}</link><pubDate>{d}</pubDate></item>" for u, t, d in items)
    return f'<?xml version="1.0"?><rss><channel><title>INEC News</title>{entries}</channel></rss>'


def test_inecnews_uses_its_own_robots_and_feed(out):
    http = FakeHTTP({
        NEWS_ROBOTS: (200, "User-agent: *\nDisallow: /wp-admin/\n"),
        NEWS_HOME: (200, f'<html><head><link rel="alternate" type="application/rss+xml" href="{NEWS_FEED}"></head></html>'),
        NEWS_FEED: (200, news_feed((NEWS_POST, "INEC fixes date for PVC collection", "Fri, 11 Dec 2026 10:00:00 +0000"),
                                   ("https://inecnews.com/wp-admin/post.php", "admin", "Fri, 11 Dec 2026 10:00:00 +0000"))),
        NEWS_POST: (200, '<html><body><article><p>PVC collection runs to 31 December.</p>'
                         '<a href="/wp-content/uploads/2026/12/notice.pdf">Notice</a></article></body></html>'),
    })
    code = fin.main(["--source", "inecnews"], http=http, sleep=lambda s: None, now=NOW, out_dir=out,
                    is_approved=True, contact=CONTACT)
    assert code == 0
    urls = [c["url"] for c in http.calls]
    assert urls == [NEWS_ROBOTS, NEWS_HOME, NEWS_FEED, NEWS_POST]
    rows = list(csv.DictReader(open(out / "candidates_20261210.csv", encoding="utf-8")))
    assert [r["url"] for r in rows] == [NEWS_POST]
    assert rows[0]["pdf_links"] == "https://inecnews.com/wp-content/uploads/2026/12/notice.pdf"
    assert "pvc" in rows[0]["flags"]


def test_inecnews_not_approved_fetches_nothing(out):
    http = FakeHTTP()
    assert fin.main(["--source", "inecnews"], http=http, sleep=lambda s: None, now=NOW, out_dir=out,
                    is_approved=False, contact=CONTACT) == 0
    assert http.calls == []


@pytest.mark.parametrize("url, ok", [
    ("https://inecnews.com/some-post/", True),
    ("https://inecnews.com/wp-content/uploads/2026/12/a.pdf", True),
    ("https://inecnews.com/wp-content/uploads/2026/12/a.jpg", False),
    ("https://inecnews.com/wp-admin/", False),
    ("https://inecnews.com/wp-json/wp/v2/posts", False),
    ("https://inecnews.com/?s=pvc", False),
    ("http://inecnews.com/some-post/", False),
])
def test_inecnews_allowed_urls(url, ok):
    assert fin.allowed(url) is ok
