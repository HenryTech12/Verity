"""Settings read from .env and the environment (no pydantic-settings)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, fields, replace
from pathlib import Path

from dotenv import dotenv_values


class ConfigError(Exception):
    """The configuration is missing something the engine needs."""


MATCHERS = ("tfidf", "embed")
ROUTERS = ("off", "groq")


@dataclass(frozen=True)
class Settings:
    meta_app_secret: str = ""
    graph_api_version: str = "v23.0"
    webhook_verify_token: str = ""
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    ig_user_id: str = ""
    ig_token: str = ""
    ig_api_host: str = "graph.facebook.com"
    ig_app_secret: str = ""
    ig_handle: str = ""
    ig_poll_seconds: int = 60
    ig_max_posts: int = 10
    stt_provider: str = ""
    stt_api_key: str = ""
    stt_model: str = ""
    stt_timeout: float = 20.0
    # Image reading (screenshots, posters): "rapidocr" runs on this server; empty turns it off.
    ocr_provider: str = ""
    ocr_timeout: float = 20.0
    whatsapp_max_age_seconds: int = 600
    twilio_auth_token: str = ""
    twilio_speech_language: str = "en-NG"
    # Twilio speech-recognition language for Yoruba callers. Empty: the phone line
    # doesn't offer Yoruba (check Twilio's supported languages before setting it).
    twilio_speech_language_yo: str = ""
    twilio_say_language: str = "en-GB"
    voice_provider: str = ""
    voice_api_key: str = ""
    voice_names: str = ""
    yarngpt_api_key: str = ""
    yarngpt_base_url: str = "https://api.yarngpt.ai"
    yarngpt_voice_en: str = ""
    yarngpt_voice_pcm: str = ""
    yarngpt_voice_yo: str = ""
    cards_path: str = "data/cards/cards.json"
    audio_dir: str = "audio"
    spelling_variants_path: str = "data/spelling_variants.csv"
    matcher: str = "tfidf"
    langid_model: str = "models/langid.joblib"
    triage_model: str = "models/rumour_sorter.joblib"
    threshold: float | None = None
    lang_min: float | None = None
    include_drafts: bool = False
    log_db: str = "verity_log.sqlite"
    public_base_url: str = ""
    reload_token: str = ""
    privacy_contact: str = ""
    # How to reach the team (an email address), sent when someone asks for a person (human_help).
    support_contact: str = ""
    # The Groq router (engine/router.py): labels only, never text a voter sees. Off by default.
    router: str = "off"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = ""
    # Sent as `reasoning_effort` to reasoning models (gpt-oss); "none" sends nothing.
    groq_reasoning_effort: str = "low"
    # Sent as max_completion_tokens. Groq counts the prompt plus this cap against the
    # tokens-per-minute limit, so without it every request can exceed a small limit
    # (6,000 a minute on the free plan) and get 429. Reasoning tokens count too.
    groq_max_tokens: int = 512
    router_timeout: float = 2.0
    # The match threshold for the router's clean English version (pass 2). Empty: THRESHOLD.
    router_clean_threshold: float | None = None
    # true only once Zero Data Retention is switched on in Groq's Data Controls settings.
    groq_zdr: bool = False
    web_dir: str = "channels/web"
    # Rumours (Part E): INEC statement cards and published fact-check cards, built by
    # scripts/export_statements.py and scripts/export_factchecks.py. Optional: missing files mean
    # none. FACTCHECK_THRESHOLD is their own, strict match threshold
    # (scripts/choose_factcheck_threshold.py); while it is unset, no claim card is used.
    factcheck_cards_path: str = "data/factchecks/factcheck_cards.json"
    statement_cards_path: str = "data/inec_statements/statement_cards.json"
    factcheck_threshold: float | None = None

    # Browser origins allowed to call the API (CORS), e.g. Wahab's React demo.
    # Comma-separated in CORS_ORIGINS; empty means no CORS headers at all.
    cors_origins: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.cors_origins, tuple):
            object.__setattr__(self, "cors_origins", parse_cors_origins(self.cors_origins))

    @classmethod
    def from_env(cls, env_file: str | os.PathLike | None = ".env", **overrides) -> "Settings":
        """Defaults, then .env, then real environment variables, then overrides."""
        names = {f.name for f in fields(cls)}
        raw: dict[str, str] = {}
        if env_file and Path(env_file).is_file():
            for key, value in dotenv_values(env_file).items():
                if key.lower() in names and value is not None:
                    raw[key.lower()] = value
        for f in fields(cls):
            value = os.environ.get(f.name.upper())
            if value is not None:
                raw[f.name] = value
        values = {}
        for name, value in raw.items():
            value = _strip_comment(value)
            if value == "":
                continue  # an empty value keeps the default
            values[name] = _coerce(name, value)
        for name, value in overrides.items():
            if name not in names:
                raise TypeError(f"Unknown setting: {name}")
            values[name] = _coerce(name, value) if isinstance(value, str) else value
        return cls(**values)

    def with_overrides(self, **overrides) -> "Settings":
        return replace(self, **overrides)

    def require_engine(self) -> None:
        """Raise ConfigError unless the matcher can run."""
        problems = []
        if self.matcher not in MATCHERS:
            problems.append(f"MATCHER must be one of {', '.join(MATCHERS)} (got {self.matcher!r}).")
        if self.threshold is None or not 0 <= self.threshold <= 1:
            problems.append(
                "THRESHOLD must be set to a number between 0 and 1. "
                "Run `make threshold` and copy the suggested value into .env."
            )
        if self.lang_min is not None and not 0 <= self.lang_min <= 1:
            problems.append("LANG_MIN must be a number between 0 and 1.")
        elif self.lang_min is None and self.needs_lang_min:
            problems.append(
                "LANG_MIN must be set (it is optional with YarnGPT): the language detector or the speech provider reports a "
                f"language confidence (LANGID_MODEL={self.langid_model}, STT_PROVIDER={self.stt_provider or 'unset'}). "
                "training/train_langid.py and Muiz's speech-to-text bake-off suggest a value."
            )
        if not self.stt_timeout > 0:
            problems.append("STT_TIMEOUT must be a number of seconds above 0.")
        if not self.ocr_timeout > 0:
            problems.append("OCR_TIMEOUT must be a number of seconds above 0.")
        if self.ocr_provider:
            from engine import ocr  # imported here: ocr imports nothing from config

            if self.ocr_provider not in ocr.providers():
                problems.append(f"OCR_PROVIDER must be empty or one of {', '.join(ocr.providers())} "
                                f"(got {self.ocr_provider!r}).")
        if self.router not in ROUTERS:
            problems.append(f"ROUTER must be one of {', '.join(ROUTERS)} (got {self.router!r}).")
        elif self.router == "groq":
            if not self.groq_api_key:
                problems.append("ROUTER=groq needs GROQ_API_KEY in .env.")
            if not self.groq_model:
                problems.append("ROUTER=groq needs GROQ_MODEL (see .env.example for the chosen model).")
            if not self.groq_max_tokens > 0:
                problems.append("GROQ_MAX_TOKENS must be a whole number above 0.")
            if not self.router_timeout > 0:
                problems.append("ROUTER_TIMEOUT must be a number of seconds above 0.")
        if self.factcheck_threshold is not None and not 0 <= self.factcheck_threshold <= 1:
            problems.append("FACTCHECK_THRESHOLD must be a number between 0 and 1.")
        if self.router_clean_threshold is not None and not 0 <= self.router_clean_threshold <= 1:
            problems.append("ROUTER_CLEAN_THRESHOLD must be a number between 0 and 1.")
        if problems:
            raise ConfigError(" ".join(problems))

    @property
    def langid_path(self) -> str | None:
        """The language detector's model file, or None when LANGID_MODEL=off."""
        value = self.langid_model.strip()
        return None if value.lower() in ("", "off", "none") else value

    @property
    def triage_path(self) -> str | None:
        """The rumour sorter's model file, or None when TRIAGE_MODEL=off."""
        value = self.triage_model.strip()
        return None if value.lower() in ("", "off", "none") else value

    @property
    def needs_lang_min(self) -> bool:
        """LANG_MIN only matters when something reports a language confidence:
        the trained language detector (when its model file exists), or a speech
        provider that reports one (Deepgram does; YarnGPT doesn't)."""
        if self.langid_path and Path(self.langid_path).is_file():
            return True
        if not self.stt_provider:
            return False
        from engine import speech  # imported here: speech imports nothing from config

        return self.stt_provider in speech.providers() and speech.detects_language(self.stt_provider)

    def voice_for(self, lang: str) -> str | None:
        """The YarnGPT voice for a language: VOICE_NAMES (a comma list like
        `en=umar,pcm=idera`) first, then YARNGPT_VOICE_EN / _PCM / _YO.
        None means the provider's default."""
        for item in self.voice_names.split(","):
            key, _, value = item.partition("=")
            if key.strip() == lang and value.strip():
                return value.strip()
        return {"en": self.yarngpt_voice_en, "pcm": self.yarngpt_voice_pcm, "yo": self.yarngpt_voice_yo}.get(lang) or None

    @property
    def router_on(self) -> bool:
        return self.router == "groq"

    @property
    def clean_threshold(self) -> float | None:
        """The threshold for pass 2 (the router's clean English version)."""
        return self.threshold if self.router_clean_threshold is None else self.router_clean_threshold

    @property
    def stt_key(self) -> str:
        """STT_API_KEY, or YARNGPT_API_KEY when the provider is yarngpt."""
        return self.stt_api_key or (self.yarngpt_api_key if self.stt_provider == "yarngpt" else "")

    @property
    def voice_key(self) -> str:
        """VOICE_API_KEY, or YARNGPT_API_KEY when the phone voice is yarngpt."""
        return self.voice_api_key or (self.yarngpt_api_key if self.voice_provider == "yarngpt" else "")

    @property
    def instagram_enabled(self) -> bool:
        return bool(self.ig_user_id and self.ig_token)

    @property
    def ig_webhook_secret(self) -> str:
        """The secret Instagram webhooks are signed with: the Meta app secret (Unified
        Login), else IG_APP_SECRET (an older Instagram Login app)."""
        return self.meta_app_secret or self.ig_app_secret

    @property
    def ig_webhook_secrets(self) -> list[str]:
        """Every secret an Instagram webhook signature may use: META_APP_SECRET, and
        IG_APP_SECRET for an older Instagram Login app."""
        return [s for s in dict.fromkeys((self.meta_app_secret, self.ig_app_secret)) if s]

    @property
    def phone_enabled(self) -> bool:
        return bool(self.twilio_auth_token)

    @property
    def whatsapp_enabled(self) -> bool:
        return all(
            (
                self.meta_app_secret,
                self.webhook_verify_token,
                self.whatsapp_token,
                self.whatsapp_phone_number_id,
            )
        )


def _strip_comment(value: str) -> str:
    value = value.strip()
    if value[:1] in ("'", '"'):
        return value  # python-dotenv already handled quoted values
    idx = value.find(" #")
    if idx != -1:
        value = value[:idx]
    return value.strip()


def parse_cors_origins(value) -> tuple[str, ...]:
    """CORS_ORIGINS -> a tuple of origins. Raises ConfigError on "*" or anything
    that isn't an http(s) origin (scheme://host[:port], no path)."""
    items = value.split(",") if isinstance(value, str) else list(value)
    origins = []
    for item in items:
        # Browsers send origins in lower case, and CORSMiddleware compares exactly.
        origin = str(item).strip().rstrip("/").lower()
        if not origin:
            continue
        if "*" in origin:
            raise ConfigError("CORS_ORIGINS must list exact origins; \"*\" is not allowed.")
        if not _ORIGIN.fullmatch(origin):
            raise ConfigError(
                f"CORS_ORIGINS entries must look like https://host or http://host:port (no path), got {origin!r}."
            )
        if origin not in origins:
            origins.append(origin)
    return tuple(origins)


_ORIGIN = re.compile(r"https?://(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*|\[[0-9A-Fa-f:.]+\])(?::[0-9]{1,5})?")


INT_SETTINGS = ("whatsapp_max_age_seconds", "ig_poll_seconds", "ig_max_posts", "groq_max_tokens")


def _coerce(name: str, value: str):
    if name in ("threshold", "lang_min", "stt_timeout", "ocr_timeout", "router_timeout", "router_clean_threshold",
                "factcheck_threshold"):
        try:
            return float(value)
        except ValueError as exc:
            raise ConfigError(f"{name.upper()} must be a number, got {value!r}") from exc
    if name in INT_SETTINGS:
        try:
            return int(value)
        except ValueError as exc:
            raise ConfigError(f"{name.upper()} must be a whole number, got {value!r}") from exc
    if name in ("router", "groq_reasoning_effort"):
        return value.strip().lower()
    if name == "cors_origins":
        return parse_cors_origins(value)
    if name in ("include_drafts", "groq_zdr"):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return value
