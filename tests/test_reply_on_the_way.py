"""A run's reply keeps what the model wrote beside its calls on the way."""

import asyncio

from lamplighter.adapters import ScriptedReply
from lamplighter.core import run_turn
from lamplighter.ports import Event, Failure, TextPart, ToolCallPart
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import USAGE
from tests.run_history import SESSION, SPEC, inbound
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingClock


def _time(call_id: str) -> ToolCallPart:
    return ToolCallPart(id=call_id, name="current_time", arguments={})


def _replied(*replies: ScriptedReply) -> str:
    # The text of the run's reply, after the model gave these replies.
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*replies)), clock, StubTools(clock))

    async def body() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(inbound("m1", "Made-up question."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert not isinstance(ended, Failure), ended
        return await loop.events(SESSION)

    (ready,) = [event for event in asyncio.run(body()) if event.type == "reply_ready"]
    text = ready.payload["text"]
    assert isinstance(text, str)
    return text


def test_words_beside_each_call_lead_the_reply_in_order() -> None:
    answered = ScriptedReply(
        (TextPart(text="The made-up gate is plum."), _time("t1")), "tool_calls", USAGE
    )
    silent = ScriptedReply((_time("t2"),), "tool_calls", USAGE)
    more = ScriptedReply(
        (TextPart(text="It is late."), _time("t3")), "tool_calls", USAGE
    )
    last = ScriptedReply((TextPart(text="Noted the time."),), "end", USAGE)
    text = _replied(answered, silent, more, last)
    # A call with no words beside it adds nothing.
    said = "The made-up gate is plum.\n\nIt is late.\n\nNoted the time."
    assert text == said


def test_a_reply_with_no_calls_before_it_is_only_its_own_words() -> None:
    last = ScriptedReply((TextPart(text="Noted the time."),), "end", USAGE)
    assert _replied(last) == "Noted the time."


def test_a_chats_reply_keeps_a_text_that_comes_again() -> None:
    # In a chat you read the first as it came, and the reply must not take it back.
    once = ScriptedReply(
        (TextPart(text="The made-up gate is plum."), _time("t1")), "tool_calls", USAGE
    )
    last = ScriptedReply((TextPart(text="The made-up gate is plum."),), "end", USAGE)
    twice = "The made-up gate is plum.\n\nThe made-up gate is plum."
    assert _replied(once, last) == twice
