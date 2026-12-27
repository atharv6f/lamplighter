"""What code sees is wrong with a question to you, or with what it hands you. Pure.

A model told to ask only when it must still asks for leave now and then, or
asks what you just said. Code can see both. It turns a question back once for
each thing it sees, so a check that is wrong costs a step and never the question.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from unicodedata import normalize

from lamplighter.core.asking import Asked, HandedOver
from lamplighter.core.day_words import days_from_nowhere, wrong_soon, wrong_weekdays
from lamplighter.core.given_addresses import is_given

_ASKS_LEAVE = re.compile(
    r"\b(?:should|shall|may|can) i\b|\b(?:want|like) me to\b|\bready to\b"
    r"|\bgo ahead\b|\bis (?:it|this|that) (?:ok|okay|right|fine)\b",
    re.IGNORECASE,
)
_ASKS_MORE = re.compile(
    r"\b(?:what|which|when|who|whom|whose|where|how|or)\b", re.IGNORECASE
)
# A message that starts so asks for what only you can finish: "Buy two tickets".
_ONLY_YOU = re.compile(
    r"\W*(?:(?:please|can you|could you)[\s,]+)*(?:buy|order|pay|purchase|sign)\b",
    re.IGNORECASE,
)
# A message that starts so asks for something of your own to read, and you can change
# all of it: "Write a packing list for the trip".
_YOURS_TO_CHANGE = re.compile(
    r"\W*(?:(?:please|can you|could you)[\s,]+)*(?:write|make|draft|create|start)\b"
    r"[^.?!\n]*\b(?:list|plan|outline|page|notes?|file|document|table|sheet)\b",
    re.IGNORECASE,
)
# Shorter words, such as "the" or "at", stand in most messages by chance.
_LEAST_LETTERS = 4
# The search site takes these for "go straight to the first result" and "send me
# to that site", so a press would open a page whose address you never saw.
_JUMPS = re.compile(r"\\|(?<!\S)!|!(?!\S)")
ASKS_LEAVE = (
    "It asks for leave. Do what the user asked with your tools: a change that needs"
    " their yes asks for it by itself."
)
THEY_FINISH_IT = (
    "If only the user can finish this, call hand_over with what you know, and leave"
    " out what you don't. If you can do it once you have the answer, ask again."
)
# For the second time. Told it once, a model asked the same again three times of four.
STILL_THEIRS = (
    "The user finishes this, and can choose that there. Call hand_over now with the"
    " words you have."
)
FIRST_VERSION = (
    "The user can change all of it later. Make a first version with what you know,"
    " and say what you assumed. If it would be no use without the answer, ask again."
)
NO_ADDRESS = "Give an address, or words for a search."
NOT_A_GIVEN_ADDRESS = (
    "The address must start with https:// and be one the user typed, or one that a"
    " page or a search gave you, letter by letter. Send it again with words for a"
    " web search in search, and no address."
)
JUMPING_SEARCH = (
    "A backslash, and a word that starts or ends with !, make the search site open"
    " another page. Send the search again without them."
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


def why_not_asked(asked: Asked, heard: Heard) -> tuple[str, ...]:
    """Give each thing that is wrong with the question, for the model."""
    found: list[str] = []
    pays = asked.after_the_answer == "user_pays_signs_or_signs_in"
    theirs = pays or _ONLY_YOU.match(heard.newest) is not None
    if theirs:
        found.append(THEY_FINISH_IT)
    elif _YOURS_TO_CHANGE.match(heard.newest):
        found.append(FIRST_VERSION)
    if _ASKS_LEAVE.search(asked.question) and not _ASKS_MORE.search(asked.question):
        found.append(ASKS_LEAVE)
    said = _said_already(asked.answers, heard.newest)
    if said is not None:
        found.append(f'The user said it already: "{said}". Go on with that.')
    days = wrong_days("\n".join((asked.question, *asked.answers)), heard)
    if days is not None:
        found.append(days)
    return (*found, STILL_THEIRS) if theirs else tuple(found)


def why_not_handed(handed: HandedOver, may_be_opened: Sequence[str]) -> str | None:
    """Give what is wrong with what is handed over, for the model, or None.

    `may_be_opened` are the texts an address may come from: what you typed,
    and what a page or a search gave. One from a mail or a file is refused,
    since a mail that says "pay here" must not get a button.
    """
    if handed.address is None and handed.search is None:
        return NO_ADDRESS
    if handed.address is not None and not is_given(handed.address, may_be_opened):
        return NOT_A_GIVEN_ADDRESS
    if handed.search is not None and _JUMPS.search(normalize("NFKC", handed.search)):
        return JUMPING_SEARCH
    return None


def wrong_days(text: str, heard: Heard) -> str | None:
    """Give what is wrong with the days the text names, for the model, or None."""
    wrong = wrong_dates(text, heard.today)
    if wrong is not None:
        return wrong
    nowhere = days_from_nowhere(text, heard.texts, heard.today)
    if nowhere:
        named = " and ".join(nowhere)
        return (
            f"{named} is in nothing the user said and nothing you read. Look the day"
            " up, or leave it out."
        )
    return None


def wrong_dates(text: str, today: date) -> str | None:
    """Give the dates the text sets beside another day's name, or None.

    The calendar alone says so, whatever was said or read in the chat.
    """
    wrong = wrong_weekdays(text, today) + wrong_soon(text, today)
    return f"{'. '.join(wrong)}. Put the day right." if wrong else None


def _said_already(answers: Sequence[str], newest: str) -> str | None:
    # The one answer whose own words, those no other answer has, all stand in your
    # message. One of them alone may stand there by chance. When another answer has
    # even one, you may have named both and the question is a real one.
    said = _words(newest)
    touched: list[tuple[str, bool]] = []
    for answer in answers:
        others = {word for each in answers if each != answer for word in _words(each)}
        own = _words(answer) - others
        if own & said:
            touched.append((answer, own <= said))
    if len(touched) != 1 or not touched[0][1]:
        return None
    return touched[0][0]


def _words(text: str) -> set[str]:
    words = re.findall(r"[^\W_]+", text.casefold())
    return {word for word in words if len(word) >= _LEAST_LETTERS}
