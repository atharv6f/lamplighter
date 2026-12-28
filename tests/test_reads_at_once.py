"""Reads of one reply that wait on services together: when, and what is saved."""

import asyncio
import dataclasses
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import RunSpec, TurnEnd, Waiting, run_turn
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.harness_texts import without_repeat_warning
from lamplighter.core.limits import MOST_CALLS_OF_A_REPLY, MOST_READS_AT_ONCE
from lamplighter.core.next_move import (
    Hold,
    Move,
    RunCall,
    RunReads,
    next_move,
)
from lamplighter.core.policy import Rule
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import (
    Event,
    JsonObject,
    TextPart,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
    Usage,
    event_id_for,
)
from tests.loop_kit import Loop, in_memory, in_order, stop_now
from tests.model_by_request import ModelByRequest
from tests.question_kit import with_rules
from tests.run_history import AT, SESSION, SPEC, History, inbound
from tests.span_checks import log_spans, spans_wrong
from tests.waiting_clock import JumpingClock

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
DONE = ScriptedReply((TextPart(text="Done."),), "end", USAGE)
_ARGUMENTS: JsonObject = {
    "type": "object",
    "properties": {"seconds": {"type": "integer"}},
}


def _entry(name: str, action_class: Any = "read", beside: bool = True) -> ToolEntry:
    spec = ToolSpec(name, f"The {name} tool.", _ARGUMENTS)
    return ToolEntry(
        spec, action_class, 1_000, True, True, True, False, beside_others=beside
    )


ENTRIES: dict[str, ToolEntry] = {
    "mail": _entry("mail"),
    "repo": _entry("repo"),
    "folder": _entry("folder", beside=False),
    "save": _entry("save", "reversible_write", beside=False),
}


def ask(name: str, call_id: str, seconds: int = 1) -> ToolCallPart:
    return ToolCallPart(id=call_id, name=name, arguments={"seconds": seconds})


def viewed(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def move(
    *calls: ToolCallPart,
    history: History | None = None,
    entries: Mapping[str, ToolEntry] = ENTRIES,
    kept: bool = False,
) -> Move:
    """Give the next move of a run whose newest reply made these calls."""
    if history is None:
        history = History().start()
        history.step_with(*calls)
    return next_move(
        viewed(history), (), SPEC, entries, AT, NONE_REACHED, frozenset(), kept
    )


def ids(found: Move) -> list[str]:
    """Give the ids of the calls the move runs."""
    if isinstance(found, RunCall):
        return [found.call.call.id]
    assert isinstance(found, RunReads), found
    return [call.call.id for call in found.calls]


# Which calls run together.


def test_reads_of_one_reply_run_together_whichever_account_they_ask() -> None:
    found = move(ask("mail", "a"), ask("repo", "b"), ask("mail", "c"))
    assert isinstance(found, RunReads)
    assert ids(found) == ["a", "b", "c"]


def test_one_read_runs_as_any_other_call() -> None:
    assert isinstance(move(ask("mail", "a")), RunCall)


def test_no_more_than_the_most_run_together_and_the_rest_run_after() -> None:
    calls = [ask("mail", f"c{n}") for n in range(MOST_READS_AT_ONCE + 2)]
    history = History().start()
    history.step_with(*calls)
    first = move(history=history)
    assert ids(first) == [call.id for call in calls[:MOST_READS_AT_ONCE]]
    for call in calls[:MOST_READS_AT_ONCE]:
        history.ran(call)
    assert ids(move(history=history)) == [c.id for c in calls[MOST_READS_AT_ONCE:]]


def test_every_call_runs_alone_while_the_reply_has_a_change_left() -> None:
    calls = (ask("mail", "a"), ask("repo", "b"), ask("save", "c"))
    found = move(*calls)
    assert isinstance(found, RunCall)
    assert ids(found) == ["a"]


def test_a_read_that_may_not_run_beside_others_waits_for_those_before_it() -> None:
    calls = (ask("mail", "a"), ask("repo", "b"), ask("folder", "c"), ask("mail", "d"))
    assert ids(move(*calls)) == ["a", "b"]
    assert isinstance(move(ask("folder", "a"), ask("mail", "b")), RunCall)


def test_a_call_with_wrong_arguments_never_joins_the_reads_before_it() -> None:
    wrong = ToolCallPart(id="c", name="mail", arguments={"seconds": "soon"})
    assert ids(move(ask("mail", "a"), ask("mail", "b"), wrong)) == ["a", "b"]


def test_two_calls_of_one_id_never_run_together() -> None:
    assert ids(move(ask("mail", "a"), ask("repo", "b"), ask("mail", "a"))) == ["a", "b"]


def test_a_call_past_the_most_of_a_reply_never_joins() -> None:
    calls = [ask("mail", f"c{n}") for n in range(MOST_CALLS_OF_A_REPLY + 1)]
    history = History().start()
    history.step_with(*calls)
    for call in calls[: MOST_CALLS_OF_A_REPLY - 2]:
        history.ran(call)
    assert ids(move(history=history)) == ["c30", "c31"]


def test_a_read_cut_off_by_a_kill_runs_once_more_alone() -> None:
    calls = (ask("mail", "a"), ask("repo", "b"))
    history = History().start(config_id=SPEC.config_id)
    history.step_with(*calls)
    for call in calls:
        history.intent(call, "read")
    again = move(history=history)
    assert isinstance(again, RunCall)
    assert ids(again) == ["a"]


def test_no_read_leaves_this_mac_while_all_work_is_kept_here() -> None:
    assert isinstance(move(ask("mail", "a"), ask("repo", "b"), kept=True), Hold)
    # Nor does one join a read of this Mac's own, which may run.
    near = {**ENTRIES, "near": dataclasses.replace(ENTRIES["mail"], outward=False)}
    found = move(ask("near", "a"), ask("repo", "b"), entries=near, kept=True)
    assert isinstance(found, RunCall)


# What a run saves, and how long it takes.


class Services:
    """Made-up services, each read of which takes the seconds it is told."""

    def __init__(self, clock: JumpingClock, **changed: dict[str, Any]) -> None:
        self.clock = clock
        self.at_once = 0
        self.most_at_once = 0
        self.changed = changed

    def tools(self) -> ScriptedTools:
        return ScriptedTools(
            [
                ScriptedTool(
                    ENTRIES[name].spec,
                    self._answer,
                    **{
                        "outward": True,
                        "outside": True,
                        "beside_others": True,
                        **self.changed.get(name, {}),
                    },
                )
                for name in ("mail", "repo")
            ]
        )

    async def _answer(self, arguments: JsonObject) -> ToolResult:
        self.at_once += 1
        self.most_at_once = max(self.most_at_once, self.at_once)
        seconds = arguments["seconds"]
        assert isinstance(seconds, int)
        try:
            await self.clock.sleep(seconds)
        finally:
            self.at_once -= 1
        return ToolResult(f"After {seconds}.", is_error=False, effect="none")


def asks(*calls: ToolCallPart) -> ScriptedReply:
    return ScriptedReply(calls, "tool_calls", USAGE)


def played(
    *turns: ScriptedReply,
    services: Services | None = None,
    spec: RunSpec = SPEC,
    stop_after: float | None = None,
) -> tuple[object, tuple[Event, ...]]:
    """Run the chat, and give how its turn ended and what it saved."""
    made = services or Services(JumpingClock())

    async def run() -> tuple[object, tuple[Event, ...]]:
        model = ModelByRequest(in_order(*turns))
        loop = in_memory(model, made.clock, made.tools())
        await loop.inbox.accept(inbound("m1", "Look at both."))
        if stop_after is not None:
            stopping = asyncio.ensure_future(_stop_after(loop, stop_after))
            ended = await run_turn(SESSION, spec, loop.deps)
            await stopping
        else:
            ended = await run_turn(SESSION, spec, loop.deps)
        return ended, await loop.events(SESSION)

    return asyncio.run(run())


async def _stop_after(loop: Loop, seconds: float) -> None:
    await loop.clock.sleep(seconds)
    await stop_now(loop, "s1")


def tool_events(events: Sequence[Event]) -> list[Event]:
    return [e for e in events if e.type in ("tool_intent", "tool_result")]


def results(events: Sequence[Event]) -> list[Event]:
    return [e for e in events if e.type == "tool_result"]


THREE = asks(ask("mail", "a", 5), ask("repo", "b", 1), ask("mail", "c", 3))


def test_the_run_waits_as_long_as_the_slowest_read() -> None:
    services = Services(JumpingClock())
    _, events = played(THREE, DONE, services=services)
    assert services.most_at_once == 3
    assert services.clock.seconds == 5
    # The time limit counts the wait once, and each step keeps its own length.
    assert [e.duration_ms for e in results(events)] == [5_000, 1_000, 3_000]
    assert [e.payload["waited_ms"] for e in results(events)] == [5_000, 0, 0]
    before_the_end = [e for e in events if e.type not in ("reply_ready", "run_end")]
    model_ms = sum(e.duration_ms or 0 for e in events if e.type == "model_response")
    view = view_of(before_the_end)
    assert isinstance(view, RunView)
    assert view.used_ms == model_ms + 5_000


def test_every_read_is_saved_as_started_before_any_of_them_runs() -> None:
    _, events = played(THREE, DONE)
    saved = tool_events(events)
    assert [(e.type, e.payload["call_id"]) for e in saved] == [
        ("tool_intent", "a"),
        ("tool_intent", "b"),
        ("tool_intent", "c"),
        # In the order the model asked, not the order they ended in.
        ("tool_result", "a"),
        ("tool_result", "b"),
        ("tool_result", "c"),
    ]
    first = saved[0].seq
    assert [e.cause for e in results(events)] == [
        event_id_for(SESSION, first + place) for place in range(3)
    ]
    allowed = [e.payload["decision"] for e in saved if e.type == "tool_intent"]
    assert allowed == ["allow"] * 3


def test_each_step_of_the_trace_starts_together_and_ends_when_it_ended() -> None:
    _, events = played(THREE, DONE)
    assert spans_wrong(events) == []
    spans = [made.span for made in log_spans(events) if made.span.kind == "tool"]
    assert len({span.start_ms for span in spans}) == 1
    assert [span.duration_ms for span in spans] == [5_000, 1_000, 3_000]


def test_one_read_saves_no_shared_wait() -> None:
    _, events = played(asks(ask("mail", "a", 5)), DONE)
    (result,) = results(events)
    assert "waited_ms" not in result.payload


def test_a_stop_cuts_every_read_still_running_and_keeps_those_that_ended() -> None:
    ended, events = played(THREE, DONE, stop_after=2)
    assert isinstance(ended, TurnEnd) and ended.reason == "cancelled"
    kept = [e.payload.get("harness") for e in results(events)]
    assert kept == ["stopped", None, "stopped"]


def test_the_time_limit_cuts_every_read_still_running() -> None:
    limits = dataclasses.replace(SPEC, max_seconds=4)
    ended, events = played(THREE, DONE, spec=limits)
    assert isinstance(ended, TurnEnd) and ended.reason == "limit"
    cut = [e.payload.get("harness") for e in results(events)]
    assert cut == ["out_of_time", None, None]


def test_a_repeat_inside_one_reply_is_warned_of_as_it_is_one_by_one() -> None:
    same = asks(*(ask("mail", f"c{n}", 1) for n in range(3)))
    _, events = played(same, DONE)
    texts = [str(e.payload["text"]) for e in results(events)]
    assert [without_repeat_warning(text) != text for text in texts] == [
        False,
        False,
        True,
    ]


def test_a_tool_that_raises_ends_the_run_with_its_own_exception() -> None:
    clock = JumpingClock()
    services = Services(clock)

    async def broken(arguments: JsonObject) -> ToolResult:
        del arguments
        raise ZeroDivisionError

    healthy = services.tools()

    async def run() -> None:
        tools = ScriptedTools(
            [
                ScriptedTool(ENTRIES["mail"].spec, broken, beside_others=True),
                ScriptedTool(
                    ENTRIES["repo"].spec,
                    lambda arguments: healthy.call("repo", arguments),
                    beside_others=True,
                ),
            ]
        )
        model = ModelByRequest(in_order(asks(ask("mail", "a"), ask("repo", "b", 9))))
        loop = in_memory(model, clock, tools)
        await loop.inbox.accept(inbound("m1", "Look at both."))
        with pytest.raises(ZeroDivisionError):
            await run_turn(SESSION, SPEC, loop.deps)
        # The other read is not left running behind the run.
        assert services.at_once == 0

    asyncio.run(run())


# What the rules decide.


def test_a_read_the_rules_refuse_is_refused_and_the_others_run() -> None:
    spec = with_rules(Rule("deny_repo", "deny", tool="repo"))
    calls = asks(ask("mail", "a"), ask("mail", "b"), ask("repo", "c"), ask("mail", "d"))
    _, events = played(calls, DONE, spec=spec)
    assert [e.payload.get("harness") for e in results(events)] == [
        None,
        None,
        "denied",
        None,
    ]
    started = [
        e.payload["name"] for e in tool_events(events) if e.type != "tool_result"
    ]
    assert started == ["mail", "mail", "mail"]


def test_a_read_others_can_see_is_asked_about_after_one_from_outside() -> None:
    # Each tool here is seen by others. The first read brings in outside text,
    # so the second is asked about, as it is when they run one by one.
    services = Services(JumpingClock(), mail={"taints": True}, repo={"taints": True})
    ended, events = played(asks(ask("mail", "a"), ask("repo", "b")), services=services)
    assert isinstance(ended, Waiting)
    assert services.most_at_once == 1
    assert [e.payload["call_id"] for e in results(events)] == ["a"]
    (asked,) = [e for e in events if e.type == "approval_asked"]
    assert (asked.payload["call_id"], asked.payload["rule_id"]) == (
        "b",
        "tainted_outward",
    )


def test_a_read_you_are_asked_about_never_starts_before_your_yes() -> None:
    spec = with_rules(Rule("ask_repo", "ask", tool="repo"))
    ended, events = played(asks(ask("mail", "a"), ask("repo", "b")), spec=spec)
    assert isinstance(ended, Waiting)
    started = [e.payload["name"] for e in events if e.type == "tool_intent"]
    assert started == ["mail"]
