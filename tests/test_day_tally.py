"""The day's tally of model costs and started runs, and the caps it reaches."""

import asyncio
from datetime import timedelta

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core.day_tally import (
    NONE_REACHED,
    CapsReached,
    DailyCaps,
    DayCount,
    DayTally,
)
from lamplighter.core.event_types import COMPACTION, MODEL_RESPONSE
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    EventLog,
    Failure,
    JsonObject,
    JsonValue,
    NewEvent,
    utc_text,
)
from tests.fake_clock import FakeClock

DAY = "2026-11-26"
DAY_BEFORE = "2026-11-25"
DAY_AFTER = "2026-11-27"
# A cap of three cents and one of two runs.
CAP = 30_000
RUNS = 2
HALF = CapsReached(micro_dollars=None, runs=None, half_spent=True)
SPENT = CapsReached(micro_dollars=CAP, runs=None, half_spent=True)


def event(kind: str, at: str, payload: JsonObject | None = None, pos: int = 1) -> Event:
    return Event(
        session_id="sess-a",
        seq=pos,
        pos=pos,
        event_id=f"e{pos}",
        type=kind,
        v=1,
        payload=payload or {},
        at=at,
        run_id="r1",
        step=None,
        duration_ms=None,
        cause=None,
    )


def reply(day: str, cost: JsonValue) -> Event:
    return event(MODEL_RESPONSE, f"{day}T07:00:00.000Z", {"cost_micro_dollars": cost})


def started(day: str) -> Event:
    return event(RUN_STARTED, f"{day}T07:00:00.000Z")


def test_nothing_counted_reaches_nothing() -> None:
    assert DayTally().reached(DAY, CAP, RUNS) == NONE_REACHED


def test_the_spend_reaches_the_cap_at_the_cap_and_not_below() -> None:
    tally = DayTally()
    tally.add([reply(DAY, 10_000), reply(DAY, 19_999)])
    assert tally.reached(DAY, CAP, RUNS) == HALF
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, CAP, RUNS) == SPENT


def test_half_the_spend_is_reached_at_half_and_not_below() -> None:
    tally = DayTally()
    tally.add([reply(DAY, CAP // 2 - 1)])
    assert tally.reached(DAY, CAP, RUNS) == NONE_REACHED
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, CAP, RUNS) == HALF


def test_half_of_an_odd_cap_is_not_rounded_down() -> None:
    tally = DayTally()
    tally.add([reply(DAY, 2)])
    assert not tally.reached(DAY, 5, RUNS).half_spent
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, 5, RUNS).half_spent


def test_a_rehearsal_s_run_is_not_counted_but_its_spend_is() -> None:
    tally = DayTally()
    shadow = event(RUN_STARTED, f"{DAY}T07:00:00.000Z", {"trigger": "shadow"})
    tally.add([started(DAY), started(DAY), shadow, shadow, reply(DAY, 7)])
    assert tally.used(DAY) == DayCount(DAY, 7, RUNS, 0)
    assert tally.reached(DAY, CAP, RUNS) == NONE_REACHED


def test_a_compaction_summary_is_paid_for_like_a_reply() -> None:
    tally = DayTally()
    tally.add([reply(DAY, CAP - 1)])
    summary = event(COMPACTION, f"{DAY}T07:00:00.000Z", {"cost_micro_dollars": 1})
    tally.add([summary])
    assert tally.used(DAY) == DayCount(DAY, CAP, 0, 0)
    assert tally.reached(DAY, CAP, RUNS) == SPENT


def test_the_runs_cap_is_reached_by_the_run_that_is_one_too_many() -> None:
    tally = DayTally()
    tally.add([started(DAY), started(DAY)])
    assert tally.reached(DAY, CAP, RUNS) == NONE_REACHED
    tally.add([started(DAY)])
    assert tally.reached(DAY, CAP, RUNS) == CapsReached(
        micro_dollars=None, runs=RUNS, half_spent=False
    )


def test_a_reply_with_no_whole_cost_adds_nothing() -> None:
    tally = DayTally()
    # A model with no prices saves no cost. A bool is not a count of money.
    tally.add([reply(DAY, None), reply(DAY, True), reply(DAY, 1.5)])
    tally.add([event(MODEL_RESPONSE, f"{DAY}T07:00:00.000Z")])
    tally.add([reply(DAY, CAP // 2 - 1)])
    assert tally.reached(DAY, CAP, RUNS) == NONE_REACHED


def test_a_newer_day_starts_the_count_again() -> None:
    tally = DayTally()
    tally.add([reply(DAY, CAP), started(DAY), started(DAY), started(DAY)])
    tally.add([reply(DAY_AFTER, 5)])
    assert tally.reached(DAY_AFTER, CAP, RUNS) == NONE_REACHED
    tally.add([reply(DAY_AFTER, CAP)])
    assert tally.reached(DAY_AFTER, CAP, RUNS).micro_dollars == CAP


def test_an_event_of_an_older_day_is_left_out() -> None:
    tally = DayTally()
    tally.add([reply(DAY, 5)])
    tally.add([reply(DAY_BEFORE, CAP), started(DAY_BEFORE), started(DAY_BEFORE)])
    tally.add([started(DAY_BEFORE)])
    assert tally.reached(DAY, CAP, RUNS) == NONE_REACHED


def test_a_day_with_no_events_yet_has_spent_nothing() -> None:
    tally = DayTally()
    tally.add([reply(DAY, CAP), started(DAY), started(DAY), started(DAY)])
    assert tally.reached(DAY_AFTER, CAP, RUNS) == NONE_REACHED


async def save(log: EventLog, clock: FakeClock, count: int, cost: int) -> None:
    """Save `count` model replies of `cost` each, at the clock's time."""
    known = await log.read("sess-a", 0)
    assert not isinstance(known, Failure), known
    at = utc_text(clock.now())
    batch = [
        NewEvent(type=MODEL_RESPONSE, v=1, payload={"cost_micro_dollars": cost}, at=at)
    ] * count
    appended = await log.append("sess-a", batch, len(known))
    assert not isinstance(appended, Failure), appended


def test_the_caps_count_every_event_saved_since_the_last_call() -> None:
    async def scene() -> None:
        clock = FakeClock()
        log = InMemoryEventLog({}, 200_000)
        caps = DailyCaps(log, clock, daily_dollars=0.03, daily_runs=RUNS)
        assert await caps() == NONE_REACHED
        # More than one page of the log's tail, so the tally reads on.
        await save(log, clock, 2_999, 10)
        assert await caps() == HALF
        await save(log, clock, 1, 10)
        assert await caps() == SPENT
        assert await caps.used() == DayCount(DAY, CAP, 0, 0)
        assert caps.caps == (CAP, RUNS)
        # The UTC day turns over with nothing new saved.
        clock.wall += timedelta(days=1)
        assert await caps() == NONE_REACHED
        assert await caps.used() == DayCount(DAY_AFTER, 0, 0, 0)

    asyncio.run(scene())


class FailingTail(InMemoryEventLog):
    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="made up", source="test"
        )


def test_a_failure_of_the_log_is_returned() -> None:
    async def scene() -> None:
        caps = DailyCaps(FailingTail({}, 200_000), FakeClock(), 0.03, RUNS)
        reached = await caps()
        assert isinstance(reached, Failure)
        assert reached.message == "made up"
        assert isinstance(await caps.used(), Failure)

    asyncio.run(scene())


def test_a_model_call_with_no_price_is_counted_apart_and_costs_nothing() -> None:
    tally = DayTally()
    compaction = event(COMPACTION, f"{DAY}T07:00:00.000Z")
    tally.add([reply(DAY, 5), event(MODEL_RESPONSE, f"{DAY}T07:00:00.000Z")])
    tally.add([compaction, reply(DAY, 0)])
    assert tally.used(DAY) == DayCount(DAY, micro_dollars=5, runs=0, unpriced=2)
    # A new day counts again from none.
    tally.add([reply(DAY_AFTER, 1)])
    assert tally.used(DAY_AFTER) == DayCount(
        DAY_AFTER, micro_dollars=1, runs=0, unpriced=0
    )
