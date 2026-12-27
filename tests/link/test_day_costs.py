"""Each day's cost, calls with no price and runs, as the usage page counts them."""

import dataclasses
from zoneinfo import ZoneInfo

from lamplighter.core.link.day_costs import DayCosts
from lamplighter.ports import Event
from lamplighter.ports.owner_records import DayCost
from tests.run_history import History

UTC = ZoneInfo("UTC")
DAY = "2026-11-26"
DAY_BEFORE = "2026-11-25"


def asked(history: History, name: str) -> None:
    history.add("model_request", {"deadline_ms": 600_000, "model_name": name})


def replied(history: History, cost: int | None) -> None:
    history.add("model_response", {"cost_micro_dollars": cost})


def on(events: list[Event], day: str) -> list[Event]:
    return [dataclasses.replace(e, at=f"{day}T07:00:00.000Z") for e in events]


def test_a_day_sums_its_priced_calls_by_the_model_its_run_asked() -> None:
    history = History().start()
    asked(history, "local")
    replied(history, 0)
    asked(history, "frontier")
    replied(history, 700)
    replied(history, 300)
    costs = DayCosts([DAY], UTC)
    costs.add(on(history.events, DAY))
    assert costs.costs() == (
        DayCost(
            day=DAY,
            cost=1_000,
            unpriced_calls=0,
            runs=1,
            by_model={"local": 0, "frontier": 1_000},
        ),
    )


def test_a_call_with_no_price_is_counted_and_in_no_sum() -> None:
    history = History().start()
    asked(history, "local")
    replied(history, None)
    costs = DayCosts([DAY], UTC)
    costs.add(on(history.events, DAY))
    (day,) = costs.costs()
    assert (day.cost, day.unpriced_calls, day.by_model) == (0, 1, {})


def test_a_shadow_trial_s_run_is_not_counted() -> None:
    history = History().start(trigger="shadow")
    costs = DayCosts([DAY], UTC)
    costs.add(on(history.events, DAY))
    assert costs.costs()[0].runs == 0


def test_spend_noted_outside_a_run_is_in_the_day_s_sum_and_runs() -> None:
    history = History()
    history.add("spend_noted", {"micro_dollars": 250, "runs": 2, "by": "memory_test"})
    history.add("spend_noted", {"micro_dollars": None, "runs": 1, "by": "memory_test"})
    costs = DayCosts([DAY], UTC)
    costs.add(on(history.events, DAY))
    assert costs.costs() == (
        DayCost(day=DAY, cost=250, unpriced_calls=1, runs=3, by_model={}),
    )


def test_each_day_is_counted_apart_newest_first_and_others_left_out() -> None:
    today, before, older = History(), History(), History()
    for history in (today, before, older):
        history.start()
        asked(history, "frontier")
        replied(history, 100)
    costs = DayCosts([DAY_BEFORE, DAY], UTC)
    costs.add(on(today.events, DAY))
    costs.add(on(before.events, DAY_BEFORE))
    costs.add(on(older.events, "2026-11-24"))
    assert [(day.day, day.cost, day.runs) for day in costs.costs()] == [
        (DAY, 100, 1),
        (DAY_BEFORE, 100, 1),
    ]


def test_the_day_is_the_one_in_the_zone() -> None:
    # 23:30 on the 25th in UTC is already the 26th in Tokyo.
    history = History().start()
    late = [
        dataclasses.replace(e, at=f"{DAY_BEFORE}T23:30:00.000Z") for e in history.events
    ]
    costs = DayCosts([DAY], ZoneInfo("Asia/Tokyo"))
    costs.add(late)
    assert costs.costs()[0].runs == 1


def test_a_deleted_chat_s_cost_stays_in_its_days_unless_it_was_brought_back() -> None:
    history = History()
    # 07:30 on the day, with the chat's name nowhere.
    row = {
        "at": 1_795_678_200_000,
        "model": "frontier",
        "label": "Opus",
        "micro_dollars": 300,
        "unpriced": 1,
        "runs": 2,
        "ms": 0,
    }
    for session in ("sess-a", "sess-b"):
        gone = {"session": session, "events": 3, "spent": [row]}
        history.add("session_deleted", gone)
    history.add("session_brought_back", {"session": "sess-a"})
    costs = DayCosts([DAY], UTC)
    costs.add(on(history.events, DAY))
    assert costs.costs() == (
        DayCost(
            day=DAY,
            cost=300,
            unpriced_calls=1,
            runs=2,
            by_model={"frontier": 300},
        ),
    )
