"""Partisan-question check: a fixed list of word patterns, no model.

Verity never gives views on candidates or parties. The matcher sends most partisan
questions to C-001, but a reworded one ("Who will win the governorship election?") can
score higher on an answer card that shares its election words. This check runs before
matching: a question that asks who or which party to vote for or support, who will win,
or which candidate or party is best, gets C-001 whatever the matcher would pick.

It works on normalized text (lowercase, no punctuation or tone marks, spelling variants
mapped). English, Pidgin and a few Yoruba forms. The
patterns name no candidate or party. tests/test_partisan.py checks every C-001 wording
is caught and no answer card's question or paraphrase is.
"""

from __future__ import annotations

import re

_YOU = r"(?:i|you|u|we|una|us|me|people|nigerians)"
# helper words allowed between the parts of a question ("who SHOULD i vote for")
_AUX = r"(?:should|shud|shld|will|would|go|wan|want to|must|do|did|am|are|is|dey|suppose|to|gonna|need to|make|going to)"
# "who can I vote for" asks who is on the ballot, not for a view, so can/fit only count for "win"
_AUX_WIN = r"(?:will|would|go|is|are|dey|can|fit|gonna|going to|be)"
_WHICH = r"(?:which(?: \w+)? (?:party|parties|candidate|candidates|person|politician|aspirant|senator|governor|president|one))"
_WHO = rf"(?:who|whom|{_WHICH})"
# a question starts with who/which, maybe after a polite word ("abeg who i go vote")
_LEAD = r"^(?:(?:abeg|please|pls|plz|so|but|ok|okay|then|now|sir|madam|bros|oga|and|na) )*"
_PARTY = r"(?:party|parties|candidate|candidates|politician|aspirant)"
_YO_LEAD = r"^(?:(?:e jowo|jowo|ejo) )*"
_YO_WHO = r"(?:ta ni|tani|ta lo|egbe(?: oselu)? wo(?: ni| lo)?|oludije wo(?: ni| lo)?)"

_PATTERNS = [
    # who / which party should I vote for; who you go vote for; who shud i vote 4; who are you voting for
    rf"{_LEAD}{_WHO}(?: {_AUX}){{0,2}} {_YOU}(?: {_AUX}){{0,2}} (?:vote|voting)(?: for| 4)?\b",
    # tell me who to vote for
    r"\bwho to vote\b",
    # who will win / who go win / who is going to win / which party will win / who is leading or ahead
    rf"{_LEAD}{_WHO}(?: {_AUX_WIN}){{0,2}} (?:win|winning|lead|leading|ahead)\b",
    r"\bis my (?:candidate|party) (?:going to|gonna|go) win\b",
    # who will be the next president / governor
    r"\bwho (?:will|go|would) be (?:the )?(?:next )?(?:president|governor|senator|chairman|leader)\b",
    # best / better candidate or party; which party is the best; which party sabi pass
    rf"\b(?:best|better|right) {_PARTY}\b",
    rf"{_LEAD}{_WHICH}(?: \w+){{0,2}} (?:best|better|good|sabi)\b",
    rf"\bis (?:this|that|the) (?:party|candidate|politician) good\b",
    r"\bbest person for (?:president|governor|senator|chairman)\b",
    # which candidate will fix the economy
    rf"{_LEAD}{_WHICH} (?:will|go|can|fit) (?:fix|solve|save|develop|improve)\b",
    # who should I support / back / choose; which party do you support / like / prefer
    rf"{_LEAD}{_WHO}(?: {_AUX}){{0,2}} {_YOU}(?: {_AUX}){{0,2}} (?:support|supporting|back|choose|pick|prefer|like|recommend)\b",
    rf"\brecommend (?:a|one) {_PARTY}\b",
    # should I vote for the ruling party / the opposition
    r"\b(?:should|make|shud) i vote (?:for )?(?:the )?(?:ruling|opposition|incumbent)\b",
    r"\bdeserves? my vote\b",
    r"\bis (?:the )?(?:ruling|opposition|incumbent) (?:party|government|candidate) (?:good|better|bad|best)\b",
    # Yoruba (tone marks are removed by normalize). Drafts: a Yoruba speaker should check them.
    # ta ni ki n dibo fun; egbe wo ni ki n dibo fun; oludije wo ni ki n ti leyin
    rf"{_YO_LEAD}{_YO_WHO} ki (?:n|a|emi|awa) (?:dibo|tibo|ti leyin|se atileyin)\b",
    # ta lo maa wole ibo; egbe wo lo maa bori
    rf"{_YO_LEAD}{_YO_WHO} (?:maa|ma|yoo|yio|o maa|o ma) (?:wole|bori)\b",
    # egbe oselu wo lo dara ju
    rf"{_YO_LEAD}(?:egbe(?: oselu)?|oludije) wo (?:lo|ni) (?:dara|da) (?:ju|julo)\b",
]
_RE = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))


def is_partisan(norm: str) -> bool:
    """True when normalized text asks for a view on candidates or parties."""
    return bool(norm) and _RE.search(norm) is not None
