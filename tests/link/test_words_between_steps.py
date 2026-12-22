"""What a real run wrote between its steps and after them, as the fold hands it out.

The loop joins these words into the one reply it sends you, and the fold
takes that reply apart again, so the two must agree on how they are joined.
"""

import asyncio
from collections.abc import Sequence

from lamplighter.core import run_turn
from lamplighter.core.link import Outside, fold, new_fold
from lamplighter.ports import Event, TextPart
from lamplighter.ports.owner_records import Item, ItemChange, ReplyItem, StepItem
from tests.loop_kit import in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_run_rules import DONE, QUESTION, calls, note
from tests.waiting_clock import JumpingClock


def _items(events: Sequence[Event]) -> list[Item]:
    # Each item as it was last sent, in the order they first came.
    state = new_fold(SESSION, Outside())
    items: dict[str, Item] = {}
    for event in events:
        folded = fold(state, event)
        state = folded.fold
        for change in folded.changes:
            if isinstance(change, ItemChange) and change.item.kind != "marker":
                items[change.item.id] = change.item
    return list(items.values())


def test_the_steps_and_the_answer_hold_every_word_of_the_reply_once() -> None:
    async def scenario() -> Sequence[Event]:
        turns = (
            calls(TextPart(text="First, one."), note("c1", 1), note("c2", 2)),
            calls(note("c3", 3)),
            calls(TextPart(text="Now the last."), note("c4", 4)),
            DONE,
        )
        clock = JumpingClock()
        model = ModelByRequest(in_order(*turns), clock)
        loop = in_memory(model, clock, note_tools(clock))
        await loop.inbox.accept(inbound("n1", QUESTION))
        await run_turn(SESSION, SPEC, loop.deps)
        return await loop.events(SESSION)

    items = _items(asyncio.run(scenario()))
    steps = [item for item in items if isinstance(item, StepItem)]
    said = [step.said.text if step.said else None for step in steps]
    assert said == ["First, one.", None, None, "Now the last."]
    (reply,) = (item for item in items if isinstance(item, ReplyItem))
    assert reply.answer is not None
    assert reply.answer.text == "All done."
    assert reply.text.text == "First, one.\n\nNow the last.\n\nAll done."
