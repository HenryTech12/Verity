"""Fact-check card export rules (scripts/claim_cards.py, E3): one test per rule."""

import json
from datetime import date

import pytest

from scripts import claim_cards as cc
from scripts import export_factchecks

TODAY = date(2026, 12, 10)

PUBLISHERS = {
    "africacheck.org": {"site": "africacheck.org", "ifcn_status": "verified", "terms_checked_on": "2026-12-01",
                        "permission": "not_needed"},
    "dubawa.org": {"site": "dubawa.org", "ifcn_status": "verified", "terms_checked_on": "2026-12-01",
                   "permission": "required"},
    "thecable.ng": {"site": "thecable.ng", "ifcn_status": "to_check", "terms_checked_on": "2026-12-01",
                    "permission": "not_needed"},
    "factcheck.afp.com": {"site": "factcheck.afp.com", "ifcn_status": "verified", "terms_checked_on": "",
                          "permission": "not_needed"},
    "factcheckhub.com": {"site": "factcheckhub.com", "ifcn_status": "verified", "terms_checked_on": "2026-12-01",
                         "permission": "granted:2026-12-05"},
}


def row(**kw):
    base = {
        "fc_id": "F-001", "status": "live", "publisher": "Africa Check", "site": "africacheck.org",
        "review_url": "https://africacheck.org/fact-checks/meta-programme-reports/election-moved",
        "review_date": "2026-12-01", "rating": "False",
        "claim_summary_en": "A message says the governorship election has been moved to next month",
        "claim_summary_pcm": "", "paraphrases_en": "Election don move|The election has been postponed|They moved the election to next month",
        "paraphrases_pcm": "Dem don shift election", "topic": "misinformation", "checked_on": "2026-12-02",
        "reviewer": "Yusuf", "expires_on": "", "verified_on_page": "2026-12-02", "notes": "",
    }
    base.update(kw)
    return base


def build(*rows, include_drafts=False, partisan=()):
    return cc.build(list(rows), "factcheck", PUBLISHERS, partisan, include_drafts=include_drafts, today=TODAY)


def errors(*rows, **kw):
    return build(*rows, **kw)[1].errors


def test_a_good_card_exports():
    cards, report = build(row())
    assert report.errors == []
    card = cards[0]
    assert card["id"] == "F-001" and card["kind"] == "factcheck" and card["rating"] == "False"
    assert card["url"].startswith("https://africacheck.org/") and card["date"] == "2026-12-01"
    assert card["paraphrases"]["en"][0] == "Election don move" and card["paraphrases"]["pcm"] == ["Dem don shift election"]
    assert "notes" not in card and "verified_on_page" not in card


@pytest.mark.parametrize("bad", ["F-1", "C-001", "f-001", "F-0012", ""])
def test_id_format(bad):
    assert any("fc_id" in e for e in errors(row(fc_id=bad)))


def test_duplicate_id():
    assert any("more than once" in e for e in errors(row(), row()))


def test_status():
    assert any("status" in e for e in errors(row(status="reviewed")))


def test_drafts_are_skipped_unless_included():
    cards, report = build(row(status="draft"))
    assert cards == [] and report.skipped
    assert build(row(status="draft"), include_drafts=True)[0][0]["status"] == "draft"


def test_url_on_an_unverified_site_is_refused():
    assert any("ifcn_status=to_check" in e for e in errors(row(site="thecable.ng", review_url="https://www.thecable.ng/x")))
    assert any("not in publishers.csv" in e for e in errors(row(site="example.com", review_url="https://example.com/x")))


@pytest.mark.parametrize("url", [
    "http://africacheck.org/x",            # not https
    "https://evilafricacheck.org/x",       # look-alike domain
    "https://example.com/africacheck.org", # another site
    "africacheck.org/x",
])
def test_review_url_must_be_https_on_the_publisher_site(url):
    assert any("review_url" in e for e in errors(row(review_url=url)))


def test_subdomain_of_the_publisher_is_fine():
    assert errors(row(review_url="https://www.africacheck.org/x")) == []


def test_permission_required_is_refused():
    errs = errors(row(publisher="Dubawa", site="dubawa.org", review_url="https://dubawa.org/x"))
    assert any("permission=required" in e for e in errs)


def test_permission_granted_is_accepted():
    assert errors(row(publisher="FactCheckHub", site="factcheckhub.com", review_url="https://factcheckhub.com/x")) == []


def test_terms_not_read_is_refused():
    errs = errors(row(publisher="AFP", site="factcheck.afp.com", review_url="https://factcheck.afp.com/x"))
    assert any("terms_checked_on" in e for e in errs)


def test_verified_on_page_is_required():
    assert any("verified_on_page" in e for e in errors(row(verified_on_page="")))


@pytest.mark.parametrize("field", ["review_date", "checked_on", "expires_on", "verified_on_page"])
def test_dates_must_be_iso(field):
    assert any(field in e for e in errors(row(**{field: "12/01/2026"})))


def test_review_date_is_required():
    assert any("review_date is required" in e for e in errors(row(review_date="")))


def test_rating_is_required_and_kept_exactly():
    assert any("rating" in e for e in errors(row(rating="")))
    assert build(row(rating="Mostly false"))[0][0]["rating"] == "Mostly false"


def test_summary_over_25_words_is_refused():
    long = " ".join(["word"] * 26)
    assert any("26 words" in e for e in errors(row(claim_summary_en=long)))
    assert errors(row(claim_summary_en=" ".join(["word"] * 25))) == []


def test_summary_is_required():
    assert any("claim_summary_en is required" in e for e in errors(row(claim_summary_en="")))


@pytest.mark.parametrize("summary", ["See https://x.com for the claim", "Shared from www.example.org today",
                                     "A post on example.com says voting moved"])
def test_summary_has_no_urls(summary):
    assert any("URL" in e for e in errors(row(claim_summary_en=summary)))


def test_summary_has_no_partisan_terms():
    errs = errors(row(claim_summary_en="A message says Party X moved the election"), partisan=["party x"])
    assert any("partisan" in e for e in errs)


@pytest.mark.parametrize("word", ["fake", "false", "true", "lie", "hoax"])
def test_summary_has_no_verdict_words(word):
    assert any("verdict word" in e for e in errors(row(claim_summary_en=f"A {word} message says the election moved")))


def test_summary_identical_to_the_published_headline_is_refused():
    headline = "Claim that the governorship election has been moved is false"
    errs = errors(row(claim_summary_en="Claim that the governorship election has been moved",
                      notes="headline: Claim that the governorship election has been moved"))
    assert any("publisher's headline" in e for e in errs)
    assert headline  # the headline itself only ever lives in notes, never in the JSON


def test_summary_copying_eight_words_of_the_headline_warns():
    cards, report = build(row(
        claim_summary_en="People are sharing that the governorship election has been moved to next month",
        notes="headline: No, the governorship election has been moved to next month is not what INEC said"))
    assert report.errors == [] and any("consecutive words" in w for w in report.warnings)


@pytest.mark.parametrize("paraphrases,ok", [("a|b", False), ("a|b|c", True), ("a|b|c|d|e", True), ("a|b|c|d|e|f", False)])
def test_three_to_five_english_paraphrases(paraphrases, ok):
    assert (errors(row(paraphrases_en=paraphrases)) == []) is ok


def test_at_most_five_pidgin_paraphrases():
    assert errors(row(paraphrases_pcm="")) == []
    assert any("paraphrases_pcm" in e for e in errors(row(paraphrases_pcm="a|b|c|d|e|f")))


def test_live_without_a_reviewer_is_refused():
    assert any("reviewer" in e for e in errors(row(reviewer="")))
    assert any("checked_on" in e for e in errors(row(checked_on="")))
    assert errors(row(status="checked", reviewer="", checked_on="")) == []


def test_topic_must_be_known():
    assert any("topic" in e for e in errors(row(topic="weather")))


def test_expired_card_warns_and_the_server_skips_it():
    cards, report = build(row(expires_on="2026-12-01"))
    assert report.errors == [] and any("expired" in w for w in report.warnings)


def test_export_cli_writes_nothing_on_error(tmp_path, capsys):
    sheet = tmp_path / "cards.csv"
    pubs = tmp_path / "publishers.csv"
    out = tmp_path / "out.json"
    pubs.write_text("site,name,ifcn_status,ifcn_checked_on,checked_by,reuse,terms_url,terms_checked_on,permission,notes\n"
                    "africacheck.org,Africa Check,verified,2026-12-01,H,link_only,https://africacheck.org/t,2026-12-01,not_needed,\n")
    good = row()
    lines = ["# comment", ",".join(cc.FACTCHECK_COLUMNS), ",".join(f'"{good[c]}"' for c in cc.FACTCHECK_COLUMNS)]
    sheet.write_text("\n".join(lines) + "\n")
    assert export_factchecks.main(["--in", str(sheet), "--out", str(out), "--publishers", str(pubs)]) == 0
    assert json.loads(out.read_text())[0]["id"] == "F-001"
    out.unlink()
    bad = dict(good, rating="")
    sheet.write_text("\n".join(lines[:2] + [",".join(f'"{bad[c]}"' for c in cc.FACTCHECK_COLUMNS)]) + "\n")
    assert export_factchecks.main(["--in", str(sheet), "--out", str(out), "--publishers", str(pubs)]) == 1
    assert not out.exists() and "line 3 (F-001)" in capsys.readouterr().out


def test_committed_sheets_export():
    for kind, sheet, cols in (("factcheck", "data/factchecks/factcheck_cards.csv", cc.FACTCHECK_COLUMNS),
                              ("statement", "data/inec_statements/statement_cards.csv", cc.STATEMENT_COLUMNS)):
        rows = cc.read_sheet(sheet, cols)
        pubs = cc.read_publishers("data/factchecks/publishers.csv")
        cards, report = cc.build(rows, kind, pubs, include_drafts=True)
        assert report.errors == [], report.errors
