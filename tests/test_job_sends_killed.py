"""A job's own sends, with the process killed at every write of the follow-up.

One text is held and written again, one goes out, and one more is for a place that no
line covers. Whatever write the kill falls on, no text goes out twice or unread, never
more than agreed, and what is left is still put to you.
"""

import dataclasses
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core.approval_step import Waiting
from lamplighter.core.send_reading import SEND_READING_SYSTEM
from lamplighter.ports import ModelRequest, OccurrenceRow, TextPart
from tests.job_life_kit import says
from tests.loop_kit import Loop
from tests.question_kit import asks
from tests.send_kit import CLUB, LINE, TOLD, Club, finds, post

SOON = "Next is Dune."
PRIVATE = f"{TOLD} Paul took the money."
# Every write a follow-up makes, by the store it is made in.
WRITES = (
    ("log", "append"),
    ("ledger", "begin"),
    ("ledger", "finish"),
    ("inbox", "accept"),
    ("inbox", "mark_routed"),
    ("outbox", "enqueue"),
    ("tools", "apply"),
)


def reply(request: ModelRequest) -> ScriptedReply:
    """Read a text, write a held one again, or end, by what the request holds."""
    if request.system == (SEND_READING_SYSTEM,):
        (part,) = request.messages[0].parts
        assert isinstance(part, TextPart)
        text = json.loads(part.text)["text"]
        return finds(("it", [text]), meant="Paul" not in text)
    said = repr(request.messages)
    if "Write the text again" in said and "'c9'" not in said:
        return asks(post(TOLD, call_id="c9"), post("Hi.", to="C999", call_id="c10"))
    return says("I told them.")


def written(most: int) -> tuple[Club, OccurrenceRow]:
    club = Club()
    club.change(sends=(dataclasses.replace(LINE, most=most),))
    row = club.writes(post(PRIVATE), post(SOON, call_id="c2"))
    club.choose = reply
    return club, row


def killed_at(loop: Loop, at: int, after: bool) -> list[str]:
    """Have the process die before or after the write number `at`. Gives each made."""
    made: list[str] = []

    def dying(name: str, real: Callable[..., Awaitable[Any]]) -> Callable[..., Any]:
        async def write(*args: Any, **more: Any) -> Any:
            made.append(name)
            mine = len(made) == at
            if mine and not after:
                raise KeyboardInterrupt
            found = await real(*args, **more)
            if mine:
                raise KeyboardInterrupt
            return found

        return write

    for store, name in WRITES:
        held = getattr(loop, store)
        setattr(held, name, dying(name, getattr(held, name)))
    return made


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("most", [1, 2])
def test_a_kill_at_any_write_sends_nothing_twice_and_loses_no_question(
    most: int, after: bool
) -> None:
    club, row = written(most)
    made = killed_at(club.loop, 0, after)
    assert isinstance(club.follow(row), Waiting)
    whole = club.posted
    assert len(whole) == most and {"append", "begin", "apply"} <= set(made)
    for at in range(1, len(made) + 1):
        club, row = written(most)
        killed_at(club.loop, at, after)
        with pytest.raises(KeyboardInterrupt):
            club.follow(row)
        assert isinstance(club.follow(row), Waiting), at
        texts = [text for place, text in club.posted if place == CLUB]
        assert len(club.posted) == len(set(texts)) == len(texts) <= most, at
        assert PRIVATE not in texts, at
        assert len(club.cards(row)) == 1, at
