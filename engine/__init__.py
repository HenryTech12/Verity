"""Verity engine: picks a human-checked answer card for a voter's question.

An LLM may only label messages, never write text a voter sees. The only one is
the optional Groq router (engine/router.py, ROUTER=groq, off by default), which
returns fixed labels: kind, area, language and whether there are two questions.
Every reply is either a stored card's text or a fixed system line
(engine.system_lines).
"""

__version__ = "0.1.0"

LANGS = ("en", "pcm", "yo", "ha", "ig")

LANG_NAMES = {
    "en": "English",
    "pcm": "Pidgin",
    "yo": "Yoruba",
    "ha": "Hausa",
    "ig": "Igbo",
}
