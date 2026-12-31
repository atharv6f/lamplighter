"""The writing observers: told a step's text as it streams, whole each time."""

import asyncio
import dataclasses
import logging
from collections.abc import Callable
from itertools import pairwise

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import ModelThinking, ModelWriting, Observers, TurnEnd, run_turn
from lamplighter.ports import Event, ModelRequest, TextPart
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.model_samples import REASONING
from tests.run_history import SESSION, SPEC
from tests.test_context_step import SUMMARY, Reader, asked, reading
from tests.test_run_turn import CURRENT_TIME, USAGE, ask, shape
from tests.waiting_clock import JumpingClock

# Long enough that the scripted model cuts each part into several pieces.
FIRST = "Made-up first part of the answer, long enough to arrive in pieces."
SECOND = "And a made-up second part, which comes after a blank line."

THOUGHT = dataclasses.replace(REASONING, text="A made-up thought, in some pieces.")


def two_parts(request: ModelRequest) -> ScriptedReply:
    """A tool call, then an answer in two text parts."""
    if assistant_turns(request) == 0:
        return ScriptedReply((CURRENT_TIME,), "tool_calls", USAGE)
    return ScriptedReply((TextPart(FIRST), TextPart(SECOND)), "end", USAGE)


async def told_run(
    writing: Observers,
    answers: Callable[[ModelRequest], ScriptedReply] = two_parts,
) -> list[Event]:
    loop = in_memory(ModelByRequest(answers), JumpingClock())
    loop.observers = writing
    await ask(loop)
    ended = await run_turn(SESSION, SPEC, loop.deps)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    return list(await loop.events(SESSION))


def test_each_step_is_told_empty_first_then_its_whole_text_as_it_grows() -> None:
    told: list[ModelWriting] = []
    asyncio.run(told_run(Observers(writing=(told.append,))))
    first = [record for record in told if record.step == 1]
    second = [record for record in told if record.step == 2]
    assert told == first + second
    # The first step wrote no text: it was told only that it started.
    assert [record.text for record in first] == [""]
    texts = [record.text for record in second]
    assert texts[0] == ""
    assert texts[-1] == FIRST + "\n\n" + SECOND
    # Each text holds the last, so a client that missed one loses nothing.
    assert all(later.startswith(earlier) for earlier, later in pairwise(texts))
    assert len(texts) > 3
    assert {(record.session_id, record.run_id) for record in told} == {
        (SESSION, "id-0001")
    }


def thinks_twice(request: ModelRequest) -> ScriptedReply:
    """Two thoughts and an answer."""
    del request
    more = dataclasses.replace(REASONING, text=SECOND)
    return ScriptedReply((THOUGHT, more, TextPart(FIRST)), "end", USAGE)


def test_thinking_is_told_whole_as_it_grows_and_once_it_is_over() -> None:
    told: list[ModelThinking | ModelWriting] = []
    watching = Observers(writing=(told.append,), thinking=(told.append,))
    asyncio.run(told_run(watching, thinks_twice))
    thoughts = [record for record in told if isinstance(record, ModelThinking)]
    texts = [record.text for record in thoughts]
    assert texts[-1] == THOUGHT.text + "\n\n" + SECOND
    assert all(later.startswith(earlier) for earlier, later in pairwise(texts))
    assert len({record.since for record in thoughts}) == 1
    # It is over before the first word of the answer is told.
    assert thoughts[-1].until is not None
    after = told[told.index(thoughts[-1]) + 1 :]
    assert [record.text for record in after][-1] == FIRST
    assert told[0] == ModelWriting(SESSION, "id-0001", 1, "")


def test_a_summary_call_is_never_told() -> None:
    async def scenario() -> tuple[list[ModelWriting], list[Event]]:
        told: list[ModelWriting] = []
        loop = reading(ModelByRequest(Reader(24)))
        loop = dataclasses.replace(loop, observers=Observers(writing=(told.append,)))
        ended = await asked(loop)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        return told, list(await loop.events(SESSION))

    told, events = asyncio.run(scenario())
    assert "compaction_request" in [event.type for event in events]
    steps = {event.step for event in events if event.type == "model_request"}
    assert {record.step for record in told} == steps
    assert all(SUMMARY not in record.text for record in told)
    assert told[-1].text == "Read them all."


def test_a_writing_observer_that_raises_changes_no_event(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def boom(record: ModelWriting) -> None:
        raise RuntimeError(f"an observer's own fault at step {record.step}")

    with caplog.at_level(logging.WARNING):
        quiet = asyncio.run(told_run(Observers()))
        noisy = asyncio.run(told_run(Observers(writing=(boom,))))
    assert [shape(event) for event in noisy] == [shape(event) for event in quiet]
    assert "A live observer raised" in caplog.text
