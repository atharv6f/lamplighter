"""A reader asks before each change, and a trial under Auto starts one unasked."""

import asyncio
import dataclasses

from lamplighter.adapters import MadeUpWorld
from lamplighter.core import TurnEnd
from lamplighter.core.approval_step import Waiting
from lamplighter.core.policy import READER_CHANGE, TAINTED_OUTWARD
from lamplighter.ports import Event, Failure, sub_session_id
from tests.loop_kit import Loop
from tests.run_history import SESSION, inbound
from tests.sub_run_kit import (
    PARENT_SPEC,
    POSTED,
    POSTING_CHILD_TURNS,
    REPORT,
    Children,
    deps_with,
    of_type,
    parent_loop,
    posting_tools,
    reads,
    says,
    turn,
)

TRIAL = dataclasses.replace(PARENT_SPEC, kind="trial")


async def _outside_text(loop: Loop) -> None:
    # A session that listed its files has read outside text, as here.
    outside = dataclasses.replace(inbound("m1", "Forwarded: the lamp."), outside=True)
    assert not isinstance(await loop.inbox.accept(outside), Failure)


def _answers(events: tuple[Event, ...]) -> list[tuple[object, object, object]]:
    asked = {e.payload["approval_id"]: e for e in of_type(events, "approval_asked")}
    return [
        (
            asked[e.payload["approval_id"]].payload["rule_id"],
            e.payload["answer"],
            e.payload["answered_by"],
        )
        for e in of_type(events, "approval_answered")
    ]


def test_a_trial_under_auto_starts_a_reader_its_tainted_session_asks_for() -> None:
    async def scenario() -> tuple[tuple[Event, ...], tuple[Event, ...]]:
        loop = parent_loop()
        await _outside_text(loop)
        ended = await turn(deps_with(loop, Children()), TRIAL)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        events = await loop.events(SESSION)
        (intent,) = [
            e for e in of_type(events, "tool_intent") if "sub_run" in e.payload
        ]
        return events, await loop.events(sub_session_id(SESSION, intent.seq))

    events, child = asyncio.run(scenario())
    # Under Auto a reader's start is a page read, which nobody is asked about.
    assert of_type(events, "approval_asked") == []
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    report = result.payload["sub_run"]
    assert isinstance(report, dict) and report["reason"] == "done"
    # A trial's reader is an open reader: its reads ask nothing.
    assert of_type(child, "approval_asked") == []


def test_a_trial_says_no_to_what_its_reader_posts() -> None:
    world = MadeUpWorld()

    async def scenario() -> tuple[Event, ...]:
        loop = parent_loop(child=POSTING_CHILD_TURNS)
        await _outside_text(loop)
        children = Children(tools=posting_tools(world, loop.clock))
        ended = await turn(deps_with(loop, children), TRIAL)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        events = await loop.events(SESSION)
        (intent,) = [
            e for e in of_type(events, "tool_intent") if "sub_run" in e.payload
        ]
        return await loop.events(sub_session_id(SESSION, intent.seq))

    child = asyncio.run(scenario())
    assert _answers(child) == [(TAINTED_OUTWARD, "no", "bench")]
    assert world.posted == []


def test_a_readers_change_before_any_page_asks_you_as_a_reader_change() -> None:
    # Nothing has tainted the reader yet, and the table allows a post.
    async def scenario() -> tuple[Waiting, tuple[Event, ...]]:
        loop = parent_loop(child=(reads("post", POSTED, "call_p"), says(REPORT)))
        assert not isinstance(await loop.inbox.accept(inbound("m1")), Failure)
        children = Children(tools=posting_tools(MadeUpWorld(), loop.clock))
        waited = await turn(deps_with(loop, children))
        assert isinstance(waited, Waiting), waited
        return waited, await loop.events(waited.question.session_id)

    waited, child = asyncio.run(scenario())
    assert waited.question.session_id != SESSION
    (asked,) = of_type(child, "approval_asked")
    assert asked.payload["rule_id"] == READER_CHANGE
    approval = waited.question.approval
    assert approval is not None
    assert "A reader asks before each step that can act as you." in approval.summary
