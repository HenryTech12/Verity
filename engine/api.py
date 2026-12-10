"""HTTP API. Start with:  uvicorn engine.api:create_app --factory --reload   (docs at /docs)"""

from __future__ import annotations

import hmac
import html
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, Header, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from engine import __version__
from engine.cards import CardError
from engine.config import Settings
from engine.service import InputError, Verity
from engine.ocr import MAX_BYTES as OCR_MAX_BYTES, OcrError
from engine.speech import MAX_BYTES, SpeechError
from engine.system_lines import line

Lang = Literal["en", "pcm", "yo", "ha", "ig"]
Channel = Literal["whatsapp", "phone", "instagram", "web", "eval"]

STATUS = {
    "invalid_input": 400,
    "invalid_cards": 400,
    "unauthorized": 401,
    "not_found": 404,
    "audio_too_long": 413,
    "unsupported_audio": 415,
    "unsupported_image": 415,
    "rate_limited": 429,
    "internal": 500,
    "speech_failed": 502,
    "image_failed": 502,
}


class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    lang: Optional[Lang] = None
    channel: Channel = "web"
    forwarded: bool = False


def error_response(code: str, message: str | None = None) -> JSONResponse:
    if message is None:
        message = line(code) if code in _LINE_CODES else code.replace("_", " ")
    return JSONResponse(status_code=STATUS.get(code, 500), content={"error": {"code": code, "message": message}})


_LINE_CODES = {"invalid_input", "audio_too_long", "unsupported_audio", "speech_failed", "rate_limited", "internal",
               "image_failed", "unsupported_image"}


class CatchErrors:
    """Turns an unhandled exception into our JSON 500 inside the middleware stack.

    Starlette sends `Exception` handlers from ServerErrorMiddleware, which sits
    outside every user middleware, so a 500 made there skips CORSMiddleware and
    the browser reports a CORS error instead of our JSON. Added before
    CORSMiddleware, this runs inside it, so the 500 gets the CORS headers too.
    https://www.starlette.io/exceptions/ (500 handlers run in ServerErrorMiddleware)
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def send_wrapper(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            if started:
                raise  # too late for a JSON body: let ServerErrorMiddleware handle it
            print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
            await error_response("internal")(scope, receive, send)


# https://www.starlette.io/middleware/#corsmiddleware
# Starlette always adds the CORS-safelisted headers (Accept, Accept-Language, Content-Language).
# Only what the browser demo needs. X-Reload-Token is deliberately absent:
# /v1/reload stays a server-side call, never a browser one.
CORS_METHODS = ["GET", "POST", "OPTIONS"]
CORS_HEADERS = ["Content-Type"]
CORS_MAX_AGE = 600


PRIVACY_TEMPLATE = Path(__file__).with_name("privacy.html")
PRIVACY_UPDATED = "10 December 2026"
SPEECH_NAMES = {"yarngpt": "YarnGPT", "deepgram": "Deepgram"}


# What the privacy page says about Groq follows "Your Data in GroqCloud",
# https://console.groq.com/docs/your-data (read 9 December 2026):
# - "By default, Groq does not retain customer data for inference requests."
# - Inputs and outputs may be logged temporarily only when troubleshooting errors that
#   degrade platform reliability or investigating suspected abuse; "These logs are
#   retained for up to 30 days, unless legally required to retain longer."
# - "When ZDR is enabled, Groq will not retain customer data for system reliability and
#   abuse monitoring." Chat completions are ZDR eligible.
# - "All customer data is retained in Google Cloud Platform (GCP) buckets located in the
#   United States." ... "Where applicable, Customers can rely on standard contractual clauses
#   (SCCs) for transfers between third countries and the U.S." Reread 10 December 2026: the page
#   says where retained data is stored, but not where inference runs, and the docs have no
#   regions page (https://console.groq.com/docs/regions is a 404), so the privacy page says
#   exactly that.
# Groq Services Agreement, https://console.groq.com/docs/legal/services-agreement (last
# modified 22 June 2026), section 4.2: "Groq does not access, use, store, or retain Inputs or
# Outputs except as necessary to provide Cloud Services, in accordance with the Customer's
# permission or instruction, comply with the applicable law, ensure the reliable operation of
# the Cloud Services, or confirm Customer's compliance with the AUP." and "For clarity, Groq is
# not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or
# other models, unless explicitly granted permission or instructed by Customer." Verity never
# gives that permission.
# Groq Data Processing Addendum, https://console.groq.com/docs/legal/customer-data-processing-addendum,
# section 2.3: Groq processes personal data only to provide the services, on the customer's
# documented instructions, or as the law requires, and "will not 'sell' or 'share'" it.
GROQ_LINE = (
    "  <li><strong>Groq</strong> receives the text of your question (typed, or turned into text from a\n"
    "    voice note or a call) only to label it: what kind of message it is, its topic and its language.\n"
    "    Verity uses the labels to pick a checked answer; Groq never writes the answers, and Verity's log\n"
    "    keeps only the labels, never your words. Before the text is sent, Verity removes email\n"
    "    addresses, phone numbers, other long numbers and ID codes such as your VIN. Groq's terms don't\n"
    "    allow it to use this text to train any model, or to sell or share it. {retention}\n"
    "    Groq is a United States company. Its documentation doesn't say in which country it processes the text,\n"
    "    and says any data it keeps is stored in the United States. Sending your text to Groq is\n"
    "    therefore a transfer of personal data out of Nigeria under the Nigeria Data Protection Act 2023.</li>\n"
)
GROQ_RETENTION = {
    True: "Zero Data Retention is switched on for Verity, so Groq does not keep it.",
    False: (
        "Groq does not keep it by default. It may keep it for up to 30 days (longer only if the\n"
        "    law requires) when troubleshooting failures or investigating abuse, stored in the United States."
    ),
}


def privacy_page(settings: Settings) -> str:
    """The privacy policy, filled in from settings (speech providers and contact)."""
    stt = settings.stt_provider.strip().lower()
    voice = settings.voice_provider.strip().lower()
    jobs: dict[str, list[str]] = {}
    if stt:
        jobs.setdefault(stt, []).append("turns voice notes into text")
    if voice:
        jobs.setdefault(voice, []).append("reads answers aloud")
    speech = "".join(
        f"  <li><strong>{html.escape(SPEECH_NAMES.get(name, name))}</strong> {' and '.join(what)}.</li>\n"
        for name, what in jobs.items()
    )
    contact = settings.privacy_contact.strip()
    contact_html = (
        f'<p>Questions about this policy: <a href="mailto:{html.escape(contact)}">{html.escape(contact)}</a></p>\n'
        if "@" in contact and " " not in contact
        else (f"<p>Questions about this policy: {html.escape(contact)}</p>\n" if contact else "")
    )
    return (
        PRIVACY_TEMPLATE.read_text(encoding="utf-8")
        .replace("{{UPDATED}}", PRIVACY_UPDATED)
        .replace("{{SPEECH}}\n", speech)
        .replace("{{GROQ}}\n", GROQ_LINE.format(retention=GROQ_RETENTION[settings.groq_zdr]) if settings.router_on else "")
        .replace("{{CONTACT}}\n", contact_html)
    )


def create_app(
    settings: Settings | None = None,
    verity: Verity | None = None,
    graph=None,
    ig_client=None,
    start_background: bool = True,
) -> FastAPI:
    """start_background=False keeps the Instagram poller thread off (tests)."""
    settings = settings or (verity.settings if verity else Settings.from_env())
    verity = verity or Verity(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        poller = getattr(app.state, "instagram_poller", None)
        if poller is not None and start_background:
            poller.start()
        try:
            yield
        finally:
            if poller is not None:
                poller.stop()

    app = FastAPI(
        title="Verity",
        version=__version__,
        description="Answers voters' questions with pre-written, human-checked INEC answer cards. No generated answers.",
        lifespan=lifespan,
    )
    app.state.verity = verity
    app.state.settings = settings

    # The last middleware added runs first, so CatchErrors sits inside CORSMiddleware.
    app.add_middleware(CatchErrors)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=CORS_METHODS,
            allow_headers=CORS_HEADERS,
            allow_credentials=False,
            max_age=CORS_MAX_AGE,
        )

    @app.exception_handler(InputError)
    async def _input_error(request: Request, exc: InputError):
        return error_response(exc.code if exc.code in STATUS else "invalid_input")

    @app.exception_handler(SpeechError)
    async def _speech_error(request: Request, exc: SpeechError):
        return error_response(exc.code)

    @app.exception_handler(OcrError)
    async def _ocr_error(request: Request, exc: OcrError):
        return error_response(exc.code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return error_response("invalid_input")

    @app.exception_handler(Exception)
    async def _internal(request: Request, exc: Exception):
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return error_response("internal")

    @app.post("/v1/ask")
    def ask(body: AskRequest):
        reply = verity.ask(body.text, lang=body.lang, channel=body.channel, forwarded=body.forwarded)
        return reply.public()

    @app.post("/v1/ask/audio")
    async def ask_audio(
        file: UploadFile = File(...),
        channel: Channel = Form("web"),
        lang: Optional[Lang] = Form(None),
        forwarded: bool = Form(False),
    ):
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return error_response("audio_too_long")
        reply, transcript = await run_in_threadpool(
            verity.ask_audio, data, file.content_type, channel, lang, forwarded
        )
        del data
        return {**reply.public(), "transcript": transcript}

    @app.post("/v1/ask/image")
    async def ask_image(
        file: UploadFile = File(...),
        channel: Channel = Form("web"),
        lang: Optional[Lang] = Form(None),
        caption: str = Form("", max_length=500),
    ):
        """A screenshot or poster: the text in it is matched like a forwarded message."""
        data = await file.read(OCR_MAX_BYTES + 1)
        if len(data) > OCR_MAX_BYTES:
            return error_response("unsupported_image")
        reply, text = await run_in_threadpool(
            verity.ask_image, data, file.content_type, channel, caption, lang
        )
        del data
        return {**reply.public(), "text_read": text}

    @app.get("/v1/audio/{card_id}/{lang}")
    def audio(card_id: str, lang: str):
        path = verity.audio_file(card_id, lang)
        if path is None:
            return error_response("not_found", "No audio for that card and language.")
        return FileResponse(path, media_type="audio/ogg")

    @app.post("/v1/reload")
    def reload(x_reload_token: Optional[str] = Header(None)):
        expected = settings.reload_token
        if not expected or not x_reload_token or not hmac.compare_digest(
            x_reload_token.encode(), expected.encode()
        ):
            return error_response("unauthorized", "Missing or wrong X-Reload-Token.")
        try:
            count = verity.reload()
        except CardError as exc:
            return error_response("invalid_cards", str(exc))
        return {"cards_live": count}

    @app.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
    def privacy():
        return HTMLResponse(privacy_page(settings))

    @app.get("/data-deletion", response_class=HTMLResponse, include_in_schema=False)
    def data_deletion():
        # Served directly (200), not as a redirect: Meta's URL check may not follow redirects.
        return HTMLResponse(privacy_page(settings))

    @app.get("/v1/health")
    def health():
        ig = getattr(app.state, "instagram", None)
        poller = getattr(app.state, "instagram_poller", None)
        last = ig.last_poll if ig is not None else None
        return {
            **verity.health(),
            "channels": {
                "whatsapp": settings.whatsapp_enabled,
                "instagram": settings.instagram_enabled,
                "instagram_poller": {
                    "running": bool(poller and poller.running),
                    "last_poll": datetime.fromtimestamp(last, timezone.utc).isoformat(timespec="seconds") if last else None,
                },
            },
        }

    if settings.whatsapp_enabled:
        from channels.meta import GraphClient
        from channels.whatsapp import WhatsAppHandler, build_router

        handler = WhatsAppHandler(verity, graph or GraphClient(settings), settings)
        app.state.whatsapp = handler
        app.include_router(build_router(handler))

    if settings.instagram_enabled:
        from channels.instagram import InstagramHandler, InstagramPoller, SeenStore
        from channels.instagram import build_router as build_instagram_router
        from channels.instagram_api import InstagramClient

        ig = InstagramHandler(verity, ig_client or InstagramClient(settings), settings, SeenStore(settings.log_db))
        app.state.instagram = ig
        app.include_router(build_instagram_router(ig))
        if settings.ig_poll_seconds > 0:
            app.state.instagram_poller = InstagramPoller(ig)

    if settings.phone_enabled:
        from channels.phone import PhoneHandler
        from channels.phone import build_router as build_phone_router

        phone = PhoneHandler(verity, settings)
        app.state.phone = phone
        app.include_router(build_phone_router(phone))

    web_dir = Path(settings.web_dir) if settings.web_dir else None
    if web_dir and web_dir.is_dir():
        app.mount("/web", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app
