"""A kill at any store call of a sub-run loses nothing and does nothing twice.

The parent starts a reader, the reader opens one page and reports, and the
parent answers. The process dies just before or just after each call, and
a new process carries the session on to its end. Every kill must leave the
same end as a run with no kill: one start, one child run, one report, the
parent's answer sent once and the child's reply never.
"""

import asyncio
import contextlib
import dataclasses
from collections.abc import Sequence

from lamplighter.core import Deps
from lamplighter.core.harness_texts import SUB_RUN_TOOLS_GONE
from lamplighter.core.sub_run_carry import NOT_STARTED
from lamplighter.ports import RUN_END, RUN_STARTED, Event, Failure, sub_session_id
from tests.loop_kit import Loop
from tests.port_counter import (
    CountedInbox,
    CountedLog,
    CountedModel,
    CountedOutbox,
    CountedTools,
    Counter,
    When,
)
from tests.run_history import SESSION, inbound, stop
from tests.sub_run_kit import (
    Children,
    ask,
    deps_with,
    fresh,
    of_type,
    page_tools,
    parent_loop,
    turn,
)

# A run that is carried on again ends in a few calls. More means it loops.
MOST_TURNS = 8


class Killed(BaseException):
    """The process dies here. Nothing in the code may catch it."""


def _counted(loop: Loop, children: Children, counter: Counter) -> Deps:
    deps = deps_with(loop, children)
    (name,) = deps.models
    return dataclasses.replace(
        deps,
        log=CountedLog(loop.log, counter),
        inbox=CountedInbox(loop.inbox, counter),
        outbox=CountedOutbox(loop.outbox, counter),
        models={name: CountedModel(deps.models[name], counter)},
    )


async def _to_the_end(deps: Deps) -> None:
    for _ in range(MOST_TURNS):
        ended = await turn(fresh(deps))
        assert not isinstance(ended, Failure), ended
        if ended is None:
            return
    raise AssertionError("the session never came to rest")


async def _calls_of_a_run_with_no_kill() -> int:
    counter = Counter()
    loop = parent_loop()
    children = Children(tools=CountedTools(page_tools(), counter))
    await ask(loop)
    await _to_the_end(_counted(loop, children, counter))
    return counter.calls


async def _killed_at(number: int, when: When) -> tuple[Loop, Children]:
    async def hook(at: int, moment: When, name: str) -> None:
        del name
        if (at, moment) == (number, when):
            raise Killed

    loop = parent_loop()
    await _killed_by(loop, Children(), Counter(hook))
    # The new process counts nothing, so its calls never meet the kill.
    # What the dead process built is the provider's to clear when it starts,
    # so only the new process's opens must be closed.
    children = Children()
    await _to_the_end(deps_with(loop, children))
    return loop, children


async def _killed_by(loop: Loop, children: Children, counter: Counter) -> None:
    """Ask, and run the first process until its hook kills it."""
    children.tools = CountedTools(page_tools(), counter)
    await ask(loop)
    with contextlib.suppress(Killed):
        await turn(_counted(loop, children, counter))


async def _what_is_wrong(loop: Loop, children: Children) -> list[str]:
    wrong: list[str] = []
    parent = await loop.events(SESSION)
    intents = [e for e in of_type(parent, "tool_intent") if "sub_run" in e.payload]
    results = [e for e in of_type(parent, "tool_result") if "sub_run" in e.payload]
    if len(intents) != 1 or len(results) != 1:
        return [f"{len(intents)} starts and {len(results)} reports"]
    if results[0].cause != intents[0].event_id:
        wrong.append("the report answers another call")
    child = sub_session_id(SESSION, intents[0].seq)
    events = await loop.events(child)
    if len(of_type(events, RUN_STARTED)) != 1 or len(of_type(events, RUN_END)) != 1:
        wrong.append("the child did not run exactly once")
    if len(of_type(parent, RUN_END)) != 1:
        wrong.append("the parent did not end exactly once")
    pending = await loop.inbox.pending()
    assert not isinstance(pending, Failure)
    if pending:
        wrong.append(f"{len(pending)} rows still wait")
    due = await loop.outbox.due()
    assert not isinstance(due, Failure)
    sessions = [out.session_id for out in due]
    if sessions != [SESSION]:
        wrong.append(f"the outbox holds messages of {sessions}")
    if children.opened_after_close or len(children.opened) != len(children.closed):
        wrong.append("the child's tools were not let go at its end")
    return wrong


def test_a_kill_at_any_call_of_a_sub_run_leaves_the_same_end() -> None:
    asyncio.run(_a_kill_at_any_call_of_a_sub_run_leaves_the_same_end())


async def _a_kill_at_any_call_of_a_sub_run_leaves_the_same_end() -> None:
    calls = await _calls_of_a_run_with_no_kill()
    # The parent, its child and the page make far more calls than this.
    assert calls > 40
    found: dict[str, list[str]] = {}
    for number in range(1, calls + 1):
        for when in ("before", "after"):
            loop, children = await _killed_at(number, when)
            wrong = await _what_is_wrong(loop, children)
            if wrong:
                found[f"{when} call {number}"] = wrong
    assert found == {}


def test_a_stop_that_came_while_the_process_was_dead_stops_the_child() -> None:
    asyncio.run(_a_stop_that_came_while_the_process_was_dead_stops_the_child())


async def _a_stop_that_came_while_the_process_was_dead_stops_the_child() -> None:
    # The child's page read has its intent saved and has not begun.
    async def hook(at: int, moment: When, name: str) -> None:
        del at
        if (moment, name) == ("before", "tools.call browser_open"):
            raise Killed

    loop, children = parent_loop(), Children()
    await _killed_by(loop, children, Counter(hook))
    accepted = await loop.inbox.accept(stop("stop1"))
    assert not isinstance(accepted, Failure)
    await _to_the_end(deps_with(loop, children))
    (child_end,) = of_type(
        await loop.events(_child_of(await loop.events(SESSION))), RUN_END
    )
    assert child_end.payload["reason"] == "cancelled"
    (parent_end,) = of_type(await loop.events(SESSION), RUN_END)
    assert parent_end.payload["reason"] == "cancelled"


def test_a_call_whose_child_never_started_is_answered_after_a_kill() -> None:
    asyncio.run(_a_call_whose_child_never_started_is_answered_after_a_kill())


async def _a_call_whose_child_never_started_is_answered_after_a_kill() -> None:
    # The tools could not be built and the brief was used up, then the
    # process died before the call's result was saved. The tools can be
    # built now, and the brief must not be run all the same.
    async def hook(at: int, moment: When, name: str) -> None:
        del at
        if (moment, name) == (
            "after",
            "inbox.mark_routed",
        ) and "inbox.session_of" in counter.names:
            raise Killed

    counter = Counter(hook)
    loop = parent_loop()
    await _killed_by(loop, Children(refuse=True), counter)
    children = Children()
    await _to_the_end(deps_with(loop, children))
    parent = await loop.events(SESSION)
    child = _child_of(parent)
    (result,) = [
        e for e in of_type(parent, "tool_result") if e.payload["call_id"] == "call_r"
    ]
    assert result.payload["harness"] == "not_run"
    assert result.payload["text"] == NOT_STARTED
    assert await loop.events(child) == () and children.opened == []
    (parent_end,) = of_type(parent, RUN_END)
    assert parent_end.payload["reason"] == "done"


def test_a_row_that_came_for_the_child_as_it_ended_is_used_up() -> None:
    asyncio.run(_a_row_that_came_for_the_child_as_it_ended_is_used_up())


async def _a_row_that_came_for_the_child_as_it_ended_is_used_up() -> None:
    # The parent's stop was passed on just after the child's run ended,
    # so the child's loop never read it.
    loop, children = parent_loop(), Children()

    async def hook(at: int, moment: When, name: str) -> None:
        del at
        if (moment, name) == ("after", "log.append run_end") and not passed:
            passed.append(True)
            child = _child_of(await loop.events(SESSION))
            accepted = await loop.inbox.accept(stop("late", child))
            assert not isinstance(accepted, Failure)

    passed: list[bool] = []
    counter = Counter(hook)
    children.tools = CountedTools(page_tools(), counter)
    await ask(loop)
    await _to_the_end(_counted(loop, children, counter))
    assert passed and await loop.pending() == ()


def _child_of(parent: Sequence[Event]) -> str:
    (intent,) = [e for e in of_type(parent, "tool_intent") if "sub_run" in e.payload]
    return sub_session_id(SESSION, intent.seq)


def test_a_message_for_a_child_that_ended_before_a_kill_starts_no_second_run() -> None:
    asyncio.run(_a_message_for_an_ended_child_starts_no_second_run())


async def _a_message_for_an_ended_child_starts_no_second_run() -> None:
    # The child's run ended and the process died before its report was
    # saved. A message for the child came while it was dead.
    async def hook(at: int, moment: When, name: str) -> None:
        del at
        if (moment, name) == ("after", "log.append run_end"):
            raise Killed

    loop, children = parent_loop(), Children()
    await _killed_by(loop, children, Counter(hook))
    child = _child_of(await loop.events(SESSION))
    accepted = await loop.inbox.accept(inbound("late", "yes", child))
    assert not isinstance(accepted, Failure)
    await _to_the_end(deps_with(loop, children))
    assert len(of_type(await loop.events(child), RUN_STARTED)) == 1
    assert await loop.pending() == ()
    (parent_end,) = of_type(await loop.events(SESSION), RUN_END)
    assert parent_end.payload["reason"] == "done"


def test_tools_that_cannot_be_built_again_stop_a_started_child() -> None:
    asyncio.run(_tools_that_cannot_be_built_again_stop_a_started_child())


async def _tools_that_cannot_be_built_again_stop_a_started_child() -> None:
    # The child's page read has its intent saved, and after the kill its
    # tools cannot be built. Its run ends and its parent goes on.
    async def hook(at: int, moment: When, name: str) -> None:
        del at
        if (moment, name) == ("before", "tools.call browser_open"):
            raise Killed

    loop = parent_loop()
    await _killed_by(loop, Children(), Counter(hook))
    await _to_the_end(deps_with(loop, Children(refuse=True)))
    parent = await loop.events(SESSION)
    (child_end,) = of_type(await loop.events(_child_of(parent)), RUN_END)
    assert child_end.payload["reason"] == "cancelled"
    (result,) = [e for e in of_type(parent, "tool_result") if "sub_run" in e.payload]
    assert result.payload["is_error"] is True
    assert SUB_RUN_TOOLS_GONE in str(result.payload["text"])
    report = result.payload["sub_run"]
    assert isinstance(report, dict) and report["detail"] == "tools_gone"
    (parent_end,) = of_type(parent, RUN_END)
    assert parent_end.payload["reason"] == "done"
    assert await loop.pending() == ()


def test_a_stop_for_a_child_that_never_starts_is_used_up_with_its_brief() -> None:
    asyncio.run(_a_stop_for_a_child_that_never_starts_is_used_up_with_its_brief())


async def _a_stop_for_a_child_that_never_starts_is_used_up_with_its_brief() -> None:
    # The brief is put, the process dies before the child starts, and a
    # stop comes for the parent. Then the child's tools cannot be built.
    async def hook(at: int, moment: When, name: str) -> None:
        before = counter.names[at - 2] if at > 1 else ""
        if moment == "after" and before == "log.append tool_intent":
            raise Killed

    counter = Counter(hook)
    loop = parent_loop()
    await _killed_by(loop, Children(), counter)
    assert counter.names[-2:][0] == "log.append tool_intent"
    accepted = await loop.inbox.accept(stop("stop1"))
    assert not isinstance(accepted, Failure)
    await _to_the_end(deps_with(loop, Children(refuse=True)))
    parent = await loop.events(SESSION)
    assert await loop.events(_child_of(parent)) == ()
    assert await loop.pending() == ()
    (parent_end,) = of_type(parent, RUN_END)
    assert parent_end.payload["reason"] == "cancelled"


def test_a_stop_for_a_child_whose_brief_was_used_up_is_used_up_too() -> None:
    asyncio.run(_a_stop_for_a_child_whose_brief_was_used_up_is_used_up_too())


async def _a_stop_for_a_child_whose_brief_was_used_up_is_used_up_too() -> None:
    # The tools could not be built and the brief was used up, the process
    # died before the call's result, and a stop came for the parent.
    async def hook(at: int, moment: When, name: str) -> None:
        del at
        if (moment, name) == ("after", "inbox.mark_routed") and (
            "inbox.session_of" in counter.names
        ):
            raise Killed

    counter = Counter(hook)
    loop = parent_loop()
    await _killed_by(loop, Children(refuse=True), counter)
    accepted = await loop.inbox.accept(stop("stop1"))
    assert not isinstance(accepted, Failure)
    await _to_the_end(deps_with(loop, Children()))
    parent = await loop.events(SESSION)
    assert await loop.events(_child_of(parent)) == ()
    assert await loop.pending() == ()
    (parent_end,) = of_type(parent, RUN_END)
    assert parent_end.payload["reason"] == "cancelled"
