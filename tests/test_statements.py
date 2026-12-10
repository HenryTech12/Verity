"""INEC statement card export rules (scripts/claim_cards.py, E11.2): one test per rule."""

from datetime import date

import pytest

from scripts import claim_cards as cc

TODAY = date(2026, 12, 10)


def row(**kw):
    base = {
        "s_id": "S-001", "status": "live", "statement_date": "2024-12-14",
        "url": "https://inecnigeria.org/news-all/press-release-example/",
        "summary_en": "the rumour that its chairman had died was baseless, and people should disregard it",
        "summary_pcm": "", "paraphrases_en": "INEC chairman is dead|INEC boss died in London hospital|The INEC chairman has died",
        "paraphrases_pcm": "INEC chairman don die", "topic": "misinformation", "checked_on": "2026-12-02",
        "reviewer": "Yusuf", "expires_on": "",
    }
    base.update(kw)
    return base


def errors(*rows, include_drafts=False, partisan=()):
    return cc.build(list(rows), "statement", None, partisan, include_drafts=include_drafts, today=TODAY)[1].errors


def test_a_good_card_exports():
    cards, report = cc.build([row()], "statement", today=TODAY)
    assert report.errors == []
    c = cards[0]
    assert (c["id"], c["kind"], c["publisher"], c["site"], c["date"], c["rating"]) == (
        "S-001", "statement", "INEC", "inecnigeria.org", "2024-12-14", None)


@pytest.mark.parametrize("bad", ["S-1", "F-001", "s-001", ""])
def test_id_format(bad):
    assert any("s_id" in e for e in errors(row(s_id=bad)))


@pytest.mark.parametrize("url", [
    "https://example.com/inec-statement",        # off INEC's domain
    "https://inecnigeria.org.example.com/x",     # look-alike
    "http://inecnigeria.org/x",                  # not https
    "https://fakeinecnigeria.org/x",
    "https://x.com/someoneelse/status/123",      # not INEC's X account
    "https://x.com/inecnigeria",                 # the account, not a post
    "http://x.com/inecnigeria/status/123",       # not https
    "https://x.com.evil.example/inecnigeria/status/123",
])
def test_url_off_inec_domain_is_refused(url):
    assert any("url must be" in e for e in errors(row(url=url)))


def test_inec_subdomain_is_fine():
    assert errors(row(url="https://wp1.inecnigeria.org/press-release")) == []


@pytest.mark.parametrize("url", [
    "https://x.com/inecnigeria/status/1989000000000000000",
    "https://twitter.com/INECNigeria/status/1989000000000000000",
])
def test_a_post_on_inecs_x_account_is_fine(url):
    assert errors(row(url=url)) == []


def test_summary_over_30_words_is_refused():
    assert any("31 words" in e for e in errors(row(summary_en=" ".join(["word"] * 31))))
    assert errors(row(summary_en=" ".join(["word"] * 30))) == []


def test_summary_has_no_urls_partisan_or_verdict_words():
    assert any("URL" in e for e in errors(row(summary_en="see https://inecnigeria.org")))
    assert any("partisan" in e for e in errors(row(summary_en="Party X said it"), partisan=["party x"]))
    assert any("verdict word" in e for e in errors(row(summary_en="the news was fake")))


def test_statement_date_is_required_and_iso():
    assert any("statement_date" in e for e in errors(row(statement_date="")))
    assert any("statement_date" in e for e in errors(row(statement_date="14 Dec 2024")))


def test_paraphrase_counts():
    assert any("paraphrases_en" in e for e in errors(row(paraphrases_en="a|b")))
    assert any("paraphrases_pcm" in e for e in errors(row(paraphrases_pcm="a|b|c|d|e|f")))


def test_live_needs_checked_on_and_reviewer():
    assert any("reviewer" in e for e in errors(row(reviewer="")))


def test_expires_on_must_be_a_date():
    assert any("expires_on" in e for e in errors(row(expires_on="soon")))


def test_unfinished_draft_is_skipped_even_with_drafts():
    cards, report = cc.build([row(status="draft", url="", statement_date="")], "statement",
                             include_drafts=True, today=TODAY)
    assert cards == [] and report.errors == [] and report.skipped


def test_seed_s001_is_a_draft_with_the_demo_paraphrases():
    rows = cc.read_sheet("data/inec_statements/statement_cards.csv", cc.STATEMENT_COLUMNS)
    s001 = next(r for r in rows if r["s_id"] == "S-001")
    assert s001["status"] == "draft"
    assert "INEC chairman don die" in s001["paraphrases_pcm"]
    assert "INEC chairman is dead" in s001["paraphrases_en"] and "London hospital" in s001["paraphrases_en"]
