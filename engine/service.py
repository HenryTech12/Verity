"""The Verity pipeline. Every channel (web, WhatsApp, phone, Instagram) calls this."""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from engine import LANGS, __version__
from engine.cards import CANT_CONFIRM, NOT_OUR_AREA, UNCONFIRMED, CardStore
from engine.config import Settings
from engine.log import RequestLog
from engine.match import Match, Matcher, build_matcher
from engine.normalize import load_variants, normalize
from engine.factchecks import FACTCHECK, STATEMENT, ClaimMatch, FactCheckMatcher, FactCheckStore
from engine.reply import (Reply, audio_path_for, card_reply, decide, factcheck_reply, statement_reply,
                          system_reply)
from engine.system_lines import language_options, language_question, line, small_talk, wants_human
from engine import ocr, speech
from engine import langid, triage
from engine.partisan import is_partisan
from engine.langid import LanguageDetector, load_detector
from engine import router
from engine.router import Labels

MAX_CHARS = 500
EN_OR_PCM = ("en", "pcm")


class InputError(Exception):
    def __init__(self, code: str = "invalid_input", message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


@dataclass(frozen=True)
class _Engine:
    store: CardStore
    variants: dict
    matcher: Matcher
    # INEC statements and published fact-checks (Part E); claim_matcher is None without
    # usable claim cards or without FACTCHECK_THRESHOLD.
    claims: FactCheckStore
    claim_matcher: FactCheckMatcher | None


class _Turn:
    """One message's router state. The router is called at most once, and only when
    a free check (small talk, a language that isn't live) hasn't answered first.

    status: off (ROUTER=off), skipped (the free checks answered), ok (labels),
    fallback (no labels: Groq failed, was slow, or returned something invalid).
    """

    def __init__(self, verity: "Verity", text: str):
        self._verity = verity
        self._text = text
        self._asked = False
        self._labels: Labels | None = None
        self.matched_via: str | None = None

    def labels(self) -> Labels | None:
        v = self._verity
        if not v.settings.router_on or v.groq is None:
            return None
        if not self._asked:
            self._asked = True
            self._labels, error = router.route_status(self._text, v.groq, v.settings)
            if error:
                v.router_error = error
        return self._labels

    @property
    def status(self) -> str:
        if not self._verity.settings.router_on:
            return "off"
        if not self._asked:
            return "skipped"
        return "ok" if self._labels is not None else "fallback"

    @property
    def kind(self) -> str | None:
        return self._labels.kind if self._labels else None

    @property
    def area(self) -> str | None:
        return self._labels.area if self._labels else None


class Verity:
    def __init__(self, settings: Settings, log: RequestLog | None = None):
        settings.require_engine()
        self.settings = settings
        self.log = log if log is not None else RequestLog(settings.log_db)
        self._lock = threading.Lock()
        self._engine = self._build()
        self.detector: LanguageDetector | None = load_detector(settings.langid_path)
        self.sorter: triage.RumourSorter | None = triage.load_sorter(settings.triage_path)
        self.groq = None
        self.router_error: str | None = None
        if settings.router_on:
            from engine.groq_client import GroqClient

            self.groq = GroqClient(settings)

    # -- loading -------------------------------------------------------------

    def _build(self) -> _Engine:
        store = CardStore.from_file(self.settings.cards_path, include_drafts=self.settings.include_drafts)
        store.check_ready()
        variants = load_variants(self.settings.spelling_variants_path)
        matcher = build_matcher(self.settings.matcher, store, variants=variants)
        claims = FactCheckStore.from_files(self.settings.factcheck_cards_path, self.settings.statement_cards_path,
                                           include_drafts=self.settings.include_drafts)
        claim_matcher = None
        if claims.cards:
            if self.settings.factcheck_threshold is None:
                print("warning: claim cards are present but FACTCHECK_THRESHOLD is not set, so none are used "
                      "(run scripts/choose_factcheck_threshold.py)", file=sys.stderr)
            else:
                claim_matcher = FactCheckMatcher(claims, variants=variants)
        return _Engine(store=store, variants=variants, matcher=matcher, claims=claims, claim_matcher=claim_matcher)

    def reload(self) -> int:
        """Rebuild from disk. On error the old engine stays live and the error is raised."""
        with self._lock:
            engine = self._build()
            self._engine = engine
            langid.clear_cache()
            triage.clear_cache()
            self.detector = load_detector(self.settings.langid_path)
            self.sorter = triage.load_sorter(self.settings.triage_path)
        return engine.store.live_count()

    @property
    def store(self) -> CardStore:
        return self._engine.store

    # -- text ------------------------------------------------------------------

    def ask(
        self,
        text: str,
        lang: str | None = None,
        channel: str = "web",
        forwarded: bool = False,
        lang_hint: str | None = None,
    ) -> Reply:
        """Answer a typed question. `lang` fixes the language; `lang_hint` (a
        language the user chose earlier) is used only when the detector is unsure."""
        t0 = time.monotonic()
        try:
            text = (text or "").strip()
            if not text or len(text) > MAX_CHARS:
                raise InputError("invalid_input")
            if lang is not None and lang not in LANGS:
                raise InputError("invalid_input", f"unknown language {lang!r}")
        except InputError as exc:
            self._log(channel, lang, None, t0, error=exc.code)
            raise
        turn = _Turn(self, text)
        reply = self._answer_detected(text, lang, lang_hint, channel, forwarded, turn)
        reply.router = turn.status
        self._log(channel, reply.lang, reply, t0, turn=turn)
        return reply

    def detect_language(self, text: str, lang_hint: str | None = None) -> str | None:
        """The language to answer in, "ask" for the language question, or None to let
        every live language compete (no detector: the fallback)."""
        if self.detector is None:
            return None
        detected, confidence = self.detector.detect(text)
        if detected is None:
            return None
        if confidence is not None and confidence >= self.settings.lang_min:
            return detected
        if lang_hint in LANGS:
            return lang_hint
        return "ask"

    def _answer_detected(
        self, text: str, lang: str | None, lang_hint: str | None, channel: str, forwarded: bool,
        turn: _Turn | None = None,
    ) -> Reply:
        """_answer, with the language detector choosing the language when none is given."""
        norm = normalize(text, self._engine.variants)
        if lang is None and small_talk(norm) is None and not wants_human(norm):
            chosen = self.detect_language(text, lang_hint)
            if chosen == "ask":
                # The router's language label, when there is one and it's live, saves asking.
                labels = turn.labels() if turn else None
                if labels is None or labels.lang not in self.live_languages():
                    if self._matches_nothing(text):
                        # "Hu", "asdf": no card passes the threshold in any language, so the
                        # answer is C-000 whichever language is picked. Skip the question.
                        live = self.live_languages()
                        chosen = lang_hint if lang_hint in live else "en"
                        return self._answer(text, chosen, None, channel, forwarded, turn)
                    return self._language_check(lang_hint or "en")
                chosen = labels.lang
            lang = chosen
        return self._answer(text, lang, None, channel, forwarded, turn)

    def _matches_nothing(self, text: str) -> bool:
        """True when no answer card, in any language, passes THRESHOLD for `text`."""
        match = self._engine.matcher.best(text)
        return match is None or match.score < self.settings.threshold

    def _answer(
        self, text: str, lang: str | None, langs, channel: str, forwarded: bool, turn: _Turn | None = None
    ) -> Reply:
        engine = self._engine
        if lang is not None and lang not in engine.store.languages():
            return self._not_live(lang)
        norm = normalize(text, engine.variants)
        if wants_human(norm):
            return self._human_help(lang)
        chat = small_talk(norm)
        if chat is not None:
            key, chat_lang = chat
            if key == "intro" and lang is None and chat_lang is not None and chat_lang not in self.live_languages():
                # "Bawo ni" while Yoruba isn't live: say so (in English, which needs no
                # review) rather than an English intro that looks like it wasn't understood.
                return self._not_live(chat_lang)
            return system_reply(key, self._small_talk_lang(chat_lang, lang), refused=False)
        if not forwarded and is_partisan(norm):
            # A typed question asking for a view on candidates or parties gets C-001 whatever
            # the matcher picks: a reworded one can share election words with an answer card.
            # It returns before the router, so the question is never sent to Groq. Forwards
            # keep their own path (rumour sorter, C-000 fallback).
            match = engine.matcher.best(text, lang=lang, langs=langs)
            return self._card_reply(NOT_OUR_AREA, "not_our_area", lang or (match.lang if match else None))
        # The free checks are done: from here the router may be asked (ROUTER=groq).
        labels = turn.labels() if turn else None
        match = engine.matcher.best(text, lang=lang, langs=langs)
        refuse_lang = lang or (match.lang if match else None)
        if labels is not None and labels.kind == "partisan":
            return self._card_reply(NOT_OUR_AREA, "not_our_area", refuse_lang)
        if forwarded:
            # Forwards and tags first go through the rumour sorter. An event claim (or
            # an unsure call) never reaches an answer card; the match only sets the language.
            # Without a model file the fallback is the spec's: "treat forwards as event
            # claims", so every forward gets C-000 until the sorter ships. The router can
            # only make this stricter: an event_claim label also gives C-000.
            if self.sorter is None:
                kind = triage.EVENT
            else:
                kind = triage.route(*self.sorter.classify(text))
            if labels is not None and labels.kind == "event_claim":
                kind = triage.EVENT
            if kind == triage.EVENT:
                return self._event_claim(text, lang, langs, refuse_lang, forwarded)
            if kind == triage.OFF_TOPIC and (match is None or match.card_id != NOT_OUR_AREA):
                return decide(None, engine.store, refuse_lang, forwarded,
                              self.settings.threshold, self.settings.audio_dir)
        elif labels is not None and labels.kind == "event_claim":
            # A typed claim about an event is handled like a forwarded one.
            return self._event_claim(text, lang, langs, refuse_lang, forwarded)
        reply = decide(match, engine.store, lang, forwarded, self.settings.threshold, self.settings.audio_dir)
        if reply.type == "not_our_area" and labels is not None and labels.kind == "question":
            # The original text landed on the partisan card (C-001), but the labels say it's an
            # ordinary question ("When is election" matching "Who go win election?"). Don't
            # call it partisan: try pass 2, else C-000. Only a "partisan" label gives C-001.
            reply = self._after_pass_one(labels, lang, match, forwarded, turn) or decide(
                None, engine.store, refuse_lang, forwarded, self.settings.threshold, self.settings.audio_dir)
        elif reply.type == "cant_confirm" and labels is not None:
            reply = self._after_pass_one(labels, lang, match, forwarded, turn) or reply
        elif turn is not None and match is not None and reply.type != "cant_confirm":
            turn.matched_via = "original"
        if reply.type == "cant_confirm":
            # No answer card: a typed "is it true INEC chairman died?" may still match an INEC
            # statement or a published fact-check. Otherwise C-000, as before.
            reply = self._claim_reply(text, lang, langs) or reply
        elif reply.type == "not_our_area" and labels is None and match is not None:
            # The partisan card came from the matcher alone (election words: "Is it true the
            # governorship election has been moved?"). A claim card that passes its own strict
            # threshold and scores higher is the better reply. A "partisan" label always gives C-001.
            claim = self._claim_reply(text, lang, langs)
            if claim is not None and claim.score is not None and claim.score > match.score:
                reply = claim
        elif reply.type == "rumour":
            # A forwarded rumour about the rules: the answer card, plus at most one line
            # when a published fact-check of the same claim also passes FACTCHECK_THRESHOLD.
            also = self._claim_best(text, FACTCHECK, lang, langs)
            if also is not None:
                reply.instagram_text = reply.text
                reply.text = f"{reply.text} {line('factcheck_also', reply.lang, publisher=also.card.publisher, url=also.card.url)}"
        if reply.type in ("answer", "rumour") and text.count("?") >= 2:
            reply.text = f"{reply.text} {line('one_question', reply.lang)}"
        return reply

    # -- rumours: INEC statements, published fact-checks, "can't confirm yet" ----------------

    def _claim_best(self, text: str, kind: str, lang: str | None, langs=None) -> ClaimMatch | None:
        """The best usable claim card of `kind` that passes FACTCHECK_THRESHOLD, or None."""
        matcher = self._engine.claim_matcher
        if matcher is None:
            return None
        found = matcher.best(text, kind, lang=lang, langs=langs)
        if found is None or found.score < self.settings.factcheck_threshold:
            return None
        return found

    def _claim_reply(self, text: str, lang: str | None, langs=None) -> Reply | None:
        """INEC first: an S-card (plus at most one "also checked" line for an F-card of the same
        claim), else an F-card. None when nothing passes the threshold.

        The reply is in `lang` (given, or from the language detector), else English: claim
        indexes are small, so which language's index scores higher says little about the
        message's language, and the claim summaries are written in English first."""
        statement = self._claim_best(text, STATEMENT, lang, langs)
        factcheck = self._claim_best(text, FACTCHECK, lang, langs)
        audio_dir = self.settings.audio_dir
        reply_lang = lang or "en"
        if statement is not None:
            return statement_reply(statement.card, reply_lang, audio_dir, statement.score,
                                   also=factcheck.card if factcheck else None)
        if factcheck is not None:
            return factcheck_reply(factcheck.card, reply_lang, audio_dir, factcheck.score)
        return None

    def _event_claim(self, text: str, lang: str | None, langs, refuse_lang: str | None, forwarded: bool) -> Reply:
        """A claim about an event: what INEC or a fact-checker published, else "we can't confirm
        this yet" (C-002) when it's live in the reply language, else C-000. Never a verdict of ours."""
        found = self._claim_reply(text, lang, langs)
        if found is not None:
            return found
        store = self._engine.store
        want = refuse_lang or "en"
        if store.usable(UNCONFIRMED, want):
            return card_reply(store.card(UNCONFIRMED), want, store.card(UNCONFIRMED).langs[want],
                              "cant_confirm", self.settings.audio_dir)
        return decide(None, store, refuse_lang, forwarded, self.settings.threshold, self.settings.audio_dir)

    def replay(self, card_id: str, lang: str) -> Reply | None:
        """Rebuild a reply from its card ID and language alone (the phone's "hear it again")."""
        if lang not in LANGS:
            return None
        engine = self._engine
        claim = engine.claims.card(card_id)
        if claim is not None:
            if not engine.claims.usable(claim):
                return None
            if claim.kind == STATEMENT:
                return statement_reply(claim, lang, self.settings.audio_dir)
            return factcheck_reply(claim, lang, self.settings.audio_dir)
        store = engine.store
        card = store.card(card_id)
        found = store.entry_for(card_id, lang) if card else None
        if found is None:
            return None
        used_lang, entry = found
        rtype = {CANT_CONFIRM: "cant_confirm", UNCONFIRMED: "cant_confirm",
                 NOT_OUR_AREA: "not_our_area"}.get(card_id, "answer")
        return card_reply(card, used_lang, entry, rtype, self.settings.audio_dir)

    def _after_pass_one(
        self, labels: Labels, lang: str | None, match: Match | None, forwarded: bool, turn: _Turn
    ) -> Reply | None:
        """When the original text found no card: small talk gets the intro, and a
        question gets pass 2. None keeps C-000.

        Pass 2 matches the clean English version against the English cards with the
        same index as pass 1 (a smaller index per area scores differently), and keeps
        the best card only if its topic is the labelled area."""
        live = self.live_languages()
        want = lang or (labels.lang if labels.lang in live else None) or (match.lang if match else "en")
        if labels.kind == "small_talk":
            return system_reply("intro", want if want in ("pcm", "yo") and want in live else "en", refused=False)
        if labels.kind != "question":
            return None
        store = self._engine.store
        threshold = self.settings.clean_threshold
        for clean in labels.clean:
            found = self._engine.matcher.best(clean, lang="en")
            if found is None or found.score < threshold or found.card_id in (CANT_CONFIRM, NOT_OUR_AREA):
                continue
            if store.card(found.card_id).topic != labels.area:
                continue
            # The card's own entry in the reply language (else entry_for's English fallback).
            reply = decide(found, self._engine.store, want, forwarded, threshold, self.settings.audio_dir)
            if reply.type in ("answer", "rumour"):
                turn.matched_via = "clean"
                return reply
        return None

    def _card_reply(self, card_id: str, rtype: str, lang: str | None) -> Reply:
        store = self._engine.store
        used_lang, entry = store.entry_for(card_id, lang or "en")
        return card_reply(store.card(card_id), used_lang, entry, rtype, self.settings.audio_dir)

    def live_languages(self) -> list[str]:
        """Languages with live cards, in LANGS order."""
        live = self._engine.store.languages()
        return [code for code in LANGS if code in live]

    def _language_check(self, lang: str) -> Reply:
        """"English or Pidgin? Reply 1 ..." listing every live language a voter can pick."""
        return Reply(type="language_check", card_id=None, lang=lang,
                     text=language_question(self.live_languages()), refused=True)

    def _not_live(self, lang: str | None) -> Reply:
        return system_reply("language_not_live", "en", language=lang,
                            options=language_options(self.live_languages()))

    def _human_help(self, lang: str | None) -> Reply:
        """How to reach the team and INEC: a fixed line, never the matcher, Groq or a card."""
        contact = self.settings.support_contact.strip()
        reply_lang = lang if lang in self.live_languages() else "en"
        if contact:
            return system_reply("human_help", reply_lang, refused=False, contact=contact)
        return system_reply("human_help_inec", reply_lang, refused=False)

    def _small_talk_lang(self, words_lang: str | None, lang: str | None) -> str:
        """The language of a small-talk reply: the given one, else the words', if live."""
        lang = lang or words_lang
        return lang if lang in ("pcm", "yo") and lang in self.live_languages() else "en"

    # -- audio -----------------------------------------------------------------

    def ask_audio(
        self,
        audio: bytes,
        mime_type: str | None,
        channel: str = "web",
        lang: str | None = None,
        forwarded: bool = False,
    ) -> tuple[Reply, str]:
        """Answer a spoken question. Returns (reply, transcript); the transcript is never logged."""
        t0 = time.monotonic()
        if lang is not None and lang not in LANGS:
            self._log(channel, lang, None, t0, error="invalid_input")
            raise InputError("invalid_input", f"unknown language {lang!r}")
        try:
            result = speech.transcribe(audio, mime_type, self.settings, lang_hint=lang)
        except speech.SpeechError as exc:
            self._log(channel, lang, None, t0, error=exc.code)
            raise
        text = result.text[:MAX_CHARS]
        turn = _Turn(self, text)

        if lang is not None:
            reply = self._answer(text, lang, None, channel, forwarded, turn)
        elif result.lang is None and not speech.detects_language(self.settings.stt_provider):
            # This provider (YarnGPT) never reports the language: the text language
            # detector reads the transcript, or, without it, every live language competes.
            reply = self._answer_detected(text, None, None, channel, forwarded, turn)
        elif (
            result.lang is None
            or result.lang_confidence is None
            or result.lang_confidence < self.settings.lang_min
        ):
            reply = self._language_check("en")
        elif result.lang in EN_OR_PCM:
            # Providers usually hear Pidgin as English, so let the matcher choose.
            reply = self._answer(text, None, EN_OR_PCM, channel, forwarded, turn)
        elif result.lang in LANGS:
            reply = self._answer(text, result.lang, None, channel, forwarded, turn)
        else:
            reply = self._not_live(result.lang)
        reply.router = turn.status
        self._log(channel, reply.lang, reply, t0, turn=turn)
        return reply, text

    def ask_image(
        self,
        image: bytes,
        mime_type: str | None,
        channel: str = "web",
        caption: str = "",
        lang: str | None = None,
        lang_hint: str | None = None,
    ) -> tuple[Reply, str]:
        """Answer a screenshot, poster or forwarded image. Returns (reply, text read); the
        text is never logged.

        The text in the image (plus any caption) is handled like a forwarded message: an
        INEC statement or published fact-check that matches it, else "we can't confirm
        this yet". Verity never judges the image itself. It never asks "English or
        Pidgin?" for an image: unsure means the language chosen earlier, else English.
        """
        t0 = time.monotonic()
        if lang is not None and lang not in LANGS:
            self._log(channel, lang, None, t0, error="invalid_input")
            raise InputError("invalid_input", f"unknown language {lang!r}")
        try:
            lines = ocr.read_lines(image, mime_type, self.settings)
        except ocr.OcrError as exc:
            self._log(channel, lang, None, t0, error=exc.code)
            raise
        caption = (caption or "").strip()
        text = " ".join(part for part in [caption, *lines] if part)[:MAX_CHARS]
        live = self.live_languages()
        if lang is None:
            chosen = self.detect_language(text, lang_hint) if text else None
            if chosen in (None, "ask") or chosen not in live:
                chosen = lang_hint if lang_hint in live else ("en" if "en" in live else None)
            lang = chosen
        turn = _Turn(self, text) if text else None
        # A screenshot carries other text too (a page name, "share this", the time), which
        # can keep the whole from matching. So the caption, each line and each run of a few
        # lines are also tried against INEC statements and fact-checks; the best that passes
        # the same coverage check and FACTCHECK_THRESHOLD wins.
        found = None
        for part in [caption, *ocr.segments(lines)] if text else []:
            claim = self._claim_reply(part[:MAX_CHARS], lang, None) if part else None
            if claim is not None and (found is None or (claim.score or 0) > (found.score or 0)):
                found = claim
        if found is not None:
            reply = found
        elif text:
            reply = self._answer(text, lang, None, channel, True, turn)
        else:
            # Nothing readable: no claim to look up, so "we can't confirm this yet".
            reply = self._event_claim("", lang, None, lang, True)
        if turn is not None:
            reply.router = turn.status
        self._log(channel, reply.lang, reply, t0, turn=turn, error=None if text else "no_text")
        return reply, text

    def image_text(self, image: bytes, mime_type: str | None) -> str:
        """Only the text read from an image (for Instagram, which answers it as a forward)."""
        return ocr.read_text(image, mime_type, self.settings)

    def images_enabled(self) -> bool:
        return ocr.enabled(self.settings)

    # -- helpers ---------------------------------------------------------------

    def audio_file(self, card_id: str, lang: str) -> Path | None:
        """The clip for a known card and language only, so clients can't forge paths."""
        store = self._engine.store
        if lang not in LANGS:
            return None
        claim = self._engine.claims.card(card_id)
        if claim is not None:
            return audio_path_for(claim.id, lang, None, self.settings.audio_dir)
        card = store.card(card_id)
        if card is None or lang not in card.langs:
            return None
        return audio_path_for(card.card_id, lang, card.langs[lang], self.settings.audio_dir)

    def health(self) -> dict:
        store = self._engine.store
        missing = 0
        for lang in LANGS:
            for card, entry in store.usable_entries(lang):
                if audio_path_for(card.card_id, lang, entry, self.settings.audio_dir) is None:
                    missing += 1
        return {
            "status": "ok",
            "version": __version__,
            "cards_live": store.live_count(),
            "audio_missing": missing,
            "languages": store.languages(),
            "include_drafts": store.include_drafts,
            "claims": self._claims_health(),
            "models": {
                "language_detector": self.detector is not None,
                "rumour_sorter": self.sorter is not None,
                "image_reader": self.settings.ocr_provider if self.images_enabled() else None,
            },
            "router": {
                "mode": self.settings.router,
                "model": self.settings.groq_model if self.settings.router_on else None,
                "last_error_code": self.router_error,
            },
        }

    def _claims_health(self) -> dict:
        """Live INEC statement and fact-check cards per language, those expiring within 14 days,
        and the clips still missing (the phone and voice notes need one per card and language)."""
        claims = self._engine.claims
        counts = claims.counts()
        missing = sorted(
            f"{card.id}.{lang}" for card in claims.usable_cards() for lang in LANGS
            if card.texts(lang) and audio_path_for(card.id, lang, None, self.settings.audio_dir) is None
        )
        return {
            "threshold": self.settings.factcheck_threshold,
            "in_use": self._engine.claim_matcher is not None,
            "statements_live": counts["statements"],
            "factchecks_live": counts["factchecks"],
            "expiring_soon": counts["expiring_soon"],
            "audio_missing": missing,
        }

    def _log(
        self, channel: str, lang: str | None, reply: Reply | None, t0: float, error: str | None = None,
        turn: _Turn | None = None,
    ) -> None:
        """Labels only: never the message, the transcript or the router's clean version."""
        self.log.log_request(
            channel=channel,
            lang=lang,
            card_id=reply.card_id if reply else None,
            score=reply.score if reply else None,
            refused=reply.refused if reply else True,
            latency_ms=int((time.monotonic() - t0) * 1000),
            error=error,
            router=turn.status if turn else None,
            router_kind=turn.kind if turn else None,
            router_area=turn.area if turn else None,
            matched_via=turn.matched_via if turn else None,
        )
