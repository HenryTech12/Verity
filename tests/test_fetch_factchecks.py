"""scripts/fetch_factchecks.py with a fake HTTP client: no network, no API credits."""

import csv
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts import fetch_factchecks as ff

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
SECRET = "test-key-not-real"


class Resp:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


class FakeHTTP:
    """Answers each (query, site, pageToken) from a table; records every call."""

    def __init__(self, pages=None, statuses=None):
        self.pages = pages or {}
        self.statuses = list(statuses or [])
        self.calls = []

    def get(self, url, params=None, timeout=None, **kw):
        self.calls.append(dict(params))
        if self.statuses:
            status = self.statuses.pop(0)
            if status != 200:
                return Resp(status, {})
        key = (params["query"], params["reviewPublisherSiteFilter"], params.get("pageToken"))
        return Resp(200, self.pages.get(key, {"claims": []}))


def claim(url, text="INEC postponed the election", rating="False", publisher="Africa Check",
          claimant="Someone Private", title="Headline about the election", review_date="2026-12-01T10:00:00Z"):
    return {
        "text": text,
        "claimant": claimant,
        "claimDate": "2026-11-30T08:00:00Z",
        "claimReview": [{
            "publisher": {"name": publisher, "site": url.split("/")[2]},
            "url": url,
            "title": title,
            "reviewDate": review_date,
            "textualRating": rating,
            "languageCode": "en",
        }],
    }


@pytest.fixture
def files(tmp_path):
    pubs = tmp_path / "publishers.csv"
    pubs.write_text(
        "# comment\n"
        "site,name,ifcn_status,ifcn_checked_on,checked_by,reuse,terms_url,terms_checked_on,permission,notes\n"
        "africacheck.org,Africa Check,verified,2026-12-01,Henry,link_only,https://africacheck.org/terms,2026-12-01,not_needed,\n"
        "dubawa.org,Dubawa,to_check,,,link_only,,,required,\n"
        "thecable.ng,CableCheck,expired,2026-12-01,Henry,link_only,,,,\n",
        encoding="utf-8",
    )
    queries = tmp_path / "queries.txt"
    queries.write_text("# terms\nelection postponed\n", encoding="utf-8")
    return {"publishers": pubs, "queries": queries, "tmp": tmp_path / "tmp"}


def run(files, http, *extra, sleep=None, now=NOW):
    sleeps = []
    code = ff.main(
        ["--publishers", str(files["publishers"]), "--queries", str(files["queries"]), *extra],
        http=http, sleep=sleep or sleeps.append, now=now, tmp_dir=files["tmp"], api_key=SECRET,
    )
    return code, sleeps


def review_rows(files):
    out = files["tmp"] / f"review_{NOW:%Y%m%d}.csv"
    with open(out, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh)), out.read_text(encoding="utf-8")


def test_only_verified_publishers_are_queried(files):
    http = FakeHTTP()
    assert run(files, http)[0] == 0
    assert {c["reviewPublisherSiteFilter"] for c in http.calls} == {"africacheck.org"}
    c = http.calls[0]
    assert (c["query"], c["languageCode"], c["maxAgeDays"], c["pageSize"]) == ("election postponed", "en", 730, 50)
    assert c["key"] == SECRET


def test_review_file_has_no_claim_text_headline_or_claimant(files, capsys):
    http = FakeHTTP({("election postponed", "africacheck.org", None): {
        "claims": [claim("https://africacheck.org/fact-checks/a", text="Secret claim words about the election",
                         title="Secret headline words election", claimant="Private Person")]}})
    run(files, http)
    rows, raw = review_rows(files)
    assert list(rows[0]) == ff.REVIEW_COLUMNS
    assert rows[0] == {"review_url": "https://africacheck.org/fact-checks/a", "publisher": "Africa Check",
                       "site": "africacheck.org", "review_date": "2026-12-01", "rating": "False",
                       "claim_date": "2026-11-30"}
    out = capsys.readouterr().out
    for leaked in ("Secret claim", "Secret headline", "Private Person", "claimant"):
        assert leaked not in raw and leaked not in out
    assert SECRET not in out


def test_pagination_stops_at_three_pages(files):
    pages = {}
    token = None
    for i in range(5):
        nxt = f"t{i + 1}"
        pages[("election postponed", "africacheck.org", token)] = {
            "claims": [claim(f"https://africacheck.org/fact-checks/{i}")], "nextPageToken": nxt}
        token = nxt
    http = FakeHTTP(pages)
    run(files, http)
    assert [c.get("pageToken") for c in http.calls] == [None, "t1", "t2"]
    assert len(review_rows(files)[0]) == 3


def test_publisher_filter_drops_other_domains(files):
    http = FakeHTTP({("election postponed", "africacheck.org", None): {"claims": [
        claim("https://africacheck.org/fact-checks/ok"),
        claim("https://evil-africacheck.org/x"),
        claim("https://example.com/africacheck.org/x"),
        claim("http://africacheck.org/not-https"),
    ]}})
    run(files, http)
    assert [r["review_url"] for r in review_rows(files)[0]] == ["https://africacheck.org/fact-checks/ok"]


def test_duplicate_urls_are_merged_and_sorted_newest_first(files):
    http = FakeHTTP({("election postponed", "africacheck.org", None): {"claims": [
        claim("https://africacheck.org/fact-checks/old", review_date="2025-01-01T00:00:00Z"),
        claim("https://africacheck.org/fact-checks/new", review_date="2026-12-05T00:00:00Z"),
        claim("https://africacheck.org/fact-checks/new/#top", review_date="2026-12-05T00:00:00Z"),
    ]}})
    run(files, http)
    assert [r["review_url"] for r in review_rows(files)[0]] == [
        "https://africacheck.org/fact-checks/new", "https://africacheck.org/fact-checks/old"]


def test_only_election_claims_are_kept(files):
    http = FakeHTTP({("election postponed", "africacheck.org", None): {"claims": [
        claim("https://africacheck.org/a", text="Garlic cures malaria", title="Garlic and malaria"),
        claim("https://africacheck.org/b", text="Voters must bring two IDs", title="ID claim"),
    ]}})
    run(files, http)
    assert [r["review_url"] for r in review_rows(files)[0]] == ["https://africacheck.org/b"]


def test_dry_run_makes_no_calls(files, capsys):
    http = FakeHTTP()
    assert run(files, http, "--dry-run")[0] == 0
    assert http.calls == []
    out = capsys.readouterr().out
    assert "africacheck.org" in out and "dubawa.org" not in out and "nothing was called" in out
    assert not (files["tmp"] / f"review_{NOW:%Y%m%d}.csv").exists()


def test_429_backs_off_then_continues(files):
    http = FakeHTTP({("election postponed", "africacheck.org", None): {
        "claims": [claim("https://africacheck.org/a")]}}, statuses=[429, 429, 200])
    code, sleeps = run(files, http)
    assert code == 0 and len(http.calls) == 3
    assert ff.BACKOFF_SECONDS[0] in sleeps and ff.BACKOFF_SECONDS[1] in sleeps
    assert len(review_rows(files)[0]) == 1


def test_429_gives_up_after_backing_off(files, capsys):
    http = FakeHTTP(statuses=[429] * 10)
    run(files, http)
    assert len(http.calls) == len(ff.BACKOFF_SECONDS) + 1
    assert "rate limited" in capsys.readouterr().out


def test_sleeps_between_calls(files):
    queries = files["queries"]
    queries.write_text("election postponed\nPVC\n", encoding="utf-8")
    code, sleeps = run(files, FakeHTTP())
    assert sleeps == [ff.DELAY_SECONDS]


def age(path: Path, hours: float):
    t = (NOW - timedelta(hours=hours)).timestamp()
    os.utime(path, (t, t))


def test_old_review_files_are_deleted_on_every_run(files):
    tmp = files["tmp"]
    tmp.mkdir()
    old, fresh = tmp / "review_20261208.csv", tmp / "review_20261210_early.csv"
    old.write_text("x")
    fresh.write_text("x")
    age(old, 25)
    age(fresh, 2)
    run(files, FakeHTTP(), "--dry-run")
    assert not old.exists() and fresh.exists()


def test_cleanup_deletes_everything(files, capsys):
    tmp = files["tmp"]
    tmp.mkdir()
    for name in ("a.csv", "b.csv"):
        (tmp / name).write_text("x")
    http = FakeHTTP()
    assert run(files, http, "--cleanup")[0] == 0
    assert list(tmp.iterdir()) == [] and http.calls == []
    assert "deleted 2 file(s)" in capsys.readouterr().out


def test_no_verified_publisher_queries_nothing(files):
    files["publishers"].write_text(
        "site,name,ifcn_status,ifcn_checked_on,checked_by,reuse,terms_url,terms_checked_on,permission,notes\n"
        "africacheck.org,Africa Check,to_check,,,link_only,,,,\n", encoding="utf-8")
    http = FakeHTTP()
    assert run(files, http)[0] == 1 and http.calls == []


def test_tmp_folder_is_gitignored():
    for path in ("data/factchecks/tmp/review_20261210.csv", "data/factchecks/factcheck_cards.json",
                 "data/inec_statements/statement_cards.json", "data/inec_news/raw/x.txt",
                 "data/inec_news/candidates_20261210.csv", "data/inec_news/seen.txt"):
        result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
        assert result.returncode == 0, f"{path} is not gitignored"


def test_seed_publishers_are_unverified_and_dubawa_needs_permission():
    rows = {r["site"]: r for r in ff.read_publishers(ROOT / "data/factchecks/publishers.csv")}
    assert set(rows) == {"africacheck.org", "dubawa.org", "thecable.ng", "factcheckhub.com", "factcheck.afp.com"}
    assert all(r["ifcn_status"] == "to_check" for r in rows.values())
    assert rows["dubawa.org"]["permission"] == "required"
    assert "no commercial use" in rows["factcheckhub.com"]["notes"]
    assert ff.read_queries(ROOT / "data/factchecks/queries.txt")
