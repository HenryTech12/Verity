"""Turn a match into a reply. The text is always a card's stored answer or a fixed system line."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

from engine.cards import CANT_CONFIRM, NOT_OUR_AREA, Card, CardStore, LangEntry
from engine.match import Match
from engine.system_lines import line

TYPES = ("answer", "rumour", "factcheck", "inec_statement", "cant_confirm", "not_our_area", "language_check",
         "info", "error")


@dataclass
class Reply:
    type: str
    card_id: str | None
    lang: str
    text: str
    source: dict | None = None
    audio_url: str | None = None
    audio_path: str | None = None  # server-side only, never sent to clients
    phone_text: str | None = None  # server-side only: what the phone says when there's no clip
    # server-side only: the Instagram text, when it differs (no links: they aren't clickable in comments)
    instagram_text: str | None = None
    score: float | None = None
    refused: bool = False
    # off, skipped, ok or fallback: how the Groq router took part (see engine.service._Turn).
    router: str | None = None

    def public(self) -> dict:
        data = asdict(self)
        data.pop("audio_path")
        data.pop("phone_text")
        data.pop("instagram_text")
        return data


def audio_path_for(card_id: str, lang: str, entry: LangEntry | None, audio_dir: str | Path) -> Path | None:
    """The clip for this card and language, if it exists on disk."""
    candidates = []
    if entry is not None and entry.audio:
        candidates.append(Path(entry.audio))
    candidates.append(Path(audio_dir) / f"{card_id}.{lang}.ogg")
    for p in candidates:
        if p.is_file():
            return p
    return None


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_ITEM = re.compile(r",\s*(?:or|and)\s+|,\s*|\s+or\s+")


def spoken_text(text: str) -> str:
    """The text for the phone: drops list items a caller can't use (an email address or an
    @handle), e.g. "call 0700-CALL-INEC, email x@y.ng, or check @inec." -> "call 0700-CALL-INEC."
    Nothing is reworded; text with no "@" is returned unchanged."""
    if "@" not in text:
        return text
    out = []
    for sentence in _SENTENCE.split(text.strip()):
        if "@" not in sentence:
            out.append(sentence)
            continue
        head, colon, tail = sentence.rpartition(":")
        if not colon:
            head, tail = "", sentence
        end = tail.rstrip()[-1:] if tail.rstrip()[-1:] in ".!?" else ""
        items = [i.strip() for i in _ITEM.split(tail.rstrip().rstrip(".!?")) if i.strip()]
        keep = [i for i in items if "@" not in i]
        if not keep:
            continue
        listed = keep[0] if len(keep) == 1 else ", ".join(keep[:-1]) + ", or " + keep[-1]
        out.append(f"{head}{colon} {listed}{end}" if colon else f"{listed}{end}")
    return " ".join(out)


def source_line(source: dict, lang: str = "en") -> str:
    title = (source.get("title") or "").strip()
    section = (source.get("section") or "").strip()
    label = line("source_label", lang)
    if section and section.lower() != "n/a":
        return f"{label} {title}, {section}."
    return f"{label} {title}."


def card_reply(
    card: Card,
    lang: str,
    entry: LangEntry,
    rtype: str,
    audio_dir: str | Path,
    score: float | None = None,
) -> Reply:
    refused = rtype in ("cant_confirm", "not_our_area")
    text = entry.answer.strip()
    source = None
    if rtype in ("answer", "rumour"):
        source = dict(card.source)
        text = f"{text} {source_line(card.source, lang)}"
        if rtype == "rumour":
            text = f"{line('rumour_prefix', lang)} {text}"
    clip = audio_path_for(card.card_id, lang, entry, audio_dir)
    return Reply(
        type=rtype,
        card_id=card.card_id,
        lang=lang,
        text=text,
        source=source,
        audio_url=f"/v1/audio/{card.card_id}/{lang}" if clip else None,
        audio_path=str(clip) if clip else None,
        score=None if score is None else round(float(score), 4),
        refused=refused,
        phone_text=spoken_text(text) if card.kind == "unconfirmed_claim" else None,
    )


def _claim_audio(card_id: str, lang: str, audio_dir) -> Path | None:
    return audio_path_for(card_id, lang, None, audio_dir)


def claim_summary(card, lang: str) -> str:
    """Our summary for the reply, without a closing full stop (the line adds one)."""
    return card.summary_for(lang)[1].rstrip(" .")


def factcheck_reply(card, lang: str, audio_dir, score: float | None = None) -> Reply:
    """A fact-checker's verdict, reported as theirs: "{publisher} checked this claim on {date}
    and rated it "{rating}". Read their check: {url}". No rumour prefix."""
    from engine.factchecks import long_date

    fmt = {"publisher": card.publisher, "date": long_date(card.date), "rating": card.rating,
           "url": card.url, "site": card.site}
    note = line("factcheck_share_note", lang)
    text = f"{line('factcheck_reply', lang, **fmt)} {note}"
    phone = f"{line('factcheck_reply_phone', lang, **fmt)} {note}"
    search = line("factcheck_search", lang, publisher=card.publisher, summary=claim_summary(card, lang))
    # Instagram: the phone line (no link), with the rating in quotes as in every text reply.
    instagram = f"{line('factcheck_reply_phone', lang, **dict(fmt, rating=chr(34) + card.rating + chr(34)))} {search} {note}"
    clip = _claim_audio(card.id, lang, audio_dir)
    return Reply(
        type="factcheck", card_id=card.id, lang=lang, text=text,
        source={"title": card.publisher, "url": card.url, "section": card.date},
        audio_url=f"/v1/audio/{card.id}/{lang}" if clip else None,
        audio_path=str(clip) if clip else None,
        score=None if score is None else round(float(score), 4), refused=False, phone_text=phone,
        instagram_text=instagram,
    )


def statement_reply(card, lang: str, audio_dir, score: float | None = None, also=None) -> Reply:
    """What INEC said: "INEC said on {date}: {summary}. Read the statement: {url}", plus at
    most one "{publisher} has also checked this claim: {url}" line when `also` is a fact-check."""
    from engine.factchecks import long_date

    lang, _ = card.summary_for(lang)  # no Pidgin summary: the whole reply is in English
    fmt = {"date": long_date(card.date), "summary": claim_summary(card, lang), "url": card.url}
    text = line("inec_statement_reply", lang, **fmt)
    if also is not None:
        text = f"{text} {line('factcheck_also', lang, publisher=also.publisher, url=also.url)}"
    clip = _claim_audio(card.id, lang, audio_dir)
    return Reply(
        type="inec_statement", card_id=card.id, lang=lang, text=text,
        source={"title": "INEC press release", "url": card.url, "section": card.date},
        audio_url=f"/v1/audio/{card.id}/{lang}" if clip else None,
        audio_path=str(clip) if clip else None,
        score=None if score is None else round(float(score), 4), refused=False,
        phone_text=line("inec_statement_reply_phone", lang, **fmt),
        instagram_text=line("inec_statement_reply_phone", lang, **fmt),
    )


def system_reply(key: str, lang: str = "en", rtype: str = "info", refused: bool = True, **fmt) -> Reply:
    return Reply(type=rtype, card_id=None, lang=lang, text=line(key, lang, **fmt), refused=refused)


def decide(
    match: Match | None,
    store: CardStore,
    lang: str | None,
    forwarded: bool,
    threshold: float,
    audio_dir: str | Path,
) -> Reply:
    want = lang or (match.lang if match else "en")
    if match is None or match.score < threshold:
        card_id, rtype = CANT_CONFIRM, "cant_confirm"
    elif match.card_id == NOT_OUR_AREA:
        card_id, rtype = NOT_OUR_AREA, "not_our_area"
    else:
        card_id, rtype = match.card_id, ("rumour" if forwarded else "answer")
    found = store.entry_for(card_id, want)
    if found is None:
        if card_id == CANT_CONFIRM:
            # check_ready() guarantees this never happens in a running service.
            return system_reply("internal", want, rtype="error")
        found = store.entry_for(CANT_CONFIRM, want)
        card_id, rtype = CANT_CONFIRM, "cant_confirm"
    used_lang, entry = found
    return card_reply(store.card(card_id), used_lang, entry, rtype, audio_dir, score=match.score if match else None)


def render(reply: Reply, channel: str) -> dict:
    """Shape a reply for a channel."""
    if channel == "whatsapp":
        return {"text": reply.text, "audio_path": reply.audio_path}
    if channel == "instagram":
        return {"text": reply.instagram_text or reply.text}
    if channel == "phone":
        return {"audio_path": reply.audio_path, "fallback_text": reply.phone_text or reply.text}
    return reply.public()
