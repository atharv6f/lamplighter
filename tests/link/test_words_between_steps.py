"""What a real run wrote between its steps and after them, as the fold hands it out.

The loop joins these words into the one reply it sends you, and the fold
takes that reply apart again, so the two must agree on how they are joined.
"""

import asyncio
from collections.abc import Sequence

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import run_turn
from lamplighter.core.link import Outside, fold, new_fold
from lamplighter.ports import Event, TextPart
from lamplighter.ports.owner_records import Item, ItemChange, ReplyItem, StepItem
from tests.job_life_kit import JobLife, ends, says
from tests.loop_kit import in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_run_rules import DONE, QUESTION, calls, note
from tests.waiting_clock import JumpingClock

RESULT = (
    "Three made-up venues are free: the mill on Monday, the barn on Thursday, and the"
    " old school all week, which costs 300 euros a day."
)


def _items(events: Sequence[Event]) -> list[Item]:
    # Each item as it was last sent, in the order they first came.
    state = new_fold(events[0].session_id, Outside())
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


@pytest.mark.parametrize(
    ("last", "whole"),
    [
        # Written, called, and written once more: told once.
        (RESULT, RESULT),
        # Only a line comes after it, so the result written on the way stays.
        ("Done.", f"{RESULT}\n\nDone."),
    ],
)
def test_a_jobs_result_written_beside_its_ending_is_told_once(
    last: str, whole: str
) -> None:
    life = JobLife()
    (call,) = ends().parts
    beside = ScriptedReply((TextPart(RESULT), call), "tool_calls")
    row = life.run(beside, beside, says(last))
    replies = [each for each in _items(life.events(row)) if isinstance(each, ReplyItem)]
    assert [each.text.text for each in replies] == [whole]
    # With nothing told before it, the text is all answer.
    assert (replies[0].answer or replies[0].text).text == last


def _replies_of_a_job(*script: ScriptedReply) -> list[str]:
    life = JobLife()
    items = _items(life.events(life.run(*script)))
    return [item.text.text for item in items if isinstance(item, ReplyItem)]


def test_a_reply_that_may_be_cut_replaces_no_whole_result() -> None:
    (call,) = ends().parts
    beside = ScriptedReply((TextPart(RESULT), call), "tool_calls")
    cut = RESULT.removesuffix(" euros a day.")
    (text,) = _replies_of_a_job(beside, ScriptedReply((TextPart(cut),), "other"))
    assert text.startswith(f"{RESULT}\n\n{cut}")


def test_a_result_given_back_only_to_say_how_it_went_is_not_lost() -> None:
    assert _replies_of_a_job(says(RESULT), ends(), says("Done.")) == [
        f"{RESULT}\n\nDone."
    ]
    assert _replies_of_a_job(says(RESULT), ends(), says(RESULT)) == [RESULT]


def test_a_reply_given_back_for_what_it_says_is_not_told() -> None:
    claim = "I've saved the plan to plan.md."
    assert _replies_of_a_job(says(claim), ends(), says("Done.")) == ["Done."]
