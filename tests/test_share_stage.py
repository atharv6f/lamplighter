"""The share stage at each tick: it stops by itself, or writes its report."""

import asyncio
import dataclasses
import logging
from collections.abc import Sequence
from datetime import UTC, datetime

import pytest

from lamplighter.app.config import Instance
from lamplighter.app.link import Told
from lamplighter.app.rollout_notices import ready_notice
from lamplighter.core import RolloutRule, rollout_rule_hash
from lamplighter.ports import (
    Approval,
    CheckOutcome,
    Event,
    Failure,
    MoveRow,
    OccurrenceRow,
    ReportRow,
    WithdrawnMove,
    rollout_state,
)
from tests.rollout_kit import (
    FIRST,
    SECOND,
    THIRD,
    candidate,
    gate_passed,
    override,
    promoted,
    report,
    shadow,
    share,
)
from tests.share_kit import job_log
from tests.test_rollout_ticker import GONE, Rollout, occurrence, the_rule

SHOWN = SECOND[:8]
# Settled since the share move, made at 10:00 on the kit's day, and before
# the ticker's clock, at 20:00.
SETTLED = "2026-11-29T19:00:00.000Z"


def share_rule(**numbers: int) -> RolloutRule:
    """The rule with small counts, so a few made-up runs reach them."""
    plain = {
        "share_tripwire_runs": 3,
        "share_tripwire_fails": 2,
        "share_checked_runs": 2,
        **numbers,
    }
    return dataclasses.replace(the_rule(), **plain)


def in_share(
    rule: RolloutRule, from_outside: bool = False, instance: Instance = "main"
) -> Rollout:
    passed = report(SECOND, "shadow")
    return Rollout(
        override(FIRST, None),
        candidate(SECOND, FIRST, from_outside=from_outside),
        gate_passed(SECOND, FIRST),
        shadow(SECOND),
        passed,
        share(SECOND, passed.row_id),
        rule=rule,
        instance=instance,
    )


def in_share_after_a_promotion(rule: RolloutRule) -> Rollout:
    """A candidate in share, after one promotion in a row: a streak of one."""
    first_shadow, first_share = report(THIRD, "shadow"), report(THIRD, "share")
    passed = report(SECOND, "shadow")
    return Rollout(
        override(FIRST, None),
        candidate(THIRD, FIRST),
        gate_passed(THIRD, FIRST),
        shadow(THIRD),
        first_shadow,
        share(THIRD, first_shadow.row_id),
        first_share,
        promoted(THIRD, first_share.row_id),
        candidate(SECOND, THIRD),
        gate_passed(SECOND, THIRD),
        shadow(SECOND),
        passed,
        share(SECOND, passed.row_id),
        rule=rule,
    )


def settled(
    rollout: Rollout,
    *runs: tuple[str, CheckOutcome, int, bool],
    at: str = SETTLED,
    ats: Sequence[str] = (),
) -> list[OccurrenceRow]:
    """Settle one occurrence for each (config, outcome, cost, wall).

    Each ends at `at`, or at its own time in `ats` when given.
    """
    rows = [occurrence(10 + n) for n in range(len(runs))]
    rows = [
        dataclasses.replace(row, key=f"{row.key}-{n}") for n, row in enumerate(rows)
    ]
    rollout.claimed(*rows)
    ends = list(ats) or [at] * len(runs)
    for row, (config, outcome, cost, wall), end in zip(rows, runs, ends, strict=True):
        assert asyncio.run(rollout.jobs.move(row.key, "ok", None, end)) is None
        session = row.session_id or ""
        made = job_log(config, outcome, cost=cost, wall=wall, session=session)
        rollout.logs.events[session] = tuple(made.events)
    return rows


def withdrawals(rollout: Rollout) -> list[WithdrawnMove]:
    return [
        row.body
        for row in rollout.rows()
        if isinstance(row, MoveRow) and isinstance(row.body, WithdrawnMove)
    ]


def share_reports(rollout: Rollout) -> list[ReportRow]:
    return [
        row
        for row in rollout.rows()
        if isinstance(row, ReportRow)
        and row.body.stage == "share"
        and row.body.candidate == SECOND
    ]


def tick(rollout: Rollout) -> Failure | None:
    return asyncio.run(rollout.ticker.tick())


PASS_MINE = (SECOND, "pass", 100, False)
PASS_LIVE = (FIRST, "pass", 100, False)


def test_a_candidate_s_run_at_a_wall_withdraws_it_by_itself() -> None:
    rollout = in_share(share_rule())
    settled(rollout, PASS_MINE, (SECOND, "pass", 100, True))
    assert tick(rollout) is None
    assert withdrawals(rollout) == [
        WithdrawnMove(
            stage="withdrawn",
            candidate=SECOND,
            approved_by=Approval(kind="rule", rule="share_watch"),
            why="denied",
        )
    ]
    assert share_reports(rollout) == []
    assert rollout.told == [
        f"Candidate {SHOWN} was taken off your jobs: a run tried something the"
        " safety rules block. Nothing else changed."
    ]


def test_too_many_fails_among_the_first_checked_trip_the_wire() -> None:
    rollout = in_share(share_rule())
    settled(
        rollout,
        (SECOND, "fail", 100, False),
        PASS_LIVE,
        (SECOND, "unknown", 100, False),
    )
    assert tick(rollout) is None
    (made,) = withdrawals(rollout)
    assert (made.why, made.approved_by.rule) == ("tripwire", "share_watch")
    assert rollout.told == [
        f"Candidate {SHOWN} was taken off your jobs: 2 of its first 3 checked jobs"
        " failed. Nothing else changed."
    ]


def test_the_tripwire_reads_the_first_checked_in_the_order_they_settled() -> None:
    rule = share_rule(share_checked_runs=10)
    fail = (SECOND, "fail", 100, False)
    runs = (fail, fail, PASS_MINE, PASS_MINE, PASS_MINE)
    late = ["2026-11-29T19:05:00.000Z", "2026-11-29T19:04:00.000Z"]
    early = [
        "2026-11-29T19:00:00.000Z",
        "2026-11-29T19:01:00.000Z",
        "2026-11-29T19:02:00.000Z",
    ]
    # The two fails settled last: the first three checked all passed.
    passing = in_share(rule)
    settled(passing, *runs, ats=[*late, *early])
    assert tick(passing) is None
    assert withdrawals(passing) == []
    # The same fails, settled among the first three.
    failing = in_share(rule)
    settled(failing, *runs, ats=[*early[:2], *late, early[2]])
    assert tick(failing) is None
    assert [made.why for made in withdrawals(failing)] == ["tripwire"]


def test_an_occurrence_that_ends_at_this_very_tick_is_read_at_the_next() -> None:
    rollout = in_share(share_rule())
    settled(rollout, (SECOND, "pass", 100, True), at="2026-11-29T20:00:00.000Z")
    assert tick(rollout) is None
    assert withdrawals(rollout) == []
    rollout.clock.wall = datetime(2026, 11, 29, 20, 0, 1, tzinfo=UTC)
    assert tick(rollout) is None
    assert [made.why for made in withdrawals(rollout)] == ["denied"]


def test_enough_checked_runs_within_limits_write_the_report_and_you_are_told() -> None:
    rule = share_rule()
    rollout = in_share(rule)
    rows = settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(rollout) is None
    (made,) = share_reports(rollout)
    assert (made.by, made.body.candidate) == ("service", SECOND)
    assert (made.body.within_limits, made.body.why) == (True, None)
    assert made.body.rule_hash == rollout_rule_hash(rule)
    assert sorted(made.body.runs) == sorted(row.session_id or "" for row in rows)
    assert made.body.numbers["candidate_checked"] == 2
    # The streak is none of the ten the rule asks for before a wait.
    assert (made.body.wait, made.body.streak_needed) == (False, 10)
    assert withdrawals(rollout) == []
    assert rollout.telling.asked == [
        (
            "tell",
            Told(
                kind="improvement",
                text=ready_notice(SECOND, "main"),
                needs_you=True,
                about={"candidate": SECOND},
                episode=f"{SECOND} ready",
            ),
        )
    ]
    # It is written once, and told once.
    assert tick(rollout) is None
    assert (len(share_reports(rollout)), len(rollout.told)) == (1, 1)


def test_the_trial_s_ready_notice_names_the_trial_s_commands() -> None:
    rollout = in_share(share_rule(), instance="trial")
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(rollout) is None
    assert rollout.told == [ready_notice(SECOND, "trial")]


def test_a_report_with_the_wait_tells_you_how_long_and_outside_text_never_waits() -> (
    None
):
    rule = share_rule(promotions_before_wait=0)
    rollout = in_share(rule)
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(rollout) is None
    (made,) = share_reports(rollout)
    assert (made.body.wait, made.body.streak_needed) == (True, 0)
    (told,) = rollout.told
    assert told.startswith(f"Candidate {SHOWN} will be promoted 48 hours after")
    outside = in_share(rule, from_outside=True)
    settled(outside, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(outside) is None
    (made,) = share_reports(outside)
    assert made.body.wait is False
    assert outside.told == [ready_notice(SECOND, "main")]


def test_the_wait_needs_the_rule_s_streak_of_promotions() -> None:
    enough = in_share_after_a_promotion(share_rule(promotions_before_wait=1))
    assert rollout_state(enough.rows()).streak == 1
    settled(enough, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(enough) is None
    (made,) = share_reports(enough)
    assert (made.body.wait, made.body.streak_needed) == (True, 1)
    short = in_share_after_a_promotion(share_rule(promotions_before_wait=2))
    settled(short, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    assert tick(short) is None
    (made,) = share_reports(short)
    assert (made.body.wait, made.body.streak_needed) == (False, 2)


def test_a_report_not_within_limits_withdraws_with_its_why() -> None:
    # The wait would apply, but never to a report not within limits.
    rule = share_rule(share_cost_per_pass_permille=1500, promotions_before_wait=0)
    rollout = in_share(rule)
    dear = (SECOND, "pass", 400, False)
    settled(rollout, dear, PASS_LIVE, dear, PASS_LIVE)
    assert tick(rollout) is None
    (made,) = share_reports(rollout)
    assert (made.body.why, made.body.wait) == ("cost", False)
    (moved,) = withdrawals(rollout)
    assert (moved.why, moved.approved_by.rule) == ("cost", "share_report")
    assert SECOND in rollout_state(rollout.rows()).out_of_use
    assert rollout.told == [
        f"Candidate {SHOWN} was taken off your jobs: it cost more than 1.5 times"
        " as much for each run that passed. Nothing else changed."
    ]


def test_a_share_past_its_days_is_reported_as_too_few_runs() -> None:
    rollout = in_share(share_rule(stage_max_days=10))
    settled(rollout, PASS_MINE, PASS_LIVE)
    rollout.clock.wall = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
    assert tick(rollout) is None
    assert share_reports(rollout) == []
    rollout.clock.wall = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert tick(rollout) is None
    (made,) = share_reports(rollout)
    assert made.body.why == "too_few_runs"
    (moved,) = withdrawals(rollout)
    assert moved.why == "too_few_runs"


def test_only_occurrences_settled_since_the_share_move_count() -> None:
    rollout = in_share(share_rule())
    settled(rollout, (SECOND, "pass", 100, True), at="2026-11-29T09:59:59.000Z")
    assert tick(rollout) is None
    assert (withdrawals(rollout), rollout.told) == ([], [])


def test_a_report_left_by_a_kill_withdraws_at_the_next_tick_or_waits_for_you(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rollout = in_share(share_rule())
    worse = report(SECOND, "share", why="worse")
    assert asyncio.run(rollout.ledger.append(worse)) is None
    assert tick(rollout) is None
    (moved,) = withdrawals(rollout)
    assert (moved.why, moved.approved_by.rule) == ("worse", "share_report")
    assert rollout.told == [
        f"Candidate {SHOWN} was taken off your jobs: its checks passed less often"
        " than the config in use. Nothing else changed."
    ]
    ready = in_share(share_rule())
    assert asyncio.run(ready.ledger.append(report(SECOND, "share"))) is None
    with caplog.at_level(logging.WARNING):
        assert tick(ready) is None
    assert (withdrawals(ready), ready.told) == ([], [])
    # Nothing was even tried.
    assert "refused" not in caplog.text


def test_a_refused_report_is_logged_and_a_failed_read_ends_the_tick(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rollout = in_share(share_rule())
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)
    rollout.ledger.report_failure = Failure(
        kind="conflict", effect="none", message="Made-up refusal.", source="test"
    )
    with caplog.at_level(logging.WARNING):
        assert tick(rollout) is None
    assert "The rollout's share report was refused: Made-up refusal." in caplog.text
    assert (share_reports(rollout), rollout.told) == ([], [])

    async def gone(start: str, end: str) -> tuple[OccurrenceRow, ...] | Failure:
        del start, end
        return GONE

    # Replaced on the instance, as no ledger fails on its own when asked.
    rollout.jobs.ended_between = gone  # type: ignore[method-assign]
    assert tick(rollout) == GONE


def test_a_failed_read_of_a_session_s_log_ends_the_tick() -> None:
    rollout = in_share(share_rule())
    settled(rollout, PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE)

    async def gone(session_id: str, after_seq: int) -> tuple[Event, ...] | Failure:
        del session_id, after_seq
        return GONE

    # Replaced on the instance, as no log fails on its own when asked.
    rollout.logs.read = gone  # type: ignore[method-assign]
    assert tick(rollout) == GONE
    assert (share_reports(rollout), rollout.told) == ([], [])
