"""A rehearsal's brief, the tools it lists, and how a rehearsal stands from two logs."""

import asyncio
import dataclasses

from lamplighter.adapters import ScriptedReply
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.memory_tools import memory_entries
from lamplighter.core.rehearsals import (
    rehearsal_of,
    rehearsal_tools,
    rehearsed_key,
    shadow_inbound,
)
from lamplighter.core.routing import use_up_unstarted
from lamplighter.core.shadow_report import RunEnd
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    SHADOW_CHANNEL,
    Event,
    Failure,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolEntry,
    ToolSpec,
    shadow_session_id,
)
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.question_kit import USAGE
from tests.run_history import SESSION, History, call
from tests.test_job_runs import row_of
from tests.test_memory_snapshot import MEMORY, ON
from tests.waiting_clock import JumpingClock

CANDIDATE = "b" * 64
SHADOW = dataclasses.replace(ON, kind="shadow")


def test_a_rehearsal_s_brief_is_the_job_s_own_on_the_shadow_channel() -> None:
    row = row_of()
    brief = shadow_inbound(row, CANDIDATE)
    job = job_inbound(row, None)
    assert (brief.channel, brief.native_id) == (SHADOW_CHANNEL, row.key)
    assert brief.conversation == shadow_session_id(CANDIDATE, row.key)
    assert brief.conversation != job.conversation
    assert (
        dataclasses.replace(brief, channel=job.channel, conversation=job.conversation)
        == job
    )


def test_another_candidate_rehearses_the_same_occurrence_in_another_session() -> None:
    row = row_of()
    other = shadow_inbound(row, "c" * 64)
    assert other.conversation != shadow_inbound(row, CANDIDATE).conversation


def test_a_rehearsal_s_brief_saves_its_occurrence_and_job_and_a_job_s_does_not() -> (
    None
):
    row = row_of()
    rehearsal = user_message_payload(shadow_inbound(row, CANDIDATE))
    assert (rehearsal["occurrence"], rehearsal["job_id"]) == (row.key, "morning-notes")
    job = user_message_payload(job_inbound(row, None))
    assert "occurrence" not in job
    assert job["job_id"] == "morning-notes"


def said(payload: object) -> tuple[Event, ...]:
    """A session's log whose first message saves `payload`."""
    history = History()
    history.start()
    at = next(i for i, e in enumerate(history.events) if e.type == "user_message")
    history.events[at] = dataclasses.replace(history.events[at], payload=payload)  # type: ignore[arg-type]
    history.said("A later made-up message.", "n2")
    return tuple(history.events)


def test_the_occurrence_a_session_rehearses_is_read_from_its_first_message() -> None:
    row = row_of()
    rehearsal = user_message_payload(shadow_inbound(row, CANDIDATE))
    assert rehearsed_key(said(rehearsal)) == row.key
    assert rehearsed_key(said(user_message_payload(job_inbound(row, None)))) is None
    assert rehearsed_key(()) is None


def entry(name: str, standing: bool = False) -> ToolEntry:
    spec = ToolSpec(name, f"A made-up tool, {name}.", {"type": "object"})
    return ToolEntry(spec, "read", 1_000, False, False, False, False, standing=standing)


def test_a_rehearsal_lists_no_tool_that_writes_your_store() -> None:
    listed = (
        entry("note"),
        entry("propose_job", standing=True),
        *memory_entries(MEMORY),
    )
    names = [found.spec.name for found in rehearsal_tools(listed)]
    assert names == ["note", "recall"]


class Recorder:
    """A model that calls `remember`, then answers, and keeps each request."""

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def choose(self, request: ModelRequest) -> ScriptedReply:
        self.requests.append(request)
        if len(self.requests) == 1:
            remember = ToolCallPart(
                id="c1", name="remember", arguments={"text": "Sam likes tea."}
            )
            return ScriptedReply((remember,), "tool_calls", USAGE)
        return ScriptedReply((TextPart(text="Done."),), "end", USAGE)


def test_a_rehearsal_s_call_to_remember_is_a_call_to_a_tool_not_listed() -> None:
    recorder = Recorder()

    async def scene() -> tuple[Event, ...]:
        loop = in_memory(ModelByRequest(recorder.choose), JumpingClock())
        await loop.inbox.accept(shadow_inbound(row_of(), CANDIDATE))
        session = shadow_session_id(CANDIDATE, row_of().key)
        ended = await run_turn(session, SHADOW, loop.deps)
        assert isinstance(ended, TurnEnd), ended
        stored = await loop.memory.items()
        assert not isinstance(stored, Failure)
        assert stored.items == ()
        return await loop.events(session)

    events = asyncio.run(scene())
    offered = [spec.name for spec in recorder.requests[0].tools]
    assert "recall" in offered
    assert "remember" not in offered and "forget" not in offered
    results = [e.payload for e in events if e.type == "tool_result"]
    assert [result["harness"] for result in results] == ["unknown_tool"]


def test_a_run_that_is_not_a_rehearsal_lists_memory_s_tools() -> None:
    recorder = Recorder()

    async def scene() -> None:
        loop = in_memory(ModelByRequest(recorder.choose), JumpingClock())
        await loop.inbox.accept(shadow_inbound(row_of(), CANDIDATE))
        session = shadow_session_id(CANDIDATE, row_of().key)
        assert isinstance(await run_turn(session, ON, loop.deps), TurnEnd)

    asyncio.run(scene())
    offered = {spec.name for spec in recorder.requests[0].tools}
    assert {"remember", "recall", "forget"} <= offered


# How a rehearsal stands.


def ended(
    reason: str = "done",
    detail: str = "",
    cost: int = 400,
    harness: str | None = None,
    reply_failed: bool = False,
) -> tuple[Event, ...]:
    history = History()
    history.start()
    history.request()
    made = call("c1")
    history.reply(made, reason="tool_calls")
    history.events[-1] = _costed(history.events[-1], cost)
    if reply_failed:
        history.events[-1] = dataclasses.replace(
            history.events[-1],
            payload={
                **history.events[-1].payload,
                "end": {"kind": "error", "failure": {"kind": "transient"}},
            },
        )
    history.result(made, text="Made-up result.", harness=harness)
    history.end(reason, detail)
    return tuple(history.events)


def _costed(event: Event, cost: int) -> Event:
    return dataclasses.replace(
        event, payload={**event.payload, "cost_micro_dollars": cost}
    )


def test_each_side_s_end_is_its_last_run_s_with_the_cost_of_every_run() -> None:
    real = ended(cost=500)
    second = History(SESSION)
    second.events.extend(real)
    second.start(native_id="m2", run_id="run-2")
    second.request()
    second.reply(TextPart(text="Again."))
    second.events[-1] = _costed(second.events[-1], 300)
    second.end("limit", "steps")
    found = rehearsal_of("shadow-a", "real-a", ended(cost=400), tuple(second.events))
    assert found.shadow == RunEnd("done", "", 400, denied=False)
    assert found.real == RunEnd("limit", "steps", 800, denied=False)
    assert (found.shadow_session, found.real_session) == ("shadow-a", "real-a")
    assert found.replied


def test_a_summary_s_cost_is_part_of_a_side_s_cost() -> None:
    history = History()
    history.start()
    history.request()
    history.reply(TextPart(text="Done."))
    history.events[-1] = _costed(history.events[-1], 400)
    history.summarized(2, cost=150)
    history.end("done", "")
    found = rehearsal_of("s", "r", tuple(history.events), ())
    assert found.shadow is not None and found.shadow.micro_dollars == 550


def test_an_open_or_unstarted_side_has_no_end_yet() -> None:
    history = History()
    history.start()
    found = rehearsal_of("shadow-a", "real-a", tuple(history.events), ())
    assert (found.shadow, found.real, found.replied) == (None, None, False)
    # A second run open after one that ended: the side has no end yet.
    again = History(SESSION)
    again.events.extend(ended())
    again.start(native_id="m2", run_id="run-2")
    found = rehearsal_of("shadow-a", "real-a", ended(), tuple(again.events))
    assert (found.shadow is not None, found.real) == (True, None)


def test_only_a_reply_that_did_not_fail_counts_as_one() -> None:
    found = rehearsal_of("s", "r", ended(reply_failed=True), ended())
    assert not found.replied


def test_the_skipped_actions_are_counted_and_a_wall_is_noted() -> None:
    found = rehearsal_of("s", "r", ended(harness="shadow_skipped"), ended())
    assert (found.skipped, found.shadow is not None) == (1, True)
    assert found.shadow is not None and not found.shadow.denied
    history = list(ended())
    at_wall = next(i for i, e in enumerate(history) if e.type == "tool_result")
    # A read you said yes to under a wall's rule did not meet the wall.
    for rule, decision, denied in (
        ("protected_path", "deny", True),
        ("private_outward", "deny", True),
        ("x", "deny", False),
        ("protected_path", "allow", False),
    ):
        history[at_wall] = dataclasses.replace(
            history[at_wall],
            payload={
                **history[at_wall].payload,
                "decision": decision,
                "rule_id": rule,
            },
        )
        found = rehearsal_of("s", "r", tuple(history), ended())
        assert found.shadow is not None and found.shadow.denied is denied


def test_a_brief_left_with_no_run_is_used_up_and_never_taken_again() -> None:
    async def scene() -> tuple[tuple[Event, ...], int]:
        loop = in_memory(ModelByRequest(Recorder().choose), JumpingClock())
        await loop.inbox.accept(shadow_inbound(row_of(), CANDIDATE))
        # Another candidate's brief, of another session, is left as it is.
        other = dataclasses.replace(row_of(), key="morning-notes@2026-11-27T07:30:00Z")
        await loop.inbox.accept(shadow_inbound(other, "c" * 64))
        session = shadow_session_id(CANDIDATE, row_of().key)
        assert await use_up_unstarted(session, loop.deps) is None
        # A second time finds nothing to use up.
        assert await use_up_unstarted(session, loop.deps) is None
        pending = await loop.inbox.pending()
        assert not isinstance(pending, Failure)
        return await loop.events(session), len(pending)

    events, pending = asyncio.run(scene())
    assert [event.type for event in events] == ["session_started"]
    assert events[0].payload["channel"] == SHADOW_CHANNEL
    assert pending == 1
