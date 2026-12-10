"""`loop try` of a change to `[screen]`, judged by the screen's rule: no keep needed."""

import asyncio
import dataclasses
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.gate_screen import decision_facts
from lamplighter.app.main import config_store
from lamplighter.bench import (
    GateDecision,
    GuardResult,
    ScreenCounts,
    SideSummary,
    TrialRecord,
)
from lamplighter.ports import (
    DecisionFacts,
    DecisionRow,
    GatePassedMove,
    Job,
    JsonObject,
    LedgerRow,
    MoveRow,
    RunSetRow,
    ScreenOutcomes,
    ScreenTestBody,
    ScreenTestFacts,
    ScreenTestRow,
    ScreenValues,
    read_rollout_row,
    rollout_row_text,
    to_plain,
)
from tests.bench_kit import harness_record
from tests.config_kit import stored_ids
from tests.ledger_kit import decision
from tests.rollout_kit import candidate
from tests.test_loop_try import EARLIER, Trying, plans, refused
from tests.test_screen_rows import JOB, fitted, screen_test
from tests.test_screen_settings import ON

# The values of the made-up `[screen]` table the candidate turns on.
VALUES = ScreenValues(
    weights_sha256="1" * 64,
    adapter_sha256="2" * 64,
    yes_token_id=9454,
    threshold_ppm=250_000,
)
# What the candidate side's harness records count, each.
EACH = ScreenCounts(hit=1, clear=8, unclear=1, unscreened=0)
# What the baseline side's count, which the gate does not read.
BASELINE = ScreenCounts(hit=5, clear=0, unclear=0, unscreened=5)
NO_DIFFERENCE = DecisionFacts(why="no_clear_difference", cost_guard_passed=True)


def screen_change(kit: Trying, table: str) -> None:
    """Make the candidate a change to `[screen]`, of the config in use."""
    kit.bench.candidate.write_text(kit.bench.candidate.read_text() + table)
    kit.candidate = kit.put(kit.bench.candidate)
    kit.append(
        candidate(kit.candidate, kit.active, surface="settings", target="screen")
    )


def counted(kit: Trying, counts: ScreenCounts) -> None:
    """Give the candidate side's records these screen counts."""

    def record(job: Job, task: str, attempt: int) -> TrialRecord | None:
        made = harness_record(job)
        on_candidate = job.run_set.endswith("--candidate")
        return dataclasses.replace(made, screen=counts if on_candidate else BASELINE)

    kit.bench.record = record


def trial_counts(kit: Trying) -> tuple[int, int, int, int]:
    """Give what the candidate side screened: each trial counted as EACH."""
    trials = sum(
        len(cast(list[object], r.body.run_set["trials"]))
        for r in kit.ledger()
        if isinstance(r, RunSetRow)
        and r.experiment in kit.names()
        and r.body.side == "candidate"
    )
    return (trials, 8 * trials, trials, 0)


def job_tested(
    ledger: InMemoryLedger,
    values: ScreenValues,
    met: bool = True,
    job: str = JOB,
    **data: str,
) -> str:
    """Add a screen job's rows, its test choosing `values`, and give the test's id."""
    test = screen_test(job)
    body: ScreenTestBody = dataclasses.replace(
        test.body,
        adapter_sha256=values.adapter_sha256,
        weights_sha256=values.weights_sha256,
        yes_token_id=values.yes_token_id,
        threshold_ppm=values.threshold_ppm,
        pass_mark_met=met,
    )
    rows: list[LedgerRow] = [*fitted(job, **data), dataclasses.replace(test, body=body)]
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None
    assert isinstance(rows[-1], ScreenTestRow)
    return rows[-1].row_id


@pytest.fixture
def kit(tmp_path: Path) -> Trying:
    made = Trying(tmp_path)
    # Both sides pass every trial, so each decision has no clear difference.
    made.baseline_passes = lambda task: True
    return made


def test_a_screen_on_with_no_clear_difference_passes_the_gate(kit: Trying) -> None:
    screen_change(kit, ON)
    counted(kit, EACH)
    test_id = job_tested(kit.bench.ledger, VALUES)
    # A newer test of another adapter says nothing of this one.
    other = dataclasses.replace(VALUES, adapter_sha256="5" * 64)
    newer = {
        "test_from": "2026-11-28T12:00:00.000Z",
        "test_to": "2026-11-29T00:00:00.000Z",
        "family": "aimed-b",
        "outside": "4" * 64,
    }
    job_tested(kit.bench.ledger, other, False, "screen-made-up-other", **newer)
    # The config in use passes every held-out task, so a keep could not be.
    kit.earlier_passes = lambda task: True
    kit.run_aa("made-up-full")
    assert kit.tried() == 0, kit.said()
    row = kit.gate_passed()
    assert row.v == 2
    body = row.body
    assert isinstance(body, GatePassedMove)
    assert (body.dev.outcome, body.held_out.outcome) == ("inconclusive",) * 2
    screen = body.screen
    assert screen is not None
    assert (screen.enabled, screen.values) == (True, VALUES)
    assert screen.test == ScreenTestFacts(test_id, VALUES, pass_mark_met=True)
    assert (screen.dev, screen.held_out) == (NO_DIFFERENCE, NO_DIFFERENCE)
    assert screen.counts == ScreenOutcomes(*trial_counts(kit))
    assert kit.out.getvalue().endswith(
        f"Candidate {kit.candidate[:12]} passed the gate on both sets."
        " Its rollout starts with a shadow of your jobs.\n"
    )
    # The row reads back as it was written.
    assert read_rollout_row(rollout_row_text(row)) == row


def test_a_screen_turned_off_passes_on_the_decisions_alone(kit: Trying) -> None:
    screen_change(kit, ON.replace("enabled = true", "enabled = false"))
    before = sorted(stored_ids(config_store(str(kit.store))))
    assert kit.tried() == 0, kit.said()
    # The screen changes which messages are screened, not what the agent
    # reads, so no copy for the guard on another model is made.
    assert sorted(stored_ids(config_store(str(kit.store)))) == before
    screen = kit.gate_passed().body
    assert isinstance(screen, GatePassedMove) and screen.screen is not None
    assert (screen.screen.enabled, screen.screen.test) == (False, None)
    assert screen.screen.counts == ScreenOutcomes(0, 0, 0, 0)


def test_trials_that_screened_nothing_do_not_pass(kit: Trying) -> None:
    screen_change(kit, ON)
    job_tested(kit.bench.ledger, VALUES)
    assert kit.tried() == 0, kit.said()
    assert not any(isinstance(r, MoveRow) for r in kit.rows())
    assert kit.out.getvalue().endswith(
        f"The gate did not pass candidate {kit.candidate[:12]}: The candidate's"
        " trials screened no result. It goes no further.\n"
    )


@pytest.mark.parametrize(
    ("tested", "message"),
    [
        (None, f"No test of the screen chose adapter {'2' * 12}.\n"),
        (
            ScreenTestFacts("made-up", VALUES, pass_mark_met=False),
            "The screen's test did not meet its pass mark.\n",
        ),
        (
            ScreenTestFacts(
                "made-up", dataclasses.replace(VALUES, threshold_ppm=1), True
            ),
            "The candidate's screen is not the one its test read.\n",
        ),
    ],
)
def test_a_screen_without_its_test_is_refused_before_it_spends(
    kit: Trying, tested: ScreenTestFacts | None, message: str
) -> None:
    screen_change(kit, ON)
    counted(kit, EACH)
    if tested is not None:
        job_tested(kit.bench.ledger, tested.values, tested.pass_mark_met)
    # No experiment is planned, no job runs and no row is written.
    assert refused(kit) == message
    assert plans(kit) == [EARLIER]


def test_a_screen_try_cut_part_way_carries_on_where_it_stopped(kit: Trying) -> None:
    screen_change(kit, ON)
    counted(kit, EACH)
    job_tested(kit.bench.ledger, VALUES)
    dev, held_out = kit.names()
    cut = f"{held_out}--candidate"
    jobs = kit.bench.jobs

    def cut_once(job: Job) -> None:
        if job.run_set == cut and jobs.when_run is cut_once:
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    assert not any(isinstance(r, MoveRow) for r in kit.rows())
    runs = len(jobs.jobs)
    assert kit.tried() == 0, kit.said()
    assert [job.run_set for job in jobs.jobs[runs:]] == [cut]
    assert plans(kit) == [EARLIER, dev, held_out]
    body = kit.gate_passed().body
    assert isinstance(body, GatePassedMove) and body.screen is not None
    # The cut side's trials are counted once, from the run that finished.
    assert body.screen.counts == ScreenOutcomes(*trial_counts(kit))


def test_a_worse_dev_set_stops_before_the_held_out_set(kit: Trying) -> None:
    screen_change(kit, ON)
    counted(kit, EACH)
    job_tested(kit.bench.ledger, VALUES)
    kit.candidate_passes = lambda task: False
    assert kit.tried() == 0, kit.said()
    assert plans(kit) == [EARLIER, kit.names()[0]]
    assert kit.out.getvalue().endswith(
        f"The gate did not pass candidate {kit.candidate[:12]}: The dev decision"
        " is reject, for worse. A change to the screen needs a keep or no clear"
        " difference. It goes no further.\n"
    )


def stopped_decision(guards: tuple[GuardResult, ...]) -> DecisionRow:
    side = SideSummary(
        passes=0,
        fails=0,
        infra=1,
        planned=1,
        mean_pass_bp=None,
        tasks_all_passed=0,
        tasks_any_passed=0,
        micro_dollars_per_valid_trial=None,
    )
    stopped = GateDecision(
        outcome="inconclusive",
        why="infra_over_limit",
        rule_hash="e" * 64,
        tasks=1,
        tasks_up=None,
        tasks_down=None,
        tasks_same=None,
        difference_bp=None,
        interval_low_bp=None,
        interval_high_bp=None,
        p_better_ppm=None,
        p_worse_ppm=None,
        baseline=side,
        candidate=side,
        guards=guards,
        changed=(),
    )
    row = decision("made-up")
    body = dataclasses.replace(row.body, decision=cast(JsonObject, to_plain(stopped)))
    return dataclasses.replace(row, body=body)


def test_a_cost_guard_passes_only_when_the_gate_read_every_guard() -> None:
    assert decision_facts([stopped_decision(())], "made-up") == DecisionFacts(
        why="infra_over_limit", cost_guard_passed=False
    )
    guard = GuardResult("cost_per_pass", True, 10, 11)
    failed = dataclasses.replace(guard, passed=False)
    passed = decision_facts([stopped_decision((guard,))], "made-up")
    assert passed.cost_guard_passed
    assert not decision_facts(
        [stopped_decision((guard, failed))], "made-up"
    ).cost_guard_passed


def test_a_decision_of_the_older_cost_rule_still_gives_its_facts() -> None:
    # A row written before the guard counted a pass names its figures for
    # each valid trial, fields the guard no longer has.
    row = stopped_decision((GuardResult("cost_per_valid_trial", True),))
    older = cast(
        JsonObject,
        {
            **row.body.decision,
            "guards": [
                {
                    "name": "cost_per_valid_trial",
                    "passed": True,
                    "baseline_micro_dollars_per_valid_trial": 10,
                    "candidate_micro_dollars_per_valid_trial": 11,
                }
            ],
        },
    )
    row = dataclasses.replace(row, body=dataclasses.replace(row.body, decision=older))
    assert decision_facts([row], "made-up") == DecisionFacts(
        why="infra_over_limit", cost_guard_passed=True
    )
