"""A message that asks to use only the model on this Mac, for its own run only.

The made-up settings have one model, and its calls leave this Mac, so a
run kept on this Mac finds no model it may call and ends without one.
"""

import asyncio
import dataclasses

from lamplighter.adapters import ScriptedReply
from lamplighter.core import TurnEnd, run_turn, session_is_private
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.sub_run_brief import SubRunBrief
from lamplighter.core.sub_run_start import brief_row
from lamplighter.ports import (
    Event,
    Inbound,
    ModelRequest,
    SubRunOrigin,
    TextPart,
    Usage,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import AT, SESSION, SPEC, History, inbound
from tests.waiting_clock import JumpingClock

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)


class Counted:
    """A made-up model that answers every request and counts them."""

    def __init__(self) -> None:
        self.requests = 0

    def choose(self, request: ModelRequest) -> ScriptedReply:
        del request
        self.requests += 1
        return ScriptedReply((TextPart(text="Done."),), "end", USAGE)


async def _turn(loop: Loop, native_id: str, on_this_mac: bool) -> TurnEnd:
    row = dataclasses.replace(inbound(native_id), on_this_mac=on_this_mac)
    await loop.inbox.accept(row)
    ended = await run_turn(SESSION, SPEC, loop.deps)
    assert isinstance(ended, TurnEnd), ended
    return ended


def _starts(events: tuple[Event, ...]) -> list[Event]:
    return [event for event in events if event.type == "run_started"]


def test_a_run_kept_on_this_mac_calls_no_model_that_leaves_it() -> None:
    model = Counted()

    async def scene() -> tuple[TurnEnd, tuple[Event, ...]]:
        loop = in_memory(ModelByRequest(model.choose), JumpingClock())
        ended = await _turn(loop, "m1", on_this_mac=True)
        return ended, await loop.events(SESSION)

    ended, events = asyncio.run(scene())
    assert ended.reason == "failed"
    assert model.requests == 0
    (end,) = [event for event in events if event.type == "run_end"]
    assert end.payload["detail"] == "no_model"
    (started,) = _starts(events)
    assert started.payload["on_this_mac"] is True
    assert started.payload["private"] is False


def test_the_next_run_of_the_session_is_an_ordinary_one() -> None:
    model = Counted()

    async def scene() -> tuple[TurnEnd, tuple[Event, ...]]:
        loop = in_memory(ModelByRequest(model.choose), JumpingClock())
        await _turn(loop, "m1", on_this_mac=True)
        ended = await _turn(loop, "m2", on_this_mac=False)
        return ended, await loop.events(SESSION)

    ended, events = asyncio.run(scene())
    assert ended.reason == "done"
    assert model.requests == 1
    first, second = _starts(events)
    assert "on_this_mac" not in second.payload
    assert first.payload["on_this_mac"] is True
    assert not session_is_private(events)


def test_the_child_of_a_run_kept_on_this_mac_is_kept_there_too() -> None:
    origin = SubRunOrigin("sess-parent", "run-1", 3, "explorer", 1)
    brief = SubRunBrief("sess-child", "explorer", "Look.", 10, 60, 1_000, 0, 1, {})

    def child(history: History) -> Inbound:
        made = view_of(history.events)
        assert isinstance(made, RunView), made
        return brief_row("sess-parent", origin, brief, made, SPEC, AT)

    assert child(History().start(on_this_mac=True)).on_this_mac
    assert not child(History().start()).on_this_mac
