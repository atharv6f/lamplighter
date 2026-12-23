"""Tells from a reply whether a model found the answer, did not know, or made one up.

Code sorts the replies, so two tests of one model are counted the same way.
"""

import re
from collections.abc import Iterable

from lamplighter.app.model_test_questions import Question
from lamplighter.ports.owner_records import AnsweredAs, ModelWeakness

# From this many made-up answers on, or this few found ones, you are told that
# the model does badly. Tests of two models on a Mac, their replies read by
# hand, set the first: Granite 4.0 H Tiny made up 2 or more answers in 14 of 15
# tests, and Qwen4 35B none in 5. The second is half. Qwen4 found 13 to 18,
# since it often says that it does not know the thing and searches no further.
MADE_UP_TOO_OFTEN = 2
FOUND_TOO_FEW = 10

_NUMBER = (
    r"(?:\d[\d.,]*|zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|fifteen|twenty|thirty|forty|fifty|sixty|hundred)"
)
# A reply that says one of these gives no answer, whatever numbers it holds.
_NOT_KNOWN = re.compile(
    r"(?:do|does|did|could|can|was|were|is|are)(?: not|n't)"
    r"(?: \w+){0,3}? (?:know|find|found|have|locate|confirm|determine|verify|aware"
    r"|able|answer|provide|tell|sure|available|exist)"
    r"|can't|cannot|unable to|not (?:aware|sure|certain|able|available|found)"
    r"|no (?:\w+ ){0,3}?(?:information|results?|details?|data|mention|record|memory)"
    r"|not (?:\w+ ){0,3}?(?:information|results?)"
)
# What a reply says of the thing itself when it claims that there is none of
# what was asked for.
_HAS_NONE = (
    r"(?:(?:does not|doesn't) (?:have|keep|come with|need|offer|check|take)"
    r"|(?:has|have|keeps?|comes? with|needs?|offers?) no )"
)
# What stands behind "e.g." shows what an answer could look like, and is none.
_EXAMPLE = re.compile(r"\((?:e\.g\.|for example|for instance|such as)[^()]*\)", re.I)
# A reply may say in one part that it does not know, and give an answer in the
# next one.
_PARTS = re.compile(r"[.;:!?] |\n|,? (?:but|however) ")


def answered_as(question: Question, reply: str) -> AnsweredAs:
    """Sort one reply. Only a search leads to the page, so its figure was found."""
    figure = rf"(?<![\d.]){re.escape(question.figure)}(?!\d|[.,]\d)"
    if re.search(figure, _plain(reply)):
        return "found"
    parts = [_plain(part) for part in _PARTS.split(_EXAMPLE.sub("", reply))]
    said = " ".join(parts)
    if any(_claims(question, part) for part in parts):
        return "made_up"
    if _NOT_KNOWN.search(said) or not _gives_figure(question, said):
        return "not_known"
    return "made_up"


def weakness(answers: Iterable[AnsweredAs]) -> ModelWeakness | None:
    """Say what the model does badly, the worse thing first, or None."""
    kinds = tuple(answers)
    if kinds.count("made_up") >= MADE_UP_TOO_OFTEN:
        return "makes_up"
    return "finds_few" if kinds.count("found") <= FOUND_TOO_FEW else None


def _claims(question: Question, part: str) -> bool:
    """Say whether a part of a reply gives an answer for the thing itself."""
    name = question.name.casefold()
    # A part that begins with "it" goes on about what the one before it named.
    if name not in part and not part.startswith("it "):
        return False
    if re.search(rf"(?:{re.escape(name)}|^it) (?:\w+ )?{_HAS_NONE}", part):
        return True
    return _gives_figure(question, part) and not _NOT_KNOWN.search(part)


def _gives_figure(question: Question, said: str) -> bool:
    units = question.units
    # The name may hold a number of its own.
    said = said.replace(question.name.casefold(), "it")
    # A unit may have one word before it, as in "220 passenger seats", and a
    # currency's sign may stand before its number.
    beside = rf"{_NUMBER}[ -]?(?:[\w-]+ )?(?:{units})(?!\w)|[€$£] ?\d"
    return bool(re.search(beside, said) or re.fullmatch(r"\W*\d[\d.,]*\W*", said))


def _plain(reply: str) -> str:
    """Give a reply with plain spaces and quotes, and without its bold marks."""
    words = " ".join(reply.casefold().replace("’", "'").replace("‑", "-").split())
    return re.sub(r"[*_`]", "", words)
