"""What your words show of a wish to be told of something that is yet to come. Pure.

A model often answers such a wish with one look at how things stand now, or sets up a
check of a whole account and guesses what of it is worth telling. Words can't show
everything, so each of these only makes a model look at its work once more.
"""

import re
from collections.abc import Sequence

from lamplighter.core.asking import ASKED
from lamplighter.core.event_types import REPLY_READY
from lamplighter.ports import USER_MESSAGE, Event

_POLITE = r"(?:^|[.!?\n])\W*(?:(?:please|can you|could you|hey|hi)[\s,]+)*"
_WATCH = r"(?:watch(?: out for)?|look out for|keep an eye (?:on|out for)|monitor)\b"
_TELL = r"(?:tell me|let me know)\b"
_LATER = (
    r"\b(?:when(?:ever)?|if|once|as soon as|while i(?:['’]m| am)|from now on"
    r"|every (?:day|morning|noon|evening|night|week|month|hour))\b"
)
_TO_BE_TOLD = re.compile(
    rf"{_POLITE}(?:{_WATCH}|{_TELL}.*{_LATER}|{_LATER}.*\b{_TELL})",
    re.IGNORECASE | re.DOTALL,
)
_ONLY_A_SOURCE = re.compile(
    rf"{_POLITE}(?:from now on,?\s+)?(?:watch|keep an eye on|monitor|tell me about)\s+"
    r"(?:my|the|our|his|her|their)\b",
    re.IGNORECASE,
)
# Strangers' answers, of which many may come: "Tell me when people answer my ad".
_ONLY_STRANGERS = re.compile(
    rf"{_POLITE}{_TELL}\s+(?:when(?:ever)?|if)\s+(?:people|some(?:one|body)"
    r"|any(?:one|body))\s+(?:answers?|repl(?:y|ies)|writes?|responds?)\b"
    r"(?:\s+(?:to\s+)?my\b[\w\s]*?\bfor\s+(?:the|my|an?)\b)?",
    re.IGNORECASE,
)
# A word that may say which of it matters, so that it's no bare source.
_SAYS_WHICH = re.compile(
    r"\d|\b(?:if|when(?:ever)?|once|for|that|which|who|only|but|about|above|below|over"
    r"|under|any(?:thing)?|all|each|every(?:thing)?|new|drops?|changes?)\b",
    re.IGNORECASE,
)
# Longer words say more than what to watch, and may hold a text from elsewhere.
_MOST_WORDS = 12


def wish_of(events: Sequence[Event]) -> str:
    """Give your newest message that answers no question, or an empty text."""
    wish, asked = "", False
    for event in events:
        if event.type == REPLY_READY:
            asked = event.payload.get("run_detail") == ASKED
        elif event.type == USER_MESSAGE:
            if not asked:
                wish = str(event.payload.get("text"))
            asked = False
    return wish


def asks_to_be_told(wish: str) -> bool:
    """Say whether the words may ask to be told of what is yet to come."""
    return _TO_BE_TOLD.search(wish) is not None


def names_only_a_source(wish: str) -> bool:
    """Say whether the words name what to watch and nothing of what matters in it.

    "Watch my bank account" does, and "Watch my bank account for fees" doesn't.
    Answers of whoever it may be are such a source too.
    """
    bare = _ONLY_A_SOURCE.match(wish) or _ONLY_STRANGERS.match(wish)
    if len(wish.split()) > _MOST_WORDS:
        return False
    return bare is not None and _SAYS_WHICH.search(wish, bare.end()) is None
