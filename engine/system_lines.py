"""Every user-facing line that is not a card.

The Pidgin (pcm) lines are DRAFTS written by the developers. A Pidgin speaker
must review them before any real use.
"""

from __future__ import annotations

from engine import LANG_NAMES

_SPEECH_FAILED = {
    "en": "Sorry, I couldn't hear that. Please try again or type your question.",
    "pcm": "Sorry, I no hear am well. Abeg try again or type your question.",
}
_LANGUAGE_CHECK = "English or Pidgin? Reply 1 for English, 2 for Pidgin."

LINES: dict[str, dict[str, str]] = {
    "speech_failed": dict(_SPEECH_FAILED),
    "unsupported_audio": dict(_SPEECH_FAILED),
    "audio_too_long": {
        "en": "Please ask one short question, under a minute.",
        "pcm": "Abeg ask one short question, make e no pass one minute.",
    },
    "invalid_input": {
        "en": "Please send a shorter question.",
        "pcm": "Abeg send shorter question.",
    },
    "internal": {
        "en": "Sorry, something went wrong. Please try again later.",
        "pcm": "Sorry, something no work well. Abeg try again later.",
    },
    "language_check": {"en": _LANGUAGE_CHECK, "pcm": _LANGUAGE_CHECK},
    # Body of the English/Pidgin reply-button message (WhatsApp).
    "language_check_buttons": {
        "en": "English or Pidgin? Tap one.",
        "pcm": "English or Pidgin? Tap one.",
    },
    "choice_expired": {
        "en": "Please send your question again.",
        "pcm": "Abeg send your question again.",
    },
    "intro": {
        "en": "Hi, I'm Verity. Ask me how voting works: registration, PVC, voting day.",
        "pcm": "How far, na Verity be this. Ask me how voting dey work: registration, PVC, election day.",
    },
    "one_question": {
        "en": "Ask one question at a time for the best answer.",
        "pcm": "Ask one question at a time make I fit answer you well.",
    },
    "language_not_live": {
        "en": "Verity is still learning {language}. For now, please ask in English or Pidgin.",
        "pcm": "Verity still dey learn {language}. For now, abeg ask for English or Pidgin.",
    },
    "media_unsupported": {
        "en": "I can read text and listen to voice notes. Please type or record your question.",
        "pcm": "I fit read text and hear voice note. Abeg type or record your question.",
    },
    "rumour_prefix": {
        "en": "Here is what INEC's official guidance says:",
        "pcm": "See wetin INEC official guide talk:",
    },
    "source_label": {"en": "Source:", "pcm": "Source:"},
    # Ends every answer card's recorded clip (Technical spec, "Card audio").
    # {document} is the card's source title. The Pidgin line is a draft.
    "clip_source": {"en": "This is from {document}.", "pcm": "Dis one na from {document}."},
    # Phone prompts (Technical spec, "Phone line in detail"). Pre-recorded clips in
    # audio/prompts/<key>.<lang>.ogg are played instead when they exist.
    "phone_greeting": {
        "en": "Welcome to Verity. For English, press 1. For Pidgin, press 2.",
    },
    "phone_ask": {
        "en": "Please ask your question now.",
        "pcm": "Abeg ask your question now.",
    },
    "phone_not_heard": {
        "en": "Sorry, I didn't hear a question.",
        "pcm": "Sorry, I no hear any question.",
    },
    "phone_menu": {
        "en": "Press 1 to hear it again, 2 to ask another question, or hang up.",
        "pcm": "Press 1 make you hear am again, press 2 to ask another question, or drop the call.",
    },
    "phone_menu_last": {
        "en": "Press 1 to hear it again, or hang up.",
        "pcm": "Press 1 make you hear am again, or drop the call.",
    },
    "phone_goodbye": {
        "en": "Thank you for calling Verity.",
        "pcm": "Thank you say you call Verity.",
    },
    "rate_limited": {
        "en": "Too many messages. Please wait a minute and try again.",
        "pcm": "Too many messages. Abeg wait small and try again.",
    },
}

# Greetings, in normalised form (engine.normalize.normalize).
GREETINGS = frozenset(
    {
        "hi", "hello", "hey", "hy", "helo", "good morning", "good afternoon", "good evening", "morning",
        "how far", "howfar", "how far now", "wetin dey", "how you dey", "bawo", "bawo ni", "sannu",
        "ndewo", "kedu", "hi verity", "hello verity",
    }
)

PIDGIN_GREETINGS = frozenset({"how far", "howfar", "how far now", "wetin dey", "how you dey"})


def line(key: str, lang: str = "en", **fmt) -> str:
    """The line for `key` in `lang`, falling back to English. `language=` codes become names."""
    options = LINES[key]
    text = options.get(lang) or options["en"]
    if "language" in fmt:
        fmt["language"] = LANG_NAMES.get(fmt["language"], fmt["language"])
    return text.format(**fmt) if fmt else text
