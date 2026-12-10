"""The router: an LLM (Groq) reads a message and returns fixed labels. Off by default.

An LLM may only label messages. It never writes text a voter sees: Verity uses
the labels to pick a human-checked card, C-000 or C-001. The `clean` field is a
plain English version of the question used only as a search query; it is never
shown, stored or logged.

route() never raises. Anything other than labels that pass every check below,
within ROUTER_TIMEOUT, gives None, and Verity takes today's path exactly.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from engine.config import Settings
from engine.groq_client import GroqError
from engine.redact import redact

log = logging.getLogger(__name__)

PROMPT_VERSION = "router_v2"
PROMPT_PATH = Path(__file__).with_name("prompts") / f"{PROMPT_VERSION}.txt"

KINDS = ("question", "partisan", "event_claim", "small_talk", "off_topic")
# The card topics in scripts/export_cards.py, without "system".
AREAS = ("registration", "pvc", "voting_day", "accessibility", "results", "security", "misinformation", "observers", "elections")
LANGS = ("en", "pcm", "yo", "ha", "ig")
FIELDS = ("kind", "area", "lang", "two_questions", "clean")
MAX_CLEAN = 200

# Groq's strict mode guarantees these types and enums. Lengths and the number of
# `clean` items are checked in labels_from() rather than in the schema: the docs
# don't list which length keywords strict mode accepts.
SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "area": {"type": "string", "enum": list(AREAS)},
        "lang": {"type": "string", "enum": list(LANGS)},
        "two_questions": {"type": "boolean"},
        "clean": {"type": "array", "items": {"type": "string"}},
    },
    "required": list(FIELDS),
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Labels:
    kind: str
    area: str
    lang: str
    two_questions: bool
    clean: tuple[str, ...]  # 1 or 2 clean English versions, used ONLY as search queries


def prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def messages_for(text: str) -> list[dict]:
    """The fixed prompt, then the voter's text as JSON data in its own message, with personal
    details (emails, phone numbers, long numbers, ID-like codes) replaced first (engine/redact.py)."""
    return [
        {"role": "system", "content": prompt()},
        {"role": "user", "content": json.dumps({"message": redact(text)}, ensure_ascii=False)},
    ]


def labels_from(data) -> Labels | None:
    """Labels if `data` passes every check, else None."""
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        return None
    kind, area, lang, two, clean = (data[f] for f in FIELDS)
    if kind not in KINDS or area not in AREAS or lang not in LANGS:
        return None
    if type(two) is not bool or not isinstance(clean, list):
        return None
    if len(clean) != (2 if two else 1):
        return None
    items = []
    for item in clean:
        if not isinstance(item, str) or "\n" in item or "\r" in item:
            return None
        item = item.strip()
        if not item or len(item) > MAX_CLEAN:
            return None
        items.append(item)
    return Labels(kind=kind, area=area, lang=lang, two_questions=two, clean=tuple(items))


def route_status(text: str, client, settings: Settings) -> tuple[Labels | None, str | None]:
    """(labels, None), or (None, a short error code). Never raises."""
    try:
        deadline = client.clock() + settings.router_timeout
        data = client.chat_json(messages_for(text), SCHEMA, deadline)
        if client.clock() > deadline:
            return None, "timeout"
    except GroqError as exc:
        # The text holds Groq's status, error type and code only, never its message or the
        # voter's text (engine/groq_client.py), so it is safe to log.
        log.warning("groq router failed: %s", exc)
        return None, exc.code
    except Exception:  # noqa: BLE001 - the router must never break a reply
        return None, "error"
    labels = labels_from(data)
    return (labels, None) if labels is not None else (None, "invalid_labels")


def route(text: str, client, settings: Settings) -> Labels | None:
    return route_status(text, client, settings)[0]
