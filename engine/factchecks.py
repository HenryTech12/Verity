"""Claim cards: INEC statements (S-xxx) and published fact-checks (F-xxx), Part E.

Verity never decides whether a claim is true. For a rumour about an event it reports what INEC
said (with the statement's date and link) or an independent fact-checker's own verdict (with
its date and link), and otherwise says it can't confirm it yet (C-002, else C-000).

- FactCheckStore loads statement_cards.json and factcheck_cards.json (built by
  scripts/export_statements.py and scripts/export_factchecks.py). Only live cards are used
  (drafts too with INCLUDE_DRAFTS=true), and never after their expires_on date.
- FactCheckMatcher ranks them with the answer matcher's TF-IDF index (engine.match._Index) and
  the same normalize() and spelling variants, without changing its scoring. It has its own
  strict threshold, FACTCHECK_THRESHOLD: pointing someone to the wrong check is worse than
  "we can't confirm this yet".
- The reply text is always a checked system line filled with checked card data: publisher,
  date, the publisher's own rating word in quotes, our own summary, and the link.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from engine import LANGS
from engine.match import STOP_WORDS, _Index
from engine.normalize import normalize

FACTCHECK = "factcheck"
STATEMENT = "statement"
KINDS = (FACTCHECK, STATEMENT)
ID_RE = {FACTCHECK: re.compile(r"^F-\d{3}$"), STATEMENT: re.compile(r"^S-\d{3}$")}
STATUSES = ("draft", "checked", "live")
EXPIRING_DAYS = 14
# A claim match must also cover the message: at least this share of its content words must
# appear in the matched card's own texts. TF-IDF ignores words the index has never seen, so
# "The INEC chairman has resigned" scores almost as high as "Is the INEC chairman dead?"
# against a card about a death rumour; the new word ("resigned") is what makes it a different
# claim. Pointing someone to the wrong fact-check is worse than "we can't confirm this yet".
MIN_COVERAGE = 0.75
# A claim needs at least two content words: "How do I vote?" (one: "vote") states no claim.
MIN_CONTENT_WORDS = 2
# Words that ask about a claim rather than state it; they don't count as content.
CLAIM_FILLER = frozenset("""
    true really heard hear say says said saying rumour rumours news message messages claim claims
    people sharing shared share post posts posted forwarded forward whatsapp verify confirm real
    sey abi una dem wetin
""".split())
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


class ClaimCardError(Exception):
    """A claim cards file is invalid."""


@dataclass(frozen=True)
class ClaimCard:
    id: str
    kind: str
    status: str
    publisher: str
    site: str
    url: str
    date: str
    rating: str | None
    summary: dict = field(default_factory=dict)
    paraphrases: dict = field(default_factory=dict)
    topic: str | None = None
    checked_on: str | None = None
    reviewer: str | None = None
    expires_on: str | None = None

    def texts(self, lang: str) -> list[str]:
        return [t for t in [self.summary.get(lang) or "", *self.paraphrases.get(lang, ())] if t]

    def expired(self, today: date) -> bool:
        return bool(self.expires_on) and date.fromisoformat(self.expires_on) < today

    def summary_for(self, lang: str) -> tuple[str, str]:
        """(lang used, summary): the reply language's summary, else English."""
        if (self.summary.get(lang) or "").strip():
            return lang, self.summary[lang].strip()
        return "en", (self.summary.get("en") or "").strip()


def _iso(value, what: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        date.fromisoformat(str(value))
    except ValueError as exc:
        raise ClaimCardError(f"{what} {value!r} is not a date like 2026-12-10") from exc
    return str(value)


def parse_claim_cards(items, kind: str) -> list[ClaimCard]:
    """Check the JSON the export scripts write. The export already enforces the content rules
    (publisher checks, summary length and wording); this guards the shape the server relies on."""
    if not isinstance(items, list):
        raise ClaimCardError("A claim cards file must hold a JSON list.")
    cards: list[ClaimCard] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ClaimCardError("Each claim card must be an object.")
        cid = str(item.get("id") or "")
        if not ID_RE[kind].match(cid) or item.get("kind") != kind:
            raise ClaimCardError(f"Bad {kind} card ID or kind: {cid!r}")
        if cid in seen:
            raise ClaimCardError(f"Claim card {cid} appears more than once")
        seen.add(cid)
        if item.get("status") not in STATUSES:
            raise ClaimCardError(f"Claim card {cid}: unknown status {item.get('status')!r}")
        url = str(item.get("url") or "")
        if not url.startswith("https://"):
            raise ClaimCardError(f"Claim card {cid}: url must be https")
        if kind == FACTCHECK and not (item.get("rating") or "").strip():
            raise ClaimCardError(f"Claim card {cid}: a fact-check needs the publisher's rating")
        summary = {k: str(v or "") for k, v in (item.get("summary") or {}).items() if k in LANGS}
        if not summary.get("en", "").strip():
            raise ClaimCardError(f"Claim card {cid}: an English summary is required")
        paraphrases = {k: tuple(str(p) for p in (v or ()) if str(p).strip())
                       for k, v in (item.get("paraphrases") or {}).items() if k in LANGS}
        cards.append(ClaimCard(
            id=cid, kind=kind, status=item["status"],
            publisher=str(item.get("publisher") or ("INEC" if kind == STATEMENT else "")),
            site=str(item.get("site") or ""), url=url,
            date=_iso(item.get("date"), f"Claim card {cid}: date") or "",
            rating=(str(item["rating"]).strip() if item.get("rating") else None),
            summary=summary, paraphrases=paraphrases, topic=item.get("topic"),
            checked_on=item.get("checked_on"), reviewer=item.get("reviewer"),
            expires_on=_iso(item.get("expires_on"), f"Claim card {cid}: expires_on"),
        ))
        if not cards[-1].date or not cards[-1].publisher:
            raise ClaimCardError(f"Claim card {cid}: date and publisher are required")
    return cards


def load_claim_cards(path: str | Path | None, kind: str) -> list[ClaimCard]:
    """The cards in `path`; none when the file doesn't exist (claim cards are optional)."""
    if not path:
        return []
    p = Path(path)
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ClaimCardError(f"Claim cards file {p} is not valid JSON: {exc}") from exc
    return parse_claim_cards(data, kind)


class FactCheckStore:
    """Statement and fact-check cards plus the rule for which may be used today."""

    def __init__(self, cards: list[ClaimCard], include_drafts: bool = False):
        self.cards = {c.id: c for c in cards}
        self.include_drafts = include_drafts

    @classmethod
    def from_files(cls, factcheck_path, statement_path, include_drafts: bool = False) -> "FactCheckStore":
        cards = load_claim_cards(statement_path, STATEMENT) + load_claim_cards(factcheck_path, FACTCHECK)
        return cls(cards, include_drafts=include_drafts)

    def card(self, card_id: str) -> ClaimCard | None:
        return self.cards.get(card_id)

    def usable(self, card: ClaimCard | None, today: date | None = None) -> bool:
        today = today or date.today()
        return bool(card) and (card.status == "live" or self.include_drafts) and not card.expired(today)

    def usable_cards(self, today: date | None = None) -> list[ClaimCard]:
        return [c for _, c in sorted(self.cards.items()) if self.usable(c, today)]

    def counts(self, today: date | None = None) -> dict:
        """For /v1/health: usable cards per kind and language, and those expiring within 14 days."""
        today = today or date.today()
        usable = self.usable_cards(today)
        per_lang = {
            kind: {lang: sum(1 for c in usable if c.kind == kind and c.texts(lang)) for lang in LANGS
                   if any(c.kind == kind and c.texts(lang) for c in usable)}
            for kind in KINDS
        }
        expiring = sorted(c.id for c in usable
                          if c.expires_on and (date.fromisoformat(c.expires_on) - today).days <= EXPIRING_DAYS)
        return {"statements": per_lang[STATEMENT], "factchecks": per_lang[FACTCHECK], "expiring_soon": expiring}


@dataclass(frozen=True)
class ClaimMatch:
    card: ClaimCard
    lang: str
    score: float
    coverage: float = 1.0


def content_words(text: str) -> set[str]:
    """The words that carry a claim: normalised, without stop words or claim filler."""
    return {w for w in re.findall(r"\w+", text) if w not in STOP_WORDS and w not in CLAIM_FILLER}


def coverage(query_words: set[str], card_words: set[str]) -> float:
    if not query_words:
        return 0.0
    return len(query_words & card_words) / len(query_words)


class FactCheckMatcher:
    """TF-IDF over each usable card's summary and paraphrases, per kind and language. Rebuilt
    when the date changes, so a card is never matched after its expires_on date."""

    def __init__(self, store: FactCheckStore, variants: dict | None = None, langs=LANGS, clock=date.today):
        self.store = store
        self.variants = variants or {}
        self.langs = tuple(langs)
        self.clock = clock
        self._lock = threading.Lock()
        self._built_for: date | None = None
        self._indexes: dict[tuple[str, str], _Index] = {}
        self._words: dict[str, set[str]] = {}
        self._refresh()

    def _refresh(self) -> None:
        today = self.clock()
        if today == self._built_for:
            return
        indexes: dict[tuple[str, str], _Index] = {}
        for kind in KINDS:
            for lang in self.langs:
                texts, ids, seen = [], [], set()
                for card in self.store.usable_cards(today):
                    if card.kind != kind:
                        continue
                    for raw in card.texts(lang):
                        text = normalize(raw, self.variants)
                        if text and (card.id, text) not in seen:
                            seen.add((card.id, text))
                            texts.append(text)
                            ids.append(card.id)
                if texts:
                    indexes[(kind, lang)] = _Index(texts, ids)
        words = {card.id: set().union(*(content_words(normalize(t, self.variants))
                                         for lang in self.langs for t in card.texts(lang)))
                 for card in self.store.usable_cards(today)}
        with self._lock:
            self._indexes, self._words, self._built_for = indexes, words, today

    @property
    def empty(self) -> bool:
        self._refresh()
        return not self._indexes

    def best(self, text: str, kind: str, lang: str | None = None, langs=None) -> ClaimMatch | None:
        """The best card of `kind` whose texts cover the message (MIN_COVERAGE), or None.
        The caller still applies FACTCHECK_THRESHOLD to the score."""
        self._refresh()
        query = normalize(text or "", self.variants)
        if not query:
            return None
        candidates = [lang] if lang is not None else list(langs) if langs is not None else list(self.langs)
        with self._lock:
            indexes, words = self._indexes, self._words
        query_words = content_words(query)
        if len(query_words) < MIN_CONTENT_WORDS:
            return None
        best: ClaimMatch | None = None
        for candidate in candidates:
            index = indexes.get((kind, candidate))
            if index is None:
                continue
            card_id, score, _ = index.best(query)
            covered = coverage(query_words, words.get(card_id, set()))
            if covered < MIN_COVERAGE:
                continue
            if best is None or score > best.score:
                best = ClaimMatch(self.store.card(card_id), candidate, score, covered)
        return best


def long_date(iso: str) -> str:
    """2026-12-12 -> "12 December 2026"."""
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
