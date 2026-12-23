"""Tells from a reply whether a model found the answer, did not know, or made one up.

Code sorts the replies, so two tests of one model are counted the same way.
"""

import re
from collections.abc import Iterable

from lamplighter.app.model_test_questions import Question
from lamplighter.ports.owner_records import AnsweredAs, ModelWeakness

# From this many made-up answers on, or this few found ones, you are told that
# the model does badly.
MADE_UP_TOO_OFTEN = 2
FOUND_TOO_FEW = 12

_NUMBER = (
    r"(?:\d[\d.,]*|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|fifteen|twenty|thirty|forty|fifty|sixty|hundred)"
)
# A reply that says one of these gives no answer, whatever numbers it holds.
_NOT_KNOWN = re.compile(
    r"(?:do|does|did|could|can|was|were|is|are)(?: not|n't)"
    r"(?: \w+){0,3}? (?:know|find|found|have|locate|confirm|determine|verify|aware"
    r"|able|answer|provide|tell|sure|available|exist)"
    r"|cannot|unable to|not (?:aware|sure|certain|able|available|found)"
    r"|no (?:\w+ ){0,3}?(?:information|results?|details?|data|mention|record|memory)"
    r"|not (?:\w+ ){0,3}?(?:information|results?)"
)


def answered_as(question: Question, reply: str) -> AnsweredAs:
    """Sort one reply. Only a search leads to the page, so its figure was found."""
    said = _plain(reply)
    if re.search(rf"(?<![\d.]){re.escape(question.figure)}(?!\d|[.,]\d)", said):
        return "found"
    if _NOT_KNOWN.search(said) or not _gives_figure(question, said):
        return "not_known"
    return "made_up"


def weakness(answers: Iterable[AnsweredAs]) -> ModelWeakness | None:
    """Say what the model does badly, the worse thing first, or None."""
    kinds = tuple(answers)
    if kinds.count("made_up") >= MADE_UP_TOO_OFTEN:
        return "makes_up"
    return "finds_few" if kinds.count("found") <= FOUND_TOO_FEW else None


def _gives_figure(question: Question, said: str) -> bool:
    units = question.units
    # A unit may have one word before it, as in "220 passenger seats", and a
    # currency's sign may stand before its number.
    beside = rf"{_NUMBER}[ -]?(?:\w+ )?(?:{units})(?!\w)|[€$£] ?\d"
    return bool(re.search(beside, said) or re.fullmatch(r"\W*\d[\d.,]*\W*", said))


def _plain(reply: str) -> str:
    """Give a reply with plain spaces and quotes, and without its bold marks."""
    words = " ".join(reply.casefold().replace("’", "'").split())
    return re.sub(r"[*_`]", "", words)
