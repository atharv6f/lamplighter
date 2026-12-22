"""Every run ends with exactly one verdict, saved before its reply, whatever ends it."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

from lamplighter.adapters import ScriptedReply
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.harness_texts import CHECK_NOT_RUN
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    Event,
    EventLog,
    Failure,
    NewEvent,
    SessionInfo,
    SessionState,
    TextPart,
)
from tests.footer_kit import not_run_footed
from tests.loop_kit import in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound, stop
from tests.test_run_limits import run_away
from tests.test_run_rules import (
    DONE,
    EMPTY,
    QUESTION,
    USAGE,
    Ran,
    broken,
    calls,
    failing,
    note,
    run,
)
from tests.test_run_turn import FailingLog
from tests.waiting_clock import JumpingClock

REFUSED = ScriptedReply((), "refused", USAGE)


def verdicts(ran: Ran) -> list[Event]:
    return ran.of_type("check_verdict")


def one_verdict_before_the_reply(ran: Ran) -> Event:
    (verdict,) = verdicts(ran)
    (ready,) = ran.of_type("reply_ready")
    assert verdict.seq < ready.seq
    assert verdict.run_id == ready.run_id
    assert verdict.payload["check_id"] == CLAIMS
    assert verdict.payload["check_hash"] == CLAIMS_CHECK_HASH
    assert verdict.payload["attempt"] == 0
    return verdict


def not_run(ran: Ran, why: str) -> None:
    verdict = one_verdict_before_the_reply(ran)
    assert verdict.payload["outcome"] == "unknown"
    assert verdict.payload["evidence"] == [
        {
            "kind": "note",
            "text": f"{CHECK_NOT_RUN}: the run ended because {why}.",
            "ref": None,
        }
    ]
    text = ran.ready["text"]
    assert text.endswith(not_run_footed("", why))


def test_a_run_that_ends_done_is_checked_once_and_its_reply_carries_the_verdict() -> (
    None
):
    ran = run(calls(note("c1")), DONE)
    verdict = one_verdict_before_the_reply(ran)
    assert verdict.payload["outcome"] == "pass"
    assert ran.ready["text"] == "All done.\n\n[Check: pass, claims, necessary only.]"
    # The verdict comes right after the reply it judges.
    (reply,) = [e for e in ran.of_type("model_response") if e.seq == verdict.seq - 1]
    assert verdict.cause == reply.event_id


def test_a_limit_gives_an_unknown_verdict_that_says_the_check_did_not_run() -> None:
    not_run(run_away(max_steps=2), "it took as many steps as one run may")


def test_a_refused_reply_gives_an_unknown_verdict() -> None:
    not_run(run(REFUSED), "the model would not answer")


def test_two_empty_replies_give_an_unknown_verdict() -> None:
    not_run(run(EMPTY, EMPTY), "the model's answer was empty")


def test_a_failed_model_gives_an_unknown_verdict() -> None:
    not_run(run(failing("fatal")), "the model did not answer")


def test_a_repeated_call_gives_an_unknown_verdict() -> None:
    same = calls(broken("c1"))
    not_run(run(same, same, same, same), "the model kept making the same call")


def test_a_stop_gives_an_unknown_verdict() -> None:
    async def scenario() -> Ran:
        clock = JumpingClock()
        tools = note_tools(clock)
        model = ModelByRequest(in_order(DONE), clock)
        loop = in_memory(model, clock, tools)
        await loop.inbox.accept(inbound("n1", QUESTION))
        await loop.inbox.accept(stop("s1"))
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd), ended
        return Ran(ended, await loop.events(SESSION), model, tools, loop)

    ran = asyncio.run(scenario())
    assert ran.ended.reason == "cancelled"
    not_run(ran, "you stopped it")


def test_a_run_found_under_other_settings_gives_an_unknown_verdict() -> None:
    async def scenario() -> Ran:
        clock = JumpingClock()
        tools = note_tools(clock)
        model = ModelByRequest(in_order(calls(note("c1")), DONE), clock)
        loop = in_memory(model, clock, tools)
        inner = loop.log
        # The fourth append is the first reply. The run then waits under
        # its old settings.
        loop.log = FailingLog(inner, failing=4)
        await loop.inbox.accept(inbound("n1", QUESTION))
        old = replace(SPEC, config_id="d" * 64)
        assert isinstance(await run_turn(SESSION, old, loop.deps), Failure)
        loop.log = inner
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd), ended
        return Ran(ended, await loop.events(SESSION), model, tools, loop)

    ran = asyncio.run(scenario())
    assert ran.ended.reason == "failed"
    not_run(ran, "the settings in use changed while it ran")


def test_a_kill_after_the_verdict_carries_on_from_the_saved_verdict() -> None:
    async def scenario() -> Ran:
        clock = JumpingClock()
        tools = note_tools(clock)
        model = ModelByRequest(in_order(calls(note("c1")), DONE), clock)
        loop = in_memory(model, clock, tools)
        inner = loop.log
        await loop.inbox.accept(inbound("n1", QUESTION))
        # Let the run go as far as its verdict, then fail the append of
        # `reply_ready`, as a kill would.
        loop.log = FailingOnType(inner, "reply_ready")
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), Failure)
        loop.log = inner
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd), ended
        return Ran(ended, await loop.events(SESSION), model, tools, loop)

    ran = asyncio.run(scenario())
    assert ran.ended.reason == "done"
    assert one_verdict_before_the_reply(ran).payload["outcome"] == "pass"


def test_a_kill_before_the_verdict_is_saved_runs_the_check_again() -> None:
    async def scenario() -> Ran:
        clock = JumpingClock()
        tools = note_tools(clock)
        model = ModelByRequest(in_order(DONE), clock)
        loop = in_memory(model, clock, tools)
        inner = loop.log
        await loop.inbox.accept(inbound("n1", QUESTION))
        loop.log = FailingOnType(inner, "check_verdict")
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), Failure)
        loop.log = inner
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd), ended
        return Ran(ended, await loop.events(SESSION), model, tools, loop)

    ran = asyncio.run(scenario())
    assert one_verdict_before_the_reply(ran).payload["outcome"] == "pass"
    assert ran.model_calls == 1


def test_each_of_two_runs_in_a_session_has_its_own_verdict() -> None:
    async def scenario() -> list[Event]:
        clock = JumpingClock()
        model = ModelByRequest(
            in_order(DONE, ScriptedReply((TextPart("Again."),), "end", USAGE)), clock
        )
        loop = in_memory(model, clock, note_tools(clock))
        for name in ("n1", "n2"):
            await loop.inbox.accept(inbound(name, QUESTION))
            assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)
        return list(await loop.events(SESSION))

    events = asyncio.run(scenario())
    runs = [event.run_id for event in events if event.type == "run_started"]
    checked = [event.run_id for event in events if event.type == "check_verdict"]
    assert checked == runs and len(set(runs)) == 2


class FailingOnType:
    """A log whose first append holding an event of one type fails, writing nothing."""

    def __init__(self, inner: EventLog, kind: str) -> None:
        self.inner = inner
        self.kind = kind
        self.failed = False

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if not self.failed and any(event.type == self.kind for event in events):
            self.failed = True
            return Failure(
                kind="unavailable", effect="none", message="Lost.", source="test"
            )
        return await self.inner.append(session_id, events, expected_seq)

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        return await self.inner.read(session_id, after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        return await self.inner.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return await self.inner.tail(after_pos, limit)

    async def head(self) -> int | Failure:
        return await self.inner.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        return await self.inner.session_of_run(run_id)
