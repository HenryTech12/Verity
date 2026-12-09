"""Phone line over Twilio Voice (Technical spec, "Phone line in detail").

Call flow, one TwiML step per webhook. The call's state travels in the action
URLs (language, questions answered, misses); nothing is stored on our side, and
the caller's number (From/Caller) is never read, logged or stored.

  Greeting  POST /webhooks/phone/voice     "For English, press 1. For Pidgin, press 2."
            No key within 8 s: repeat once, then use English.
  Ask       POST /webhooks/phone/ask       "Please ask your question now." Twilio's own
            speech recognition listens (no recording is made).
  Answer    POST /webhooks/phone/answer    Twilio sends the transcript; Verity answers in
            the chosen language: the card's recorded clip, or its text spoken aloud.
            Nothing heard: "Sorry, I didn't hear a question." First time: back to Ask.
            Second time: Goodbye.
  Menu      (after every answer)           "Press 1 to hear it again, 2 to ask another
            question, or hang up." No key within 8 s: Goodbye.
            POST /webhooks/phone/menu      handles the key.
  Goodbye   "Thank you for calling Verity." then hang up.

At most MAX_QUESTIONS questions per call. Prompts are played from pre-recorded
clips in audio/prompts/<key>.<lang>.ogg when they exist (converted to MP3,
because Twilio <Play> can't play Ogg Opus); otherwise, with VOICE_PROVIDER=yarngpt,
YarnGPT voices them in real time (cached in memory), and if that fails Twilio's
<Say> reads them.

TwiML verbs and attributes follow Twilio's Voice docs
(https://www.twilio.com/docs/voice/twiml). Check them against Twilio's current
docs if a call misbehaves; in particular, check that TWILIO_SPEECH_LANGUAGE
(en-NG) and TWILIO_SAY_LANGUAGE are supported for your account.
"""

import base64
import hashlib
from collections import OrderedDict
import hmac
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlencode
from xml.sax.saxutils import escape, quoteattr

from engine import LANGS
from engine.cards import CANT_CONFIRM, NOT_OUR_AREA
from engine.reply import card_reply, render
from engine.service import InputError
from engine.system_lines import CHOICE_NUMBERS, line

MAX_QUESTIONS = 3
PHONE_LANGS = ("en", "pcm")  # always offered; Yoruba too when phone_langs() allows it
KEY_TIMEOUT = 8  # seconds to wait for a key press
GATHER_TIMEOUT = 6  # seconds of silence before Twilio stops listening for a question
PROMPT_KEYS = ("phone_greeting", "phone_greeting_yo", "phone_ask", "phone_not_heard", "phone_menu", "phone_menu_last", "phone_goodbye")
MAX_SPEECH_CHARS = 500
TTS_CACHE_SIZE = 500
TTS_TIMEOUT = 8.0  # Twilio waits 15 s for TwiML; leave room for the rest


def twilio_signature(auth_token: str, url: str, params) -> str:
    """Twilio's request signature: base64 HMAC-SHA1 of the URL plus every POST
    parameter (name then value) sorted by name."""
    data = url + "".join(f"{k}{v}" for k, v in sorted((str(k), str(v)) for k, v in params))
    digest = hmac.new(auth_token.encode(), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def verify_twilio_signature(auth_token: str, url: str, params, header: str | None) -> bool:
    if not auth_token or not header:
        return False
    return hmac.compare_digest(twilio_signature(auth_token, url, params), header.strip())


class PhoneHandler:
    def __init__(self, verity, settings, tts=None):
        self.verity = verity
        self.settings = settings
        self._lock = threading.Lock()
        self._mp3_cache: dict[tuple[str, float], bytes] = {}
        self._tts_cache: OrderedDict[str, bytes] = OrderedDict()
        if tts is None and settings.voice_provider == "yarngpt" and settings.voice_key:
            from engine.yarngpt import YarnGPTClient

            tts = YarnGPTClient.for_voice(settings, http_timeout=TTS_TIMEOUT)
        self.tts = tts

    def phone_langs(self) -> tuple[str, ...]:
        """English and Pidgin, plus Yoruba once Yoruba cards are live, Twilio has a
        Yoruba speech language (TWILIO_SPEECH_LANGUAGE_YO) and YarnGPT has a Yoruba
        voice (YARNGPT_VOICE_YO): Twilio's own <Say> has no Yoruba voice."""
        yo_ready = (
            "yo" in self.verity.live_languages()
            and bool(self.settings.twilio_speech_language_yo)
            and self.tts is not None
            and self.settings.voice_for("yo") is not None
        )
        return PHONE_LANGS + (("yo",) if yo_ready else ())

    def _lang(self, lang: str) -> str:
        return lang if lang in self.phone_langs() else "en"

    # -- TwiML helpers -----------------------------------------------------------

    def _say(self, text: str) -> str:
        return f"<Say language={quoteattr(self.settings.twilio_say_language)}>{escape(text)}</Say>"

    def _speak(self, text: str, lang: str, base_url: str) -> str:
        """YarnGPT voice via <Play> when configured, else Twilio's <Say>."""
        if self.tts is None:
            return self._say(text)
        voice = self.settings.voice_for(lang)
        key = hashlib.sha256(f"{voice or ''}|{text}".encode()).hexdigest()[:32]
        with self._lock:
            cached = key in self._tts_cache
            if cached:
                self._tts_cache.move_to_end(key)
        if not cached:
            try:
                audio = self.tts.speak(text, voice=voice, output_format="mp3")
            except Exception as exc:  # noqa: BLE001 - fall back to Twilio's voice
                print(f"phone: YarnGPT speech failed, using <Say>: {exc}", file=sys.stderr)
                return self._say(text)
            with self._lock:
                self._tts_cache[key] = audio
                while len(self._tts_cache) > TTS_CACHE_SIZE:
                    self._tts_cache.popitem(last=False)
        return f"<Play>{escape(base_url.rstrip('/'))}/webhooks/phone/tts/{key}.mp3</Play>"

    def tts_mp3(self, key: str) -> bytes | None:
        """Audio made by _speak. Only keys already in the cache exist."""
        with self._lock:
            return self._tts_cache.get(key)

    def _prompt(self, key: str, lang: str, base_url: str) -> str:
        """A phone prompt: its recorded clip if there is one, else spoken."""
        if self._prompt_path(key, lang) is not None:
            return f"<Play>{escape(base_url.rstrip('/'))}/webhooks/phone/prompt/{key}/{lang}.mp3</Play>"
        return self._speak(line(key, lang), lang, base_url)

    def _prompt_path(self, key: str, lang: str) -> Path | None:
        if key not in PROMPT_KEYS or lang not in LANGS:
            return None
        path = Path(self.settings.audio_dir) / "prompts" / f"{key}.{lang}.ogg"
        return path if path.is_file() else None

    @staticmethod
    def _url(path: str, **params) -> str:
        return f"/webhooks/phone/{path}?{urlencode(params)}" if params else f"/webhooks/phone/{path}"

    def _gather_keys(self, inner: str, action: str) -> str:
        attrs = {"input": "dtmf", "numDigits": "1", "timeout": str(KEY_TIMEOUT), "action": action, "method": "POST"}
        return f"<Gather {self._attrs(attrs)}>{inner}</Gather>"

    def _gather_speech(self, inner: str, action: str, lang: str = "en") -> str:
        language = self.settings.twilio_speech_language
        if lang == "yo" and self.settings.twilio_speech_language_yo:
            language = self.settings.twilio_speech_language_yo
        attrs = {
            "input": "speech",
            "language": language,
            "speechTimeout": "auto",
            "timeout": str(GATHER_TIMEOUT),
            "action": action,
            "method": "POST",
        }
        return f"<Gather {self._attrs(attrs)}>{inner}</Gather>"

    @staticmethod
    def _attrs(attrs: dict) -> str:
        return " ".join(f"{k}={quoteattr(v)}" for k, v in attrs.items())

    @staticmethod
    def _redirect(url: str) -> str:
        return f'<Redirect method="POST">{escape(url)}</Redirect>'

    @staticmethod
    def _response(*verbs: str) -> str:
        return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(verbs) + "</Response>"

    def _goodbye(self, lang: str = "en", base_url: str = "") -> list[str]:
        return [self._prompt("phone_goodbye", lang, base_url), "<Hangup/>"]

    # -- call steps --------------------------------------------------------------

    def voice(self, retry: bool = False, base_url: str = "") -> str:
        """Greeting: choose the language with the keypad."""
        fallback = self._url("ask", lang="en", n=0, miss=0) if retry else self._url("voice", retry=1)
        greeting = "phone_greeting_yo" if "yo" in self.phone_langs() else "phone_greeting"
        return self._response(
            self._gather_keys(self._prompt(greeting, "en", base_url), self._url("language", retry=int(retry))),
            self._redirect(fallback),
        )

    def language(self, digits: str | None, retry: bool, base_url: str = "") -> str:
        """The key pressed at the greeting."""
        choice = CHOICE_NUMBERS.get((digits or "").strip())
        if choice not in self.phone_langs():
            return self.voice(retry=True, base_url=base_url) if not retry else self.ask("en", 0, 0, base_url)
        return self.ask(choice, 0, 0, base_url)

    def ask(self, lang: str, n: int, miss: int, base_url: str = "") -> str:
        """Listen for one question."""
        lang = self._lang(lang)
        action = self._url("answer", lang=lang, n=n, miss=miss)
        return self._response(
            self._gather_speech(self._prompt("phone_ask", lang, base_url), action, lang),
            self._redirect(action),  # nothing said: /answer with no SpeechResult
        )

    def answer(self, speech: str | None, n: int, base_url: str, lang: str = "en", miss: int = 0) -> str:
        """Twilio sent what the caller said (or nothing). Answer, then offer the menu."""
        lang = self._lang(lang)
        n, miss = max(0, n), max(0, miss)
        speech = (speech or "").strip()
        if not speech:
            self.verity.log.log_request("phone", lang, None, None, True, 0, error="speech_failed")
            not_heard = self._prompt("phone_not_heard", lang, base_url)
            if miss >= 1:
                return self._response(not_heard, *self._goodbye(lang, base_url))
            action = self._url("answer", lang=lang, n=n, miss=miss + 1)
            return self._response(
                not_heard,
                self._gather_speech(self._prompt("phone_ask", lang, base_url), action, lang),
                self._redirect(action),
            )
        try:
            reply = self.verity.ask(speech[:MAX_SPEECH_CHARS], lang=lang, channel="phone")
            spoken = self._spoken_reply(reply, base_url)
            ref = f"{reply.card_id}.{reply.lang}" if reply.card_id else ""
        except InputError as exc:
            spoken, ref = self._speak(line(exc.code, lang), lang, base_url), ""
        except Exception as exc:  # noqa: BLE001 - Twilio must always get TwiML back
            print(f"phone: error answering: {type(exc).__name__}: {exc}", file=sys.stderr)
            return self._response(self._say(line("internal", "en")), "<Hangup/>")
        return self._response(spoken, *self._menu(lang, n + 1, ref, base_url))

    def menu(self, digits: str | None, lang: str, n: int, ref: str, base_url: str = "") -> str:
        """The key pressed after an answer: 1 hear it again, 2 ask another question."""
        lang = self._lang(lang)
        digit = (digits or "").strip()
        if digit == "1":
            replay = self._replay(ref, base_url)
            if replay is not None:
                return self._response(replay, *self._menu(lang, n, ref, base_url))
            digit = "2"  # nothing to replay (a system line): ask again instead
        if digit == "2" and n < MAX_QUESTIONS:
            return self.ask(lang, n, 0, base_url)
        if digit == "2":
            return self._response(*self._goodbye(lang, base_url))
        return self._response(*self._menu(lang, n, ref, base_url))

    def _menu(self, lang: str, n: int, ref: str, base_url: str) -> list[str]:
        key = "phone_menu" if n < MAX_QUESTIONS else "phone_menu_last"
        action = self._url("menu", lang=lang, n=n, ref=ref)
        return [self._gather_keys(self._prompt(key, lang, base_url), action), *self._goodbye(lang, base_url)]

    def _spoken_reply(self, reply, base_url: str) -> str:
        out = render(reply, "phone")
        if out["audio_path"] and reply.card_id:
            url = f"{base_url.rstrip('/')}/webhooks/phone/audio/{reply.card_id}/{reply.lang}.mp3"
            return f"<Play>{escape(url)}</Play>"
        speak_lang = self._lang(reply.lang)
        return self._speak(out["fallback_text"], speak_lang, base_url)

    def _replay(self, ref: str, base_url: str) -> str | None:
        """Rebuild an answer from its card ID and language (no question text kept)."""
        card_id, _, lang = (ref or "").partition(".")
        store = self.verity.store
        card = store.card(card_id)
        if card is None or lang not in LANGS:
            return None
        found = store.entry_for(card_id, lang)
        if found is None:
            return None
        used_lang, entry = found
        rtype = {CANT_CONFIRM: "cant_confirm", NOT_OUR_AREA: "not_our_area"}.get(card_id, "answer")
        reply = card_reply(card, used_lang, entry, rtype, self.verity.settings.audio_dir)
        return self._spoken_reply(reply, base_url)

    # -- audio -------------------------------------------------------------------

    def audio_mp3(self, card_id: str, lang: str) -> bytes | None:
        """The card's clip converted to MP3 for Twilio <Play>, cached in memory."""
        path = self.verity.audio_file(card_id, lang)
        return None if path is None else self._mp3(path)

    def prompt_mp3(self, key: str, lang: str) -> bytes | None:
        """A recorded prompt converted to MP3. Only known prompt keys are served."""
        path = self._prompt_path(key, lang)
        return None if path is None else self._mp3(path)

    def _mp3(self, path: Path) -> bytes | None:
        key = (str(path), path.stat().st_mtime)
        with self._lock:
            cached = self._mp3_cache.get(key)
        if cached is not None:
            return cached
        if shutil.which("ffmpeg") is None:
            print("phone: ffmpeg is not installed; cannot convert card audio", file=sys.stderr)
            return None
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path),
               "-ac", "1", "-ar", "22050", "-b:a", "48k", "-f", "mp3", "pipe:1"]
        proc = subprocess.run(cmd, capture_output=True, timeout=30, check=False)
        if proc.returncode != 0 or not proc.stdout:
            print(f"phone: could not convert {path.name} to MP3", file=sys.stderr)
            return None
        with self._lock:
            self._mp3_cache[key] = proc.stdout
        return proc.stdout


def build_router(handler: PhoneHandler):
    from fastapi import APIRouter, Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import JSONResponse, Response

    router = APIRouter()
    settings = handler.settings

    def _public_url(request: Request) -> str:
        """The URL Twilio called. Behind a tunnel or proxy, request.url can say http
        where Twilio used https, so PUBLIC_BASE_URL wins when it is set."""
        if settings.public_base_url:
            url = settings.public_base_url.rstrip("/") + request.url.path
            return url + (f"?{request.url.query}" if request.url.query else "")
        return str(request.url)

    def _base_url(request: Request) -> str:
        return settings.public_base_url.rstrip("/") if settings.public_base_url else str(request.base_url).rstrip("/")

    async def _checked_form(request: Request):
        form = await request.form()
        params = list(form.multi_items())
        ok = verify_twilio_signature(
            settings.twilio_auth_token, _public_url(request), params, request.headers.get("X-Twilio-Signature")
        )
        return ok, dict(params)

    def _forbidden():
        return JSONResponse(status_code=403, content={"error": {"code": "forbidden", "message": "Bad signature."}})

    def _twiml(xml: str):
        return Response(content=xml, media_type="application/xml")

    def _int(value, default=0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @router.post("/webhooks/phone/voice")
    async def voice(request: Request):
        ok, _ = await _checked_form(request)
        if not ok:
            return _forbidden()
        xml = await run_in_threadpool(
            handler.voice, request.query_params.get("retry") == "1", _base_url(request)
        )
        return _twiml(xml)

    @router.post("/webhooks/phone/answer")
    async def answer(request: Request):
        ok, form = await _checked_form(request)
        if not ok:
            return _forbidden()
        q = request.query_params
        xml = await run_in_threadpool(
            handler.answer, form.get("SpeechResult"), _int(q.get("n")), _base_url(request),
            q.get("lang", "en"), _int(q.get("miss")),
        )
        return _twiml(xml)

    @router.post("/webhooks/phone/language")
    async def language(request: Request):
        ok, form = await _checked_form(request)
        if not ok:
            return _forbidden()
        xml = await run_in_threadpool(
            handler.language, form.get("Digits"), request.query_params.get("retry") == "1", _base_url(request)
        )
        return _twiml(xml)

    @router.post("/webhooks/phone/ask")
    async def ask(request: Request):
        ok, _ = await _checked_form(request)
        if not ok:
            return _forbidden()
        q = request.query_params
        xml = await run_in_threadpool(
            handler.ask, q.get("lang", "en"), _int(q.get("n")), _int(q.get("miss")), _base_url(request)
        )
        return _twiml(xml)

    @router.post("/webhooks/phone/menu")
    async def menu(request: Request):
        ok, form = await _checked_form(request)
        if not ok:
            return _forbidden()
        q = request.query_params
        xml = await run_in_threadpool(
            handler.menu, form.get("Digits"), q.get("lang", "en"), _int(q.get("n")), q.get("ref", ""),
            _base_url(request),
        )
        return _twiml(xml)

    @router.get("/webhooks/phone/prompt/{key}/{lang}.mp3")
    def prompt(key: str, lang: str):
        data = handler.prompt_mp3(key, lang)
        if data is None:
            return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "No such prompt."}})
        return Response(content=data, media_type="audio/mpeg")

    @router.get("/webhooks/phone/tts/{key}.mp3")
    def tts(key: str):
        data = handler.tts_mp3(key)
        if data is None:
            return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "No such audio."}})
        return Response(content=data, media_type="audio/mpeg")

    @router.get("/webhooks/phone/audio/{card_id}/{lang}.mp3")
    def audio(card_id: str, lang: str):
        data = handler.audio_mp3(card_id, lang)
        if data is None:
            return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "No audio for that card and language."}})
        return Response(content=data, media_type="audio/mpeg")

    return router
