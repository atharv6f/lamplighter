"""What the loop has spent and used, read from made-up ledger rows."""

import dataclasses
from typing import Any

from lamplighter.core import (
    HeldOutUses,
    cost_per_valid_trial,
    held_out_counts,
    month_machine_seconds,
    month_spend,
    room,
    trials_not_run,
)
from lamplighter.ports import (
    LedgerRow,
    PlanRow,
    RolloutRow,
    RunSetRow,
    SplitName,
    StartRow,
)
from tests.ledger_kit import BASELINE_ID, TASK_SET, loose, plan, run_set, start
from tests.rollout_kit import candidate, proposal_refused

NOVEMBER = "2026-11"


def at(row: Any, when: str) -> Any:
    return dataclasses.replace(row, at=when)


def costing(row: RunSetRow, micro_dollars: int, when: str) -> RunSetRow:
    body = dataclasses.replace(row.body, totals={"micro_dollars": micro_dollars})
    return dataclasses.replace(row, body=body, at=when)


def planned(experiment: str, *tasks: str) -> PlanRow:
    row = plan(experiment, "held_out")
    return dataclasses.replace(row, body=dataclasses.replace(row.body, tasks=tasks))


def held_start(experiment: str, when: str = "2026-11-28T10:01:00.000000Z") -> StartRow:
    return at(start(experiment, split="held_out"), when)


def timed(row: RunSetRow, started: str, ended: str, when: str) -> RunSetRow:
    body = dataclasses.replace(row.body, started_at=started, ended_at=ended)
    return dataclasses.replace(row, body=body, at=when)


# The month's spend.


def test_the_spend_is_the_loops_run_sets_and_proposer_calls_in_the_month() -> None:
    ledger: list[LedgerRow] = [
        costing(run_set("loop-aaaa-dev"), 1_000_000, "2026-11-02T00:00:00.000Z"),
        costing(run_set("loop-aaaa-held"), 2_500_000, "2026-11-30T23:59:59.999Z"),
        # Another month, another experiment, and a loose run set are not the loop's.
        costing(run_set("loop-bbbb-dev"), 7_000_000, "2026-10-31T23:59:59.999Z"),
        costing(run_set("made-up"), 9_000_000, "2026-11-10T00:00:00.000Z"),
        costing(loose(), 9_000_000, "2026-11-10T00:00:00.000Z"),
    ]
    rollout: list[RolloutRow] = [
        at(candidate("c" * 64, "a" * 64), "2026-11-03T00:00:00.000Z"),
        at(proposal_refused(), "2026-11-04T00:00:00.000Z"),
        at(proposal_refused(), "2026-12-01T00:00:00.000Z"),
    ]
    # 9,000 each from the made-up proposer's two calls in November.
    assert month_spend(ledger, rollout, NOVEMBER) == 3_500_000 + 18_000
    assert month_spend(ledger, rollout, "2026-10") == 7_000_000
    assert month_spend(ledger, rollout, "2026-12") == 9_000


# The held-out uses.


def test_uses_are_counted_once_each_in_the_month_of_their_first_start() -> None:
    ledger: list[LedgerRow] = [
        held_start("made-up-one", "2026-10-30T10:00:00.000Z"),
        held_start("made-up-one", "2026-11-01T10:00:00.000Z"),
        held_start("made-up-two", "2026-11-02T10:00:00.000Z"),
        held_start("made-up-two", "2026-11-02T11:00:00.000Z"),
        # A dev start and a run set are no uses.
        at(start("made-up-three"), "2026-11-03T10:00:00.000Z"),
        run_set("made-up-four", split="held_out"),
    ]
    counts = held_out_counts(ledger, NOVEMBER, 5)
    assert counts == HeldOutUses(total=2, this_month=1, since_refresh=2)


def test_a_refresh_needs_five_new_tasks_and_four_are_not_enough() -> None:
    first = planned("made-up-first", *(f"task-{n}" for n in range(8)))
    four_new = planned("made-up-four", "task-0", *(f"new-{n}" for n in range(4)))
    five_new = planned("made-up-five", *(f"other-{n}" for n in range(5)))
    ledger: list[LedgerRow] = [
        first,
        held_start("made-up-first"),
        four_new,
        held_start("made-up-four"),
    ]
    # The first plan refreshed the set, since every task was new.
    assert held_out_counts(ledger, NOVEMBER, 5).since_refresh == 2
    ledger += [five_new, held_start("made-up-five")]
    # The refresh counts its own experiment.
    assert held_out_counts(ledger, NOVEMBER, 5).since_refresh == 1
    # With six needed, only the first plan refreshed the set.
    assert held_out_counts(ledger, NOVEMBER, 6).since_refresh == 3


def test_a_dev_plan_is_no_refresh_of_the_held_out_set() -> None:
    first = planned("made-up-first", *(f"task-{n}" for n in range(5)))
    dev = plan("made-up-dev")
    dev = dataclasses.replace(
        dev,
        body=dataclasses.replace(dev.body, tasks=tuple(f"dev-{n}" for n in range(5))),
    )
    ledger: list[LedgerRow] = [first, held_start("made-up-first"), dev]
    ledger.append(held_start("made-up-later"))
    assert held_out_counts(ledger, NOVEMBER, 5).since_refresh == 2


def test_a_set_never_refreshed_counts_every_use_since() -> None:
    small = planned("made-up-small", "task-a", "task-b")
    ledger: list[LedgerRow] = [small, held_start("made-up-small")]
    assert held_out_counts(ledger, NOVEMBER, 5).since_refresh == 1


# The room.


def scored(passes: dict[str, int], config: str = BASELINE_ID, **run: Any) -> RunSetRow:
    """A held-out run set of the config, with each task's passes of three."""
    row = run_set("made-up", split="held_out", config_id=config)
    trials = [
        {"task": task, "outcome": "pass" if n < count else "fail"}
        for task, count in passes.items()
        for n in range(3)
    ]
    record = {
        **row.body.run_set,
        "portable_config_id": config,
        "trials": trials,
        **run,
    }
    body = dataclasses.replace(row.body, run_set=record)
    return dataclasses.replace(row, body=body)


def test_the_room_is_the_tasks_below_full_passes_in_the_latest_run_set() -> None:
    older = scored({"a": 0, "b": 0, "c": 0, "d": 0, "e": 0})
    latest = scored({"a": 3, "b": 2, "c": 0, "d": 3, "e": 1})
    assert room([older, latest], BASELINE_ID, TASK_SET) == 3


def test_the_room_reads_only_the_configs_held_out_run_sets_on_this_task_set() -> None:
    mine = scored({"a": 0, "b": 0})
    others = [
        scored({"a": 3}, config="o" * 64),
        scored({"a": 3}, task_set_hash="u" * 64),
        scored({"a": 3}, split="dev"),
    ]
    assert room([mine, *others], BASELINE_ID, TASK_SET) == 2
    assert room(others, BASELINE_ID, TASK_SET) is None


def test_an_infra_trial_leaves_room() -> None:
    row = scored({"a": 3})
    trials = row.body.run_set["trials"]
    assert isinstance(trials, list)
    infra = [*trials[:2], {"task": "a", "outcome": "infra"}]
    record = {**row.body.run_set, "trials": infra}
    with_infra = dataclasses.replace(
        row, body=dataclasses.replace(row.body, run_set=record)
    )
    assert room([with_infra], BASELINE_ID, TASK_SET) == 1


# The estimate of a try.


def priced(*trials: tuple[str, int | None], split: SplitName = "held_out") -> RunSetRow:
    """A run set of trials, each an outcome and a cost."""
    row = run_set("made-up", split=split)
    record = {
        **row.body.run_set,
        "trials": [
            {"task": "a", "outcome": outcome, "micro_dollars": cost}
            for outcome, cost in trials
        ],
    }
    return dataclasses.replace(row, body=dataclasses.replace(row.body, run_set=record))


def test_the_cost_per_trial_is_the_latest_held_out_run_sets_rounded_up() -> None:
    older = priced(("pass", 100))
    latest = priced(("pass", 10), ("fail", 11), ("fail", None), ("infra", 1_000))
    later_dev = priced(("pass", 5_000), split="dev")
    # Of the latest held-out run set, the priced valid trials: 21 over 2.
    assert cost_per_valid_trial([older, latest, later_dev]) == 11


def test_a_run_set_with_no_priced_valid_trial_gives_way_to_an_older_one() -> None:
    older = priced(("pass", 100))
    unpriced = priced(("pass", None), ("infra", 50))
    assert cost_per_valid_trial([older, unpriced]) == 100
    assert cost_per_valid_trial([unpriced]) is None
    assert cost_per_valid_trial([priced(("pass", 7), split="dev")]) is None


def test_a_run_set_that_cost_nothing_gives_way_to_an_older_one() -> None:
    # A run set on the local model alone says nothing of a paid try's cost.
    older = priced(("pass", 100))
    free = priced(("pass", 0), ("fail", 0), ("fail", None))
    assert cost_per_valid_trial([older, free]) == 100
    assert cost_per_valid_trial([free]) is None
    # A free trial beside a paid one is still part of the run set's cost.
    assert cost_per_valid_trial([older, priced(("pass", 0), ("fail", 9))]) == 5


def test_the_trials_not_run_are_those_of_sides_with_no_run_set() -> None:
    ledger: list[LedgerRow] = [
        run_set("loop-dev", "baseline"),
        run_set("loop-dev", "candidate"),
        run_set("loop-held", "baseline"),
        run_set("made-up-other", "candidate"),
    ]
    planned = {"loop-dev": 10, "loop-held": 4}
    assert trials_not_run(ledger, planned, 3) == 4 * 3
    assert trials_not_run([], planned, 3) == (10 + 4) * 3 * 2


# The month's machine time.


def test_machine_time_is_each_loop_run_set_s_own_span_in_the_month() -> None:
    ledger: list[LedgerRow] = [
        # Forty minutes, and a run set beside it for its own half hour.
        timed(
            run_set("loop-aaaa-dev"),
            "2026-11-02T10:00:00+00:00",
            "2026-11-02T10:40:00+00:00",
            "2026-11-02T10:40:01.000Z",
        ),
        timed(
            run_set("loop-aaaa-held"),
            "2026-11-02T10:10:00+00:00",
            "2026-11-02T10:40:00.5+00:00",
            "2026-11-02T10:40:02.000Z",
        ),
        # Last month's, and one that is no loop's.
        timed(
            run_set("loop-bbbb-dev"),
            "2026-10-31T20:00:00+00:00",
            "2026-10-31T23:00:00+00:00",
            "2026-10-31T23:00:01.000Z",
        ),
        timed(
            run_set("made-up"),
            "2026-11-03T10:00:00+00:00",
            "2026-11-03T12:00:00+00:00",
            "2026-11-03T12:00:01.000Z",
        ),
    ]
    assert month_machine_seconds(ledger, NOVEMBER) == 40 * 60 + 30 * 60
    assert month_machine_seconds([], NOVEMBER) == 0
