"""The Verity pipeline. Every channel (web, WhatsApp, phone, Instagram) calls this."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

from engine import LANGS, __version__
from engine.cards import NOT_OUR_AREA, CardStore
from engine.config import Settings
from engine.log import RequestLog
from engine.match import Matcher, build_matcher
from engine.normalize import load_variants, normalize
from engine.reply import Reply, audio_path_for, decide, system_reply
from engine.system_lines import GREETINGS, PIDGIN_GREETINGS, YORUBA_GREETINGS, language_options, language_question, line
from engine import speech
from engine import langid, triage
from engine.langid import LanguageDetector, load_detector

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


class Verity:
    def __init__(self, settings: Settings, log: RequestLog | None = None):
        settings.require_engine()
        self.settings = settings
        self.log = log if log is not None else RequestLog(settings.log_db)
        self._lock = threading.Lock()
        self._engine = self._build()
        self.detector: LanguageDetector | None = load_detector(settings.langid_path)
        self.sorter: triage.RumourSorter | None = triage.load_sorter(settings.triage_path)

    # -- loading -------------------------------------------------------------

    def _build(self) -> _Engine:
        store = CardStore.from_file(self.settings.cards_path, include_drafts=self.settings.include_drafts)
        store.check_ready()
        variants = load_variants(self.settings.spelling_variants_path)
        matcher = build_matcher(self.settings.matcher, store, variants=variants)
        return _Engine(store=store, variants=variants, matcher=matcher)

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
        reply = self._answer_detected(text, lang, lang_hint, channel, forwarded)
        self._log(channel, reply.lang, reply, t0)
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
        self, text: str, lang: str | None, lang_hint: str | None, channel: str, forwarded: bool
    ) -> Reply:
        """_answer, with the language detector choosing the language when none is given."""
        if lang is None and normalize(text, self._engine.variants) not in GREETINGS:
            chosen = self.detect_language(text, lang_hint)
            if chosen == "ask":
                return self._language_check(lang_hint or "en")
            lang = chosen
        return self._answer(text, lang, None, channel, forwarded)

    def _answer(self, text: str, lang: str | None, langs, channel: str, forwarded: bool) -> Reply:
        engine = self._engine
        if lang is not None and lang not in engine.store.languages():
            return self._not_live(lang)
        norm = normalize(text, engine.variants)
        if norm in GREETINGS:
            greet_lang = self._greeting_lang(norm, lang)
            return system_reply("intro", greet_lang, refused=False)
        match = engine.matcher.best(text, lang=lang, langs=langs)
        if forwarded:
            # Forwards and tags first go through the rumour sorter. An event claim (or
            # an unsure call) never reaches an answer card; the match only sets the language.
            # Without a model file the fallback is the spec's: "treat forwards as event
            # claims", so every forward gets C-000 until the sorter ships.
            if self.sorter is None:
                kind = triage.EVENT
            else:
                kind = triage.route(*self.sorter.classify(text))
            if kind == triage.EVENT or (kind == triage.OFF_TOPIC and (match is None or match.card_id != NOT_OUR_AREA)):
                return decide(None, engine.store, lang or (match.lang if match else None), forwarded,
                              self.settings.threshold, self.settings.audio_dir)
        reply = decide(match, engine.store, lang, forwarded, self.settings.threshold, self.settings.audio_dir)
        if reply.type in ("answer", "rumour") and text.count("?") >= 2:
            reply.text = f"{reply.text} {line('one_question', reply.lang)}"
        return reply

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

    def _greeting_lang(self, norm: str, lang: str | None) -> str:
        """The language of the intro: the given one, else the greeting's, if it is live."""
        if lang is None:
            if norm in PIDGIN_GREETINGS:
                lang = "pcm"
            elif norm in YORUBA_GREETINGS:
                lang = "yo"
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

        if lang is not None:
            reply = self._answer(text, lang, None, channel, forwarded)
        elif result.lang is None and not speech.detects_language(self.settings.stt_provider):
            # This provider (YarnGPT) never reports the language: the text language
            # detector reads the transcript, or, without it, every live language competes.
            reply = self._answer_detected(text, None, None, channel, forwarded)
        elif (
            result.lang is None
            or result.lang_confidence is None
            or result.lang_confidence < self.settings.lang_min
        ):
            reply = self._language_check("en")
        elif result.lang in EN_OR_PCM:
            # Providers usually hear Pidgin as English, so let the matcher choose.
            reply = self._answer(text, None, EN_OR_PCM, channel, forwarded)
        elif result.lang in LANGS:
            reply = self._answer(text, result.lang, None, channel, forwarded)
        else:
            reply = self._not_live(result.lang)
        self._log(channel, reply.lang, reply, t0)
        return reply, text

    # -- helpers ---------------------------------------------------------------

    def audio_file(self, card_id: str, lang: str) -> Path | None:
        """The clip for a known card and language only, so clients can't forge paths."""
        store = self._engine.store
        if lang not in LANGS:
            return None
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
            "models": {
                "language_detector": self.detector is not None,
                "rumour_sorter": self.sorter is not None,
            },
        }

    def _log(self, channel: str, lang: str | None, reply: Reply | None, t0: float, error: str | None = None) -> None:
        self.log.log_request(
            channel=channel,
            lang=lang,
            card_id=reply.card_id if reply else None,
            score=reply.score if reply else None,
            refused=reply.refused if reply else True,
            latency_ms=int((time.monotonic() - t0) * 1000),
            error=error,
        )
