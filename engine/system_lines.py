"""Every user-facing line that is not a card.

The Pidgin (pcm) and Yoruba (yo) lines are DRAFTS written by the developers. A
Pidgin speaker and a Yoruba speaker must review them before any real use. A line
with no entry for a language falls back to English.
"""

from __future__ import annotations

from engine import LANG_NAMES

_IMAGE_FAILED = {
    "en": "Sorry, I couldn't read that picture. Please type what it says.",
    "pcm": "Sorry, I no fit read that picture. Abeg type wetin e talk.",
    "yo": "Ẹ má bínú, mi ò lè ka àwòrán yẹn. Ẹ jọ̀wọ́ kọ ohun tí ó wà níbẹ̀ sílẹ̀.",
}
_SPEECH_FAILED = {
    "en": "Sorry, I couldn't hear that. Please try again or type your question.",
    "pcm": "Sorry, I no hear am well. Abeg try again or type your question.",
    "yo": "Ẹ má bínú, mi ò gbọ́ ohun tí ẹ sọ dáadáa. Ẹ jọ̀wọ́ gbìyànjú lẹ́ẹ̀kan sí i, tàbí kí ẹ kọ ìbéèrè yín sílẹ̀.",
}

LINES: dict[str, dict[str, str]] = {
    "speech_failed": dict(_SPEECH_FAILED),
    # Images (screenshots, posters): nothing readable, an unsupported file, or the reader failed.
    "image_failed": dict(_IMAGE_FAILED),
    "unsupported_image": dict(_IMAGE_FAILED),
    "unsupported_audio": dict(_SPEECH_FAILED),
    "audio_too_long": {
        "en": "Please ask one short question, under a minute.",
        "pcm": "Abeg ask one short question, make e no pass one minute.",
        "yo": "Ẹ jọ̀wọ́ béèrè ìbéèrè kúkúrú kan, tí kò ju ìṣẹ́jú kan lọ.",
    },
    "invalid_input": {
        "en": "Please send a shorter question.",
        "pcm": "Abeg send shorter question.",
        "yo": "Ẹ jọ̀wọ́ fi ìbéèrè tí ó kúrú ránṣẹ́.",
    },
    "internal": {
        "en": "Sorry, something went wrong. Please try again later.",
        "pcm": "Sorry, something no work well. Abeg try again later.",
        "yo": "Ẹ má bínú, nǹkan kan kò ṣiṣẹ́ dáadáa. Ẹ jọ̀wọ́ gbìyànjú lẹ́yìn náà.",
    },
    # The language check ("English or Pidgin? ...") is built by language_question().
    "choice_expired": {
        "en": "Please send your question again.",
        "pcm": "Abeg send your question again.",
        "yo": "Ẹ jọ̀wọ́ fi ìbéèrè yín ránṣẹ́ lẹ́ẹ̀kan sí i.",
    },
    "intro": {
        # Meta's WhatsApp Business Messaging Policy: don't "misrepresent your affiliation with a
        # business or entity" (https://business.whatsapp.com/policy). Verity says it is not INEC.
        # The Yoruba sentence is a draft, like every Yoruba line: a Yoruba speaker must check it.
        "en": "Hi, I'm Verity, an independent voter-information service, not INEC. I answer from INEC's "
              "official documents. Ask me how voting works: registration, PVC, voting day.",
        "pcm": "How far, na Verity be this. I be independent voter-information service, I no be INEC. "
               "I dey answer from INEC official documents. Ask me how voting dey work: registration, PVC, "
               "election day.",
        "yo": "Ẹ n lẹ́, Verity ni orúkọ mi. Iṣẹ́ aládàáni fún àwọn olùdìbò ni mí, kì í ṣe INEC. Ẹ béèrè lọ́wọ́ mi nípa bí ìdìbò ṣe ń lọ: ìforúkọsílẹ̀, PVC, ọjọ́ ìdìbò.",
    },
    # SUPPORT_CONTACT set: the team and INEC. Unset: INEC only. INEC's contacts are as given in
    # the team's channels brief; check them against https://inecnigeria.org/contact before launch.
    "human_help": {
        "en": "To reach the Verity team: {contact}. For official election matters, contact INEC: "
              "0700-CALL-INEC or iccc@inec.gov.ng.",
        "pcm": "To reach Verity team: {contact}. For official election matter, contact INEC: "
               "0700-CALL-INEC or iccc@inec.gov.ng.",
        "yo": "Láti kàn sí ẹgbẹ́ Verity: {contact}. Fún ọ̀rọ̀ ìdìbò ti ìjọba, ẹ kàn sí INEC: "
              "0700-CALL-INEC tàbí iccc@inec.gov.ng.",
    },
    "human_help_inec": {
        "en": "For official election matters, contact INEC: 0700-CALL-INEC or iccc@inec.gov.ng.",
        "pcm": "For official election matter, contact INEC: 0700-CALL-INEC or iccc@inec.gov.ng.",
        "yo": "Fún ọ̀rọ̀ ìdìbò ti ìjọba, ẹ kàn sí INEC: 0700-CALL-INEC tàbí iccc@inec.gov.ng.",
    },
    # Replies to a message that is only thanks, or only "ok" (small_talk()).
    "thanks": {
        "en": "You're welcome. Ask me anything else about how voting works.",
        "pcm": "No wahala. Ask me anything else about how voting dey work.",
        "yo": "Kò tópẹ́. Ẹ lè béèrè ohunkóhun míì nípa bí ìdìbò ṣe ń lọ.",
    },
    "ok": {
        "en": "Alright. Ask me anything else about how voting works.",
        "pcm": "Okay. Ask me anything else about how voting dey work.",
        "yo": "Ó dáa. Ẹ lè béèrè ohunkóhun míì nípa bí ìdìbò ṣe ń lọ.",
    },
    "one_question": {
        "en": "Ask one question at a time for the best answer.",
        "pcm": "Ask one question at a time make I fit answer you well.",
        "yo": "Ẹ béèrè ìbéèrè kan ṣoṣo ní ẹ̀ẹ̀kan, kí n lè dá yín lóhùn dáadáa.",
    },
    # {options} is the live languages, e.g. "English or Pidgin" (language_options()).
    "language_not_live": {
        "en": "Verity is still learning {language}. For now, please ask in {options}.",
        "pcm": "Verity still dey learn {language}. For now, abeg ask for {options}.",
        "yo": "Verity ṣì ń kọ́ {language}. Fún báyìí, ẹ jọ̀wọ́ béèrè ní {options}.",
    },
    "media_unsupported": {
        "en": "I can read text and listen to voice notes. Please type or record your question.",
        "pcm": "I fit read text and hear voice note. Abeg type or record your question.",
        "yo": "Mo lè ka ọ̀rọ̀, mo sì lè gbọ́ ohùn tí ẹ gbà sílẹ̀. Ẹ jọ̀wọ́ kọ ìbéèrè yín, tàbí kí ẹ gbà á sílẹ̀ ní ohùn.",
    },
    "rumour_prefix": {
        "en": "Here is what INEC's official guidance says:",
        "pcm": "See wetin INEC official guide talk:",
        "yo": "Ohun tí ìtọ́sọ́nà INEC fúnra rẹ̀ sọ nìyí:",
    },
    "source_label": {"en": "Source:", "pcm": "Source:", "yo": "Orísun:"},
    # Ends every answer card's recorded clip (Technical spec, "Card audio").
    # {document} is the card's source title. The Pidgin line is a draft.
    "clip_source": {
        "en": "This is from {document}.",
        "pcm": "Dis one na from {document}.",
        "yo": "Èyí wá láti inú {document}.",
    },
    # Phone prompts (Technical spec, "Phone line in detail"). Pre-recorded clips in
    # audio/prompts/<key>.<lang>.ogg are played instead when they exist.
    "phone_greeting": {
        "en": "Welcome to Verity. For English, press 1. For Pidgin, press 2.",
    },
    # The greeting when the phone line also offers Yoruba (each option in its own language).
    "phone_greeting_yo": {
        "en": "Welcome to Verity. For English, press 1. For Pidgin, press 2. Fún Yorùbá, ẹ tẹ 3.",
    },
    "phone_ask": {
        "en": "Please ask your question now.",
        "pcm": "Abeg ask your question now.",
        "yo": "Ẹ jọ̀wọ́ béèrè ìbéèrè yín nísinsìnyí.",
    },
    "phone_not_heard": {
        "en": "Sorry, I didn't hear a question.",
        "pcm": "Sorry, I no hear any question.",
        "yo": "Ẹ má bínú, mi ò gbọ́ ìbéèrè kankan.",
    },
    "phone_menu": {
        "en": "Press 1 to hear it again, 2 to ask another question, or hang up.",
        "pcm": "Press 1 make you hear am again, press 2 to ask another question, or drop the call.",
        "yo": "Ẹ tẹ 1 láti tún un gbọ́, ẹ tẹ 2 láti béèrè ìbéèrè míì, tàbí kí ẹ pa ìpè náà.",
    },
    "phone_menu_last": {
        "en": "Press 1 to hear it again, or hang up.",
        "pcm": "Press 1 make you hear am again, or drop the call.",
        "yo": "Ẹ tẹ 1 láti tún un gbọ́, tàbí kí ẹ pa ìpè náà.",
    },
    "phone_goodbye": {
        "en": "Thank you for calling Verity.",
        "pcm": "Thank you say you call Verity.",
        "yo": "A dúpẹ́ pé ẹ pe Verity.",
    },
    # Rumours (Part E). Verity reports INEC's statement or a fact-checker's own verdict, with its
    # date and link; it never gives a verdict of its own. {rating} is the publisher's rating word,
    # exactly as published, and always in quotes in text. {date} is written out ("12 December
    # 2026"). The Pidgin and Yoruba lines are drafts for the Pidgin and Yoruba reviewers.
    "factcheck_reply": {
        "en": '{publisher} checked this claim on {date} and rated it "{rating}". Read their check: {url}',
        "pcm": '{publisher} don check this claim for {date}, dem rate am "{rating}". Read wetin dem write: {url}',
        "yo": '{publisher} ṣàyẹ̀wò ọ̀rọ̀ yìí ní {date}, wọ́n sì pè é ní "{rating}". Ẹ ka àyẹ̀wò wọn: {url}',
    },
    # The phone (and the clip): no URL.
    "factcheck_reply_phone": {
        "en": "{publisher} checked this claim on {date} and rated it {rating}. You can read it on {site}.",
        "pcm": "{publisher} don check this claim for {date}, dem rate am {rating}. You fit read am for {site}.",
        "yo": "{publisher} ṣàyẹ̀wò ọ̀rọ̀ yìí ní {date}, wọ́n sì pè é ní {rating}. Ẹ lè kà á lórí {site}.",
    },
    "factcheck_share_note": {
        "en": "Before you share any election news, check INEC's official channels.",
        "pcm": "Before you share any election news, check INEC official channels.",
        "yo": "Kí ẹ tó pín ìròyìn ìdìbò kankan, ẹ yẹ àwọn ìkànnì INEC fúnra rẹ̀ wò.",
    },
    # At most one extra line, after an INEC statement or an answer card.
    "factcheck_also": {
        "en": "{publisher} has also checked this claim: {url}",
        "pcm": "{publisher} don also check this claim: {url}",
        "yo": "{publisher} náà ti ṣàyẹ̀wò ọ̀rọ̀ yìí: {url}",
    },
    # Instagram replies carry no link (links in comments aren't clickable).
    "factcheck_search": {
        "en": "Search {publisher} for '{summary}'.",
        "pcm": "Search {publisher} for '{summary}'.",
        "yo": "Ẹ wá '{summary}' lórí {publisher}.",
    },
    # {summary} is our own summary of what INEC said (statement_cards.csv).
    "inec_statement_reply": {
        "en": "INEC said on {date}: {summary}. Read the statement: {url}",
        "pcm": "INEC talk for {date}: {summary}. Read the statement: {url}",
        "yo": "INEC sọ ní {date}: {summary}. Ẹ ka ìkéde náà: {url}",
    },
    "inec_statement_reply_phone": {
        "en": "INEC said on {date}: {summary}. You can read it on inecnigeria.org.",
        "pcm": "INEC talk for {date}: {summary}. You fit read am for inecnigeria.org.",
        "yo": "INEC sọ ní {date}: {summary}. Ẹ lè kà á lórí inecnigeria.org.",
    },
    "rate_limited": {
        "en": "Too many messages. Please wait a minute and try again.",
        "pcm": "Too many messages. Abeg wait small and try again.",
        "yo": "Ẹ ti fi ọ̀rọ̀ púpọ̀ jù ránṣẹ́. Ẹ jọ̀wọ́ dúró fún ìṣẹ́jú kan kí ẹ tó tún gbìyànjú.",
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

# Yoruba greetings, normalised (tone marks and dots below removed).
YORUBA_GREETINGS = frozenset(
    {
        "bawo", "bawo ni", "e kaaro", "ekaaro", "e kaasan", "ekaasan", "e kaale", "ekaale",
        "e ku aaro", "e ku osan", "e ku irole", "e ku ale", "e n le", "e nle", "enle",
    }
)
GREETINGS = GREETINGS | YORUBA_GREETINGS

# Small talk: a message made only of these words gets a fixed line, not a card, so
# "hello hi", "hi Verity, how are you?" and "ok thanks" are understood. A message
# needs at least one "core" word; the others may only appear around it, so a real
# question ("how do I vote?") never counts. Words are normalised (no tone marks).
_PIDGIN_WORDS = {"far", "howfar", "wetin", "dey", "tanks", "tank", "wahala"}
_YORUBA_WORDS = {"bawo", "kaaro", "ekaaro", "kaasan", "ekaasan", "kaale", "ekaale", "aaro", "osan",
                 "irole", "ale", "nle", "enle", "ese", "se"}
_GREET_CORE = {"how", "hi", "hello", "hey", "hy", "helo", "hiya", "howdy", "morning", "afternoon", "evening",
               "howfar", "far", "sannu", "ndewo", "kedu", "bawo", "kaaro", "ekaaro", "kaasan", "ekaasan",
               "kaale", "ekaale", "aaro", "osan", "irole", "ale", "nle", "enle"}
_GREET_OTHER = {"good", "are", "you", "u", "ya", "doing", "is", "it", "going", "there", "verity",
                "dey", "wetin", "now", "na", "ni", "e", "ku", "n", "o", "oh", "sir", "ma", "dear", "bot",
                "everyone", "all", "today", "body"}
_THANKS_CORE = {"thanks", "thank", "thx", "tnx", "tanks", "tank", "ese", "se"}
_OK_CORE = {"ok", "okay", "alright", "noted", "cool", "k", "kk"}
_THANKS_OTHER = {"you", "u", "so", "much", "very", "a", "lot", "verity", "o", "oh", "sir", "ma", "e",
                 "dear", "bro", "no", "wahala", "for", "the", "info", "information", "help"}
SMALL_TALK_MAX_WORDS = 8

# Asking for a person ("help", "human", "abeg I wan talk to person"): Meta's policy wants a
# "prompt, clear, and direct escalation path" with automated replies. A message made only of
# these words, with at least one core word, gets human_help; anything else ("help me register")
# is a real question.
_HUMAN_CORE = {"help", "human", "agent", "person", "complain", "complaint", "support", "someone",
               "somebody", "representative", "staff", "team", "care"}
_HUMAN_OTHER = {"i", "want", "wan", "need", "to", "talk", "speak", "chat", "with", "a", "an", "the",
                "real", "please", "pls", "plz", "abeg", "can", "me", "my", "make", "dey", "customer",
                "service", "live", "contact", "verity", "you", "e", "get", "any", "o",
                "oh", "sir", "ma", "do", "have", "i'd", "id", "like", "for", "some"}


def small_talk(norm: str) -> tuple[str, str | None] | None:
    """("intro" | "thanks" | "ok", language or None) for a greeting, thanks or "ok"
    made only of small-talk words; None for anything else (a real question)."""
    words = norm.split()
    if not words or len(words) > SMALL_TALK_MAX_WORDS:
        return None
    lang = "pcm" if _PIDGIN_WORDS & set(words) else ("yo" if _YORUBA_WORDS & set(words) else None)
    if norm in GREETINGS:
        return "intro", ("pcm" if norm in PIDGIN_GREETINGS else ("yo" if norm in YORUBA_GREETINGS else lang))
    vocab = _GREET_CORE | _GREET_OTHER | _THANKS_CORE | _OK_CORE | _THANKS_OTHER
    if not all(w in vocab for w in words):
        return None
    if any(w in _THANKS_CORE for w in words):
        return "thanks", lang
    if any(w in _GREET_CORE for w in words):
        return "intro", lang
    if any(w in _OK_CORE for w in words) and all(w in _OK_CORE | _THANKS_OTHER for w in words):
        return "ok", lang
    return None


def wants_human(norm: str) -> bool:
    """True for a message made only of words asking for a person ("help", "I want to talk to
    someone", "abeg I wan talk to person")."""
    words = norm.split()
    return (0 < len(words) <= SMALL_TALK_MAX_WORDS and any(w in _HUMAN_CORE for w in words)
            and all(w in _HUMAN_CORE | _HUMAN_OTHER for w in words))

# The languages a voter can pick (WhatsApp buttons, "reply 1, 2 or 3", the phone keypad).
# A language's number is its place here and never changes, so "3" always means Yoruba;
# each channel only offers the ones with live cards (offered()).
CHOICE_ORDER = ("en", "pcm", "yo")
CHOICE_NUMBERS = {str(i + 1): code for i, code in enumerate(CHOICE_ORDER)}
# Language names as voters see them in a choice, each in its own language.
CHOICE_NAMES = {"en": "English", "pcm": "Pidgin", "yo": "Yorùbá"}
_OR = {"en": "or", "pcm": "or", "yo": "tàbí"}


def offered(live) -> list[str]:
    """The pickable languages that have live cards, in CHOICE_ORDER."""
    return [code for code in CHOICE_ORDER if code in live]


def name_list(codes, lang: str = "en") -> str:
    """"English", "English or Pidgin", "English, Pidgin or Yorùbá"."""
    names = [CHOICE_NAMES.get(c) or LANG_NAMES.get(c, c) for c in codes]
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} {_OR.get(lang, 'or')} {names[-1]}"


def language_options(live, lang: str = "en") -> str:
    """The live languages for language_not_live, e.g. "English or Pidgin"."""
    from engine import LANGS

    return name_list([c for c in LANGS if c in live], lang) or "English"


def language_question(live, buttons: bool = False) -> str:
    """The language check: "English or Pidgin? Reply 1 for English, 2 for Pidgin."
    With Yoruba live: "English, Pidgin or Yorùbá? Reply 1 for English, 2 for Pidgin, 3 for Yorùbá."
    Shown in this mixed form whatever the voter wrote, because Verity can't tell yet."""
    codes = offered(live) or ["en"]
    question = f"{name_list(codes)}?"
    if buttons:
        return f"{question} Tap one."
    numbers = {code: n for n, code in CHOICE_NUMBERS.items()}
    return f"{question} Reply " + ", ".join(f"{numbers[c]} for {CHOICE_NAMES[c]}" for c in codes) + "."


def line(key: str, lang: str = "en", **fmt) -> str:
    """The line for `key` in `lang`, falling back to English. `language=` codes become names."""
    options = LINES[key]
    text = options.get(lang) or options["en"]
    if "language" in fmt:
        fmt["language"] = LANG_NAMES.get(fmt["language"], fmt["language"])
    if "{options}" in text and "options" not in fmt:
        fmt["options"] = name_list(("en", "pcm"), lang)
    return text.format(**fmt) if fmt else text
