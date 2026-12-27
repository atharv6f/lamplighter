"""The day's tally of model costs and started runs, and the caps it reaches."""

import asyncio
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import Held
from lamplighter.core.day_tally import (
    NONE_REACHED,
    CapsReached,
    DailyCaps,
    DayCaps,
    DayCount,
    DayTally,
    next_midnight,
    no_room_for_a_run,
)
from lamplighter.core.event_types import (
    COMPACTION,
    MODEL_RESPONSE,
    SESSION_BROUGHT_BACK,
    SESSION_DELETED,
    SPEND_NOTED,
)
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

UTC_ZONE = ZoneInfo("UTC")
DAY = "2026-11-26"
DAY_BEFORE = "2026-11-25"
DAY_AFTER = "2026-11-27"
# A cap of three cents and one of two runs.
CAP = 30_000
RUNS = 2
CAPS = DayCaps(CAP, RUNS)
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
    assert DayTally(UTC_ZONE).reached(DAY, CAPS) == NONE_REACHED


def test_the_spend_reaches_the_cap_at_the_cap_and_not_below() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, 10_000), reply(DAY, 19_999)])
    assert tally.reached(DAY, CAPS) == HALF
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, CAPS) == SPENT


def test_half_the_spend_is_reached_at_half_and_not_below() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, CAP // 2 - 1)])
    assert tally.reached(DAY, CAPS) == NONE_REACHED
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, CAPS) == HALF


def test_half_of_an_odd_cap_is_not_rounded_down() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, 2)])
    assert not tally.reached(DAY, DayCaps(5, RUNS)).half_spent
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, DayCaps(5, RUNS)).half_spent


@pytest.mark.parametrize("trigger", ["shadow", "comment"])
def test_a_rehearsal_s_or_a_comment_s_run_is_not_counted_but_its_spend_is(
    trigger: str,
) -> None:
    tally = DayTally(UTC_ZONE)
    shadow = event(RUN_STARTED, f"{DAY}T07:00:00.000Z", {"trigger": trigger})
    tally.add([started(DAY), started(DAY), shadow, shadow, reply(DAY, 7)])
    assert tally.used(DAY) == DayCount(DAY, 7, RUNS, 0, "UTC")
    assert tally.reached(DAY, CAPS) == NONE_REACHED


def test_a_compaction_summary_is_paid_for_like_a_reply() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, CAP - 1)])
    summary = event(COMPACTION, f"{DAY}T07:00:00.000Z", {"cost_micro_dollars": 1})
    tally.add([summary])
    assert tally.used(DAY) == DayCount(DAY, CAP, 0, 0, "UTC")
    assert tally.reached(DAY, CAPS) == SPENT


def test_the_runs_cap_is_reached_by_the_run_that_is_one_too_many() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([started(DAY), started(DAY)])
    assert tally.reached(DAY, CAPS) == NONE_REACHED
    tally.add([started(DAY)])
    assert tally.reached(DAY, CAPS) == CapsReached(
        micro_dollars=None, runs=RUNS, half_spent=False
    )


def test_a_reply_with_no_whole_cost_adds_nothing() -> None:
    tally = DayTally(UTC_ZONE)
    # A model with no prices saves no cost. A bool is not a count of money.
    tally.add([reply(DAY, None), reply(DAY, True), reply(DAY, 1.5)])
    tally.add([event(MODEL_RESPONSE, f"{DAY}T07:00:00.000Z")])
    tally.add([reply(DAY, CAP // 2 - 1)])
    assert tally.reached(DAY, CAPS) == NONE_REACHED


def test_a_newer_day_starts_the_count_again() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, CAP), started(DAY), started(DAY), started(DAY)])
    tally.add([reply(DAY_AFTER, 5)])
    assert tally.reached(DAY_AFTER, CAPS) == NONE_REACHED
    tally.add([reply(DAY_AFTER, CAP)])
    assert tally.reached(DAY_AFTER, CAPS).micro_dollars == CAP


def test_an_event_of_an_older_day_is_left_out() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, 5)])
    tally.add([reply(DAY_BEFORE, CAP), started(DAY_BEFORE), started(DAY_BEFORE)])
    tally.add([started(DAY_BEFORE)])
    assert tally.reached(DAY, CAPS) == NONE_REACHED


def test_a_day_with_no_events_yet_has_spent_nothing() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, CAP), started(DAY), started(DAY), started(DAY)])
    assert tally.reached(DAY_AFTER, CAPS) == NONE_REACHED


def spent_outside(day: str, payload: JsonObject) -> Event:
    return event(SPEND_NOTED, f"{day}T07:00:00.000Z", payload)


def test_spend_outside_a_run_counts_its_cost_and_its_runs() -> None:
    tally = DayTally(UTC_ZONE)
    noted: JsonObject = {"micro_dollars": 29_999, "runs": 3, "by": "memory_test"}
    tally.add([spent_outside(DAY, noted)])
    assert tally.used(DAY) == DayCount(DAY, 29_999, 3, 0, "UTC")
    reached = tally.reached(DAY, CAPS)
    assert (reached.micro_dollars, reached.runs) == (None, RUNS)
    tally.add([reply(DAY, 1)])
    assert tally.reached(DAY, CAPS).micro_dollars == CAP


def test_spend_outside_a_run_with_no_price_is_counted_as_unpriced() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([spent_outside(DAY, {"micro_dollars": None, "runs": 1, "by": "x"})])
    assert tally.used(DAY) == DayCount(DAY, 0, 1, 1, "UTC")


def test_spend_outside_a_run_of_another_day_is_not_today_s() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([spent_outside(DAY, {"micro_dollars": 5, "runs": 1, "by": "x"})])
    assert tally.used(DAY_AFTER) == DayCount(DAY_AFTER, 0, 0, 0, "UTC")


def test_a_run_has_no_room_where_a_cap_would_end_it_at_once() -> None:
    def full(spent: int, runs: int, free: bool = False) -> bool:
        used = DayCount(DAY, spent, runs, 0, "UTC")
        return no_room_for_a_run(used, CAPS, free)

    assert not full(CAP - 1, RUNS - 1)
    assert full(CAP, 0) and full(0, RUNS)
    # A model on this Mac costs nothing, and its run still counts as one.
    assert not full(CAP, 0, free=True) and full(0, RUNS, free=True)
    assert not no_room_for_a_run(DayCount(DAY, CAP, 9, 0, "UTC"), DayCaps(), False)


def test_with_no_caps_nothing_is_ever_reached() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, 10**12), *[started(DAY)] * 500])
    assert tally.reached(DAY, DayCaps()) == NONE_REACHED


def test_a_cap_on_one_alone_leaves_the_other_open() -> None:
    tally = DayTally(UTC_ZONE)
    tally.add([reply(DAY, CAP), *[started(DAY)] * (RUNS + 1)])
    assert tally.reached(DAY, DayCaps(micro_dollars=CAP)) == SPENT
    assert tally.reached(DAY, DayCaps(runs=RUNS)) == CapsReached(
        micro_dollars=None, runs=RUNS, half_spent=False
    )


def test_a_cap_put_in_the_holder_is_taken_up_at_the_next_call() -> None:
    async def scene() -> None:
        clock = FakeClock()
        log = InMemoryEventLog({}, 200_000)
        held = Held(CAPS)
        caps = DailyCaps(log, clock, held, lambda: UTC_ZONE)
        await save(log, clock, 3, 10_000)
        assert await caps() == SPENT
        held.put(DayCaps(60_000, RUNS))
        assert await caps() == HALF
        assert caps.caps == DayCaps(60_000, RUNS)

    asyncio.run(scene())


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
        caps = DailyCaps(log, clock, Held(CAPS), lambda: UTC_ZONE)
        assert await caps() == NONE_REACHED
        # More than one page of the log's tail, so the tally reads on.
        await save(log, clock, 2_999, 10)
        assert await caps() == HALF
        await save(log, clock, 1, 10)
        assert await caps() == SPENT
        assert await caps.used() == DayCount(DAY, CAP, 0, 0, "UTC")
        assert caps.caps == CAPS
        # The UTC day turns over with nothing new saved.
        clock.wall += timedelta(days=1)
        assert await caps() == NONE_REACHED
        assert await caps.used() == DayCount(DAY_AFTER, 0, 0, 0, "UTC")

    asyncio.run(scene())


class FailingTail(InMemoryEventLog):
    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return Failure(
            kind="unavailable", effect="none", message="made up", source="test"
        )


def test_a_failure_of_the_log_is_returned() -> None:
    async def scene() -> None:
        caps = DailyCaps(
            FailingTail({}, 200_000),
            FakeClock(),
            Held(CAPS),
            lambda: UTC_ZONE,
        )
        reached = await caps()
        assert isinstance(reached, Failure)
        assert reached.message == "made up"
        assert isinstance(await caps.used(), Failure)

    asyncio.run(scene())


def test_a_model_call_with_no_price_is_counted_apart_and_costs_nothing() -> None:
    tally = DayTally(UTC_ZONE)
    compaction = event(COMPACTION, f"{DAY}T07:00:00.000Z")
    tally.add([reply(DAY, 5), event(MODEL_RESPONSE, f"{DAY}T07:00:00.000Z")])
    tally.add([compaction, reply(DAY, 0)])
    assert tally.used(DAY) == DayCount(
        DAY, micro_dollars=5, runs=0, unpriced=2, zone="UTC"
    )
    # A new day counts again from none.
    tally.add([reply(DAY_AFTER, 1)])
    assert tally.used(DAY_AFTER) == DayCount(
        DAY_AFTER, micro_dollars=1, runs=0, unpriced=0, zone="UTC"
    )


KOLKATA = ZoneInfo("Asia/Kolkata")
LOS_ANGELES = ZoneInfo("America/Los_Angeles")


def test_an_event_counts_on_its_date_in_the_zone() -> None:
    # 20:00 UTC on the day before is 01:30 the next morning in Kolkata.
    tally = DayTally(KOLKATA)
    late = event(
        MODEL_RESPONSE, f"{DAY_BEFORE}T20:00:00.000Z", {"cost_micro_dollars": 7}
    )
    tally.add([late])
    assert tally.used(DAY) == DayCount(DAY, 7, 0, 0, "Asia/Kolkata")
    assert tally.used(DAY_BEFORE) == DayCount(DAY_BEFORE, 0, 0, 0, "Asia/Kolkata")


def test_a_day_that_turns_in_another_zone_is_counted_again_from_the_log() -> None:
    async def scene() -> None:
        # The clock reads 07:35 UTC on the 26th, still 23:35 on the 25th
        # in Los Angeles. One reply is from 09:00 UTC on the 25th, early
        # on the 25th in Los Angeles; the other is from now.
        clock = FakeClock()
        log = InMemoryEventLog({}, 200_000)
        zone = [UTC_ZONE]
        caps = DailyCaps(log, clock, Held(CAPS), lambda: zone[0])
        earlier = f"{DAY_BEFORE}T09:00:00.000Z"
        now = utc_text(clock.now())
        batch = [
            NewEvent(MODEL_RESPONSE, 1, {"cost_micro_dollars": 10}, at=at)
            for at in (earlier, now)
        ]
        assert not isinstance(await log.append("sess-a", batch, 0), Failure)
        assert await caps.used() == DayCount(DAY, 10, 0, 0, "UTC")
        zone[0] = LOS_ANGELES
        assert await caps.used() == DayCount(
            DAY_BEFORE, 20, 0, 0, "America/Los_Angeles"
        )
        reached = await caps()
        assert not isinstance(reached, Failure)
        assert reached.zone == "America/Los_Angeles"
        # Back to UTC counts the UTC day again, with nothing reset.
        zone[0] = UTC_ZONE
        assert await caps.used() == DayCount(DAY, 10, 0, 0, "UTC")

    asyncio.run(scene())


def test_the_next_midnight_is_the_zone_s_own() -> None:
    assert next_midnight(DAY, UTC_ZONE) == f"{DAY_AFTER}T00:00:00.000Z"
    # Kolkata is five and a half hours ahead of UTC.
    assert next_midnight(DAY, KOLKATA) == f"{DAY}T18:30:00.000Z"


def test_a_midnight_the_clocks_jump_over_gives_the_first_minute_after_it() -> None:
    # Sao Paulo's clocks went from 00:00 to 01:00 on 4 November 2018, at
    # three hours behind UTC before the jump and two after it.
    sao_paulo = ZoneInfo("America/Sao_Paulo")
    assert next_midnight("2018-11-03", sao_paulo) == "2018-11-04T03:00:00.000Z"


def test_a_date_the_zone_skipped_whole_gives_the_next_one_it_has() -> None:
    # Samoa went from 29 to 31 December 2011, fourteen hours ahead of UTC.
    apia = ZoneInfo("Pacific/Apia")
    assert next_midnight("2011-12-29", apia) == "2011-12-30T10:00:00.000Z"


def deleted(session: str, at: str, *rows: tuple[int, int]) -> Event:
    """Say that a session was deleted, with what each quarter of an hour spent."""
    spent: list[JsonValue] = [
        {
            "at": quarter,
            "model": "m",
            "label": "M",
            "micro_dollars": cost,
            "unpriced": 1,
            "runs": 2,
            "ms": 0,
        }
        for quarter, cost in rows
    ]
    return event(SESSION_DELETED, at, {"session": session, "spent": spent})


# 07:30 on the day, and 23:45 on the day before it.
MORNING = 1_795_678_200_000
LATE_BEFORE = 1_795_650_300_000


def test_a_deleted_chat_s_spend_stays_in_its_day_and_is_never_counted_twice() -> None:
    gone = deleted("sess-a", f"{DAY}T09:00:00.000Z", (LATE_BEFORE, 900), (MORNING, 40))
    # As the running service counts it: the chat's own events came first.
    seen = DayTally(UTC_ZONE)
    seen.add([started(DAY), reply(DAY, 40), gone])
    # As the next start counts it, with the chat's events gone from the log.
    fresh = DayTally(UTC_ZONE)
    fresh.add([gone])
    assert seen.used(DAY) == fresh.used(DAY) == DayCount(DAY, 40, 2, 1, "UTC")


def test_a_chat_brought_back_counts_from_its_own_events_again() -> None:
    async def scene() -> None:
        clock = FakeClock()
        log = InMemoryEventLog({}, 200_000)
        caps = DailyCaps(log, clock, Held(CAPS), lambda: UTC_ZONE)
        await save(log, clock, 1, 10)
        gone = deleted("sess-a", utc_text(clock.now()), (MORNING, 7))
        back = {"session": "sess-a"}
        told = [
            NewEvent(SESSION_DELETED, 3, gone.payload, gone.at),
            NewEvent(SESSION_BROUGHT_BACK, 1, back, gone.at),
        ]
        assert not isinstance(await log.append("service", told[:1], 0), Failure)
        assert await caps.used() == DayCount(DAY, 7, 2, 1, "UTC")
        assert not isinstance(await log.append("service", told[1:], 1), Failure)
        assert await caps.used() == DayCount(DAY, 10, 0, 0, "UTC")

    asyncio.run(scene())
