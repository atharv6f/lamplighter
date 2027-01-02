"""At most three questions in a row, and what each of them tells you of the rest."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import asking_run_spec, run_turn
from lamplighter.core.asking import ASK_YOU
from lamplighter.core.asking_tools import ENOUGH_ASKED
from lamplighter.core.link import Outside, new_fold
from lamplighter.core.link.timeline import timeline_of
from lamplighter.core.questions_in_a_row import questions_in_a_row
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    TextPart,
    ToolCallPart,
    inbound_event_id,
)
from lamplighter.ports import owner_records as records
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound


def asks(number: int, **more: object) -> ScriptedReply:
    arguments = {
        "question": f"Which one, part {number}?",
        "answers": ["The first", "The second"],
        "after_the_answer": "you_do_it",
        **more,
    }
    call = ToolCallPart(f"q{number}", ASK_YOU, arguments)  # pyright: ignore[reportArgumentType]
    return ScriptedReply((call,), "tool_calls")


def says(text: str = "Done.") -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def talked(
    replies: Sequence[ScriptedReply], messages: Sequence[str | Inbound]
) -> tuple[Event, ...]:
    async def scenario() -> tuple[Event, ...]:
        loop = in_memory(ModelByRequest(in_order(*replies)))
        for place, said in enumerate(messages):
            message = inbound(f"n{place}", said) if isinstance(said, str) else said
            assert not isinstance(await loop.inbox.accept(message), Failure)
            await run_turn(SESSION, asking_run_spec(SPEC), loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(scenario())


def refusals(events: Sequence[Event]) -> int:
    results = [e.payload["text"] for e in events if e.type == "tool_result"]
    return sum(ENOUGH_ASKED in str(text) for text in results)


def places(events: Sequence[Event]) -> list[tuple[int | None, int | None]]:
    items = timeline_of(new_fold(SESSION, Outside()), events).items
    return [(e.number, e.of) for e in items if isinstance(e, records.ChoiceItem)]


FOUR = ["Watch the lease.", "As before.", "As before.", "As before."]


def test_a_fourth_question_in_a_row_is_refused_and_the_run_goes_on() -> None:
    events = talked([asks(1), asks(2), asks(3), asks(4), says()], FOUR)
    assert refusals(events) == 1
    replies = [e.payload["text"] for e in events if e.type == "reply_ready"]
    assert str(replies[-1]).startswith("Done.")


def test_the_same_fourth_question_is_refused_each_time() -> None:
    events = talked([asks(1), asks(2), asks(3), asks(4), asks(4), says()], FOUR)
    assert refusals(events) == 2


def test_a_turn_without_a_question_starts_the_count_again() -> None:
    said = [*FOUR[:3], "Thanks.", "Another thing."]
    events = talked([asks(1), asks(2), says(), asks(3), asks(4)], said)
    assert refusals(events) == 0
    assert questions_in_a_row(events).count == 2


def test_a_question_you_ask_back_does_not_use_one_up() -> None:
    said = [*FOUR[:3], "What is it for?"]
    events = talked([asks(1), asks(2), asks(3), asks(3)], said)
    assert refusals(events) == 0
    assert questions_in_a_row(events).count == 3
    # Your answer to it is an answer, so the one after it is the fourth.
    events = talked([asks(1), asks(2), asks(3), asks(3), asks(4), says()], [*said, "A"])
    assert refusals(events) == 1


def test_a_plain_reply_to_your_question_keeps_the_open_ones_count() -> None:
    said = [*FOUR[:3], "What is it for?", "As before."]
    events = talked(
        [asks(1), asks(2), asks(3), says("It is new."), asks(4), says()], said
    )
    assert refusals(events) == 1


def test_a_changed_message_starts_the_count_again() -> None:
    changed = replace(
        inbound("n9", "Watch the rent."), replaces=inbound_event_id("terminal", "n0")
    )
    events = talked([asks(1), asks(2), asks(3), asks(4)], [*FOUR[:3], changed])
    assert refusals(events) == 0


@pytest.mark.parametrize(
    ("planned", "shown"),
    [
        ((None, None), [(None, None), (2, 2)]),
        ((2, 2), [(1, 2), (2, 2)]),
        ((3, None), [(1, 3), (2, 2)]),
        ((1, 1), [(None, None), (2, 2)]),
    ],
)
def test_a_question_says_its_place_when_there_are_more(
    planned: tuple[int | None, int | None],
    shown: list[tuple[int | None, int | None]],
) -> None:
    replies = [
        asks(place, **({} if of is None else {"of": of}))
        for place, of in enumerate(planned, 1)
    ]
    assert places(talked(replies, FOUR[:2])) == shown


def test_more_than_three_planned_is_not_asked() -> None:
    events = talked([asks(1, of=4), says()], FOUR[:1])
    assert places(events) == []
