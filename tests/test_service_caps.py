"""The daily caps on the loop: read before every model call, from every session."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

from lamplighter.adapters import ScriptedReply
from lamplighter.core import Held, TurnEnd, day_caps, run_turn
from lamplighter.core.day_tally import DailyCaps
from lamplighter.ports import (
    Failure,
    ModelRequest,
    TextPart,
    ToolCallPart,
    Usage,
)
from tests.footer_kit import not_run_footed
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import JumpingClock

OTHER = "sess-b"
# 100 input tokens at $4 and 500 output tokens at $20 per million: 10,400
# millionths of a dollar a call, so the second call takes a day to 20,800.
USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=500)
TWO_CENTS = 0.02
CURRENT_TIME = ToolCallPart(id="call_1", name="current_time", arguments={})
WAIT = ToolCallPart(id="call_2", name="wait", arguments={"seconds": 1})
ANSWER = "It is 07:35 UTC."
SPEND_NOTICE = (
    "Today's spend has reached the cap of $0.02 set in lamplighter.toml, so the run"
    " stopped before its next model call. It resets at 00:00 UTC."
)
RUNS_NOTICE = (
    "Today's runs have reached the cap of 1 set in lamplighter.toml, so this run"
    " did not start. It resets at 00:00 UTC."
)


def capped_notice(text: str) -> str:
    """A cap's notice as it is sent: under it, the verdict of a check not run."""
    return not_run_footed(text, "the day's cap on use was reached")


def two_tools_then_answer(request: ModelRequest) -> ScriptedReply:
    match assistant_turns(request):
        case 0:
            return ScriptedReply((CURRENT_TIME,), "tool_calls", USAGE)
        case 1:
            return ScriptedReply((WAIT,), "tool_calls", USAGE)
        case _:
            return ScriptedReply((TextPart(text=ANSWER),), "end", USAGE)


def answer_at_once(request: ModelRequest) -> ScriptedReply:
    del request
    return ScriptedReply((TextPart(text=ANSWER),), "end", USAGE)


class Capped:
    """The loop's ports in memory, with the daily caps read from its own log."""

    def __init__(self, model: ModelByRequest, dollars: float, runs: int) -> None:
        self.clock = JumpingClock()
        self.model = model
        self.loop: Loop = in_memory(model, self.clock)
        caps = DailyCaps(
            self.loop.log,
            self.clock,
            Held(day_caps(dollars, runs)),
            lambda: ZoneInfo("UTC"),
        )
        self.deps = replace(self.loop.deps, daily_cap=caps)

    async def turn(self, native_id: str, session: str) -> TurnEnd:
        accepted = await self.loop.inbox.accept(
            inbound(native_id, "What time is it?", session)
        )
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(session, SPEC, self.deps)
        assert isinstance(ended, TurnEnd), ended
        return ended

    async def told(self, session: str) -> list[str]:
        return [row.text for row in await self.loop.due() if row.session_id == session]

    async def run_end(self, session: str) -> dict[str, object]:
        ends = [e for e in await self.loop.events(session) if e.type == "run_end"]
        return dict(ends[-1].payload)


def test_a_run_that_reaches_the_spend_cap_part_way_ends_at_its_next_call() -> None:
    async def scene() -> None:
        capped = Capped(ModelByRequest(two_tools_then_answer), TWO_CENTS, 100)
        ended = await capped.turn("m1", SESSION)
        assert ended.reason == "limit"
        assert await capped.run_end(SESSION) == {
            "reason": "limit",
            "detail": "daily_cap",
            "second_look": [],
        }
        # The cap was read again before the third call, which never came.
        assert len(capped.model.requests) == 2
        assert await capped.told(SESSION) == [capped_notice(SPEND_NOTICE)]

    asyncio.run(scene())


def test_the_spend_of_another_session_counts_and_the_message_is_saved() -> None:
    async def scene() -> None:
        capped = Capped(ModelByRequest(two_tools_then_answer), 0.03, 100)
        first = await capped.turn("m1", SESSION)
        assert first.reason == "done"
        assert len(capped.model.requests) == 3
        second = await capped.turn("m2", OTHER)
        assert second.reason == "limit"
        assert len(capped.model.requests) == 3
        types = [e.type for e in await capped.loop.events(OTHER)]
        assert "user_message" in types
        notice = SPEND_NOTICE.replace("$0.02", "$0.03")
        assert await capped.told(OTHER) == [capped_notice(notice)]
        assert await capped.loop.pending() == ()

    asyncio.run(scene())


def test_the_run_that_is_one_too_many_today_does_not_start() -> None:
    async def scene() -> None:
        capped = Capped(ModelByRequest(answer_at_once), TWO_CENTS, 1)
        assert (await capped.turn("m1", SESSION)).reason == "done"
        assert (await capped.turn("m2", OTHER)).reason == "limit"
        assert await capped.run_end(OTHER) == {
            "reason": "limit",
            "detail": "daily_cap",
            "second_look": [],
        }
        assert len(capped.model.requests) == 1
        assert await capped.told(OTHER) == [capped_notice(RUNS_NOTICE)]

    asyncio.run(scene())


def test_the_count_of_runs_starts_again_on_the_next_utc_day() -> None:
    async def scene() -> None:
        capped = Capped(ModelByRequest(answer_at_once), TWO_CENTS, 1)
        assert (await capped.turn("m1", SESSION)).reason == "done"
        assert (await capped.turn("m2", OTHER)).reason == "limit"
        # 07:35 UTC on one day to 07:35 UTC on the next.
        await capped.clock.step_wall(timedelta(days=1).total_seconds())
        assert (await capped.turn("m3", OTHER)).reason == "done"
        assert len(capped.model.requests) == 2

    asyncio.run(scene())


def test_a_failure_reading_the_caps_ends_the_call_with_nothing_spent() -> None:
    async def scene() -> None:
        failure = Failure(
            kind="unavailable", effect="none", message="made up", source="test"
        )

        async def failing() -> Failure:
            return failure

        model = ModelByRequest(answer_at_once)
        loop = in_memory(model)
        accepted = await loop.inbox.accept(inbound("m1", "Hello.", SESSION))
        assert not isinstance(accepted, Failure), accepted
        got = await run_turn(SESSION, SPEC, replace(loop.deps, daily_cap=failing))
        assert got == failure
        assert model.requests == []
        assert await loop.events(SESSION) == ()

    asyncio.run(scene())
