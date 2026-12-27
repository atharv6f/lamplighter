"""What code sees is wrong with a question to you, or with what it hands you. Pure.

A model told to ask only when it must still asks for leave now and then, or
asks what you just said. Code can see both. It turns a question back once, so
a check that is wrong costs one step and never the question.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from lamplighter.core.asking import Asked, HandedOver
from lamplighter.core.day_words import days_from_nowhere, wrong_weekdays

_ASKS_LEAVE = re.compile(
    r"\b(?:should|shall|may|can) i\b|\b(?:want|like) me to\b|\bready to\b"
    r"|\bgo ahead\b|\bis (?:it|this|that) (?:ok|okay|right|fine)\b",
    re.IGNORECASE,
)
_ASKS_MORE = re.compile(
    r"\b(?:what|which|when|who|whom|whose|where|how|or)\b", re.IGNORECASE
)
# Shorter words, such as "the" or "at", stand in most messages by chance.
_LEAST_LETTERS = 4
ASKS_LEAVE = (
    "It asks for leave. Do what the user asked with your tools: a change that needs"
    " their yes asks for it by itself."
)
THEY_FINISH_IT = (
    "Only the user can finish this. Call hand_over with what you know, and leave out"
    " what you don't."
)
NO_ADDRESS = "Give an address or words for a search, and not both."
NOT_A_GIVEN_ADDRESS = (
    "The address must start with https:// and be one the user typed, or one that a"
    " page or a search gave you, letter by letter. Send it again with words for a"
    " web search in search, and no address."
)
PRIVATE_SEARCH = (
    "The search words hold a private detail, and the search site would get it. Send"
    " it again without that detail."
)


@dataclass(frozen=True, slots=True)
class Heard:
    """What a question is held against.

    `newest` is your newest message, `texts` all that you wrote and that was
    read in the chat, and `today` the day where you are.
    """

    newest: str
    texts: tuple[str, ...]
    today: date


def why_not_asked(asked: Asked, heard: Heard) -> str | None:
    """Give what is wrong with the question, for the model, or None."""
    if asked.finished_by == "user":
        return THEY_FINISH_IT
    if _ASKS_LEAVE.search(asked.question) and not _ASKS_MORE.search(asked.question):
        return ASKS_LEAVE
    said = _said_already(asked.answers, heard.newest)
    if said is not None:
        return f'The user said it already: "{said}". Go on with that.'
    return wrong_days("\n".join((asked.question, *asked.answers)), heard)


def why_not_handed(handed: HandedOver, may_be_opened: Sequence[str]) -> str | None:
    """Give what is wrong with what is handed over, for the model, or None.

    `may_be_opened` are the texts an address may come from: what you typed,
    and what a page or a search gave. One from a mail or a file is refused,
    since a mail that says "pay here" must not get a button.
    """
    if (handed.address is None) == (handed.search is None):
        return NO_ADDRESS
    if handed.address is not None and not _is_given(handed.address, may_be_opened):
        return NOT_A_GIVEN_ADDRESS
    return None


def wrong_days(text: str, heard: Heard) -> str | None:
    """Give what is wrong with the days the text names, for the model, or None."""
    wrong = wrong_weekdays(text, heard.today)
    if wrong:
        return f"{'. '.join(wrong)}. Put the day right."
    nowhere = days_from_nowhere(text, heard.texts, heard.today)
    if nowhere:
        named = " and ".join(nowhere)
        return (
            f"{named} is in nothing the user said and nothing you read. Look the day"
            " up, or leave it out."
        )
    return None


def _said_already(answers: Sequence[str], newest: str) -> str | None:
    # The one answer with a word of its own that stands in your message. When
    # two have one, you named both and the question is a real one.
    said = _words(newest)
    found: list[str] = []
    for answer in answers:
        others = {word for each in answers if each != answer for word in _words(each)}
        if (_words(answer) - others) & said:
            found.append(answer)
    return found[0] if len(found) == 1 else None


def _words(text: str) -> set[str]:
    words = re.findall(r"[^\W_]+", text.casefold())
    return {word for word in words if len(word) >= _LEAST_LETTERS}


def _is_given(address: str, texts: Sequence[str]) -> bool:
    try:
        parts = urlsplit(address)
    except ValueError:
        return False
    # Anything before an `@` is a sign-in, which also hides the real site.
    if parts.scheme != "https" or "@" in parts.netloc or not parts.hostname:
        return False
    if not address.isprintable() or " " in address:
        return False
    # You may have typed it without its "https://".
    bare = re.escape(address.removeprefix("https://").removesuffix("/"))
    # Whole: not the end of a longer name, nor the start of one.
    whole = re.compile(rf"(?<![\w.@-]){bare}(?![\w-]|\.\w|@)")
    return any(whole.search(text) for text in texts)
