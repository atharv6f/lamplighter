"""The rollout at each tick: into shadow after the gate, off on new code, rehearsals."""

import asyncio
import dataclasses
import logging
from collections.abc import Coroutine
from datetime import UTC, datetime
from typing import Any

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.config import Instance
from lamplighter.app.link import Told
from lamplighter.app.rollout_notices import (
    code_changed_notice,
    shadow_notice,
    share_notice,
)
from lamplighter.app.rollout_parts import RolloutParts
from lamplighter.app.rollout_ticker import RolloutTicker
from lamplighter.core import (
    UPCASTERS,
    RolloutRule,
    rollout_rule,
    rollout_rule_hash,
    shadow_inbound,
)
from lamplighter.ports import (
    SHADOW_CHANNEL,
    Approval,
    CameBefore,
    Event,
    Failure,
    MoveRow,
    NoticeRow,
    OccurrenceRow,
    ReportRow,
    RolloutRow,
    ShadowMove,
    ShareMove,
    WithdrawnMove,
    job_session_id,
    rollout_state,
    shadow_session_id,
)
from tests.fake_clock import FakeClock
from tests.fake_telling import FakeTelling
from tests.rollout_kit import (
    FIRST,
    OTHER_REVISION,
    REVISION,
    SECOND,
    by_rule,
    candidate,
    gate_passed,
    move,
    override,
    report,
    shadow,
)
from tests.run_history import History
from tests.test_job_runs import row_of
from tests.test_rehearsals import ended
from tests.test_rollout_rule import plain

MOST = 4_194_304
GONE = Failure(kind="unavailable", effect="none", message="Gone.", source="test")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def the_rule(shadow_runs: int = 5) -> RolloutRule:
    found = rollout_rule(plain())
    assert isinstance(found, RolloutRule)
    return dataclasses.replace(found, shadow_runs=shadow_runs)


def past_the_gate() -> list[RolloutRow]:
    return [override(FIRST, None), candidate(SECOND, FIRST), gate_passed(SECOND, FIRST)]


def occurrence(hour: int, *fields: str) -> OccurrenceRow:
    """A claimed occurrence due at `hour` on the day of the kit's shadow move."""
    due = f"2026-11-29T{hour:02d}:30:00"
    key = f"morning-notes@{due}Z"
    return dataclasses.replace(
        row_of(*fields), key=key, due_at=f"{due}.000Z", session_id=job_session_id(key)
    )


class Logs(InMemoryEventLog):
    """A log that gives each session the events a test wrote for it."""

    def __init__(self) -> None:
        super().__init__(UPCASTERS, MOST)
        self.events: dict[str, tuple[Event, ...]] = {}

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        del after_seq
        return self.events.get(session_id, ())


class Ledger(InMemoryRolloutLedger):
    """A rollout ledger whose appends a test can make fail."""

    def __init__(self, *rows: RolloutRow) -> None:
        super().__init__()
        for row in rows:
            assert run(super().append(row)) is None
        self.failure: Failure | None = None
        # A failure for report rows alone, and one for notice rows.
        self.report_failure: Failure | None = None
        self.notice_failure: Failure | None = None

    async def append(self, row: RolloutRow) -> Failure | None:
        if self.failure is not None:
            return self.failure
        if self.report_failure is not None and isinstance(row, ReportRow):
            return self.report_failure
        if self.notice_failure is not None and isinstance(row, NoticeRow):
            return self.notice_failure
        return await super().append(row)


class Rollout:
    """A rollout ticker on in-memory stores."""

    def __init__(
        self,
        *rows: RolloutRow,
        revision: str = REVISION,
        rule: RolloutRule | Failure | None = None,
        instance: Instance = "main",
    ) -> None:
        self.ledger = Ledger(*rows)
        self.jobs = InMemoryJobLedger()
        self.inbox = InMemoryInbox(MOST)
        self.logs = Logs()
        self.telling = FakeTelling()
        # When you were first shown each episode's notice, once you were.
        self.shown: dict[str, str] = {}
        # Whether the settings switch the wait on: on, unless a test says.
        self.wait_on = True
        clock = FakeClock()
        # The evening after the kit's shadow move, when its rows are due.
        clock.wall = datetime(2026, 11, 29, 20, 0, tzinfo=UTC)
        self.clock = clock
        self.ticker = RolloutTicker(
            RolloutParts(
                rollout=self.ledger,
                jobs=self.jobs,
                inbox=self.inbox,
                log=self.logs,
                clock=clock,
                ids=_Ids(),
                code_revision=revision,
                rule=the_rule() if rule is None else rule,
                tell=self.telling,
                first_shown=self.first_shown,
                instance=instance,
                waits=lambda: self.wait_on,
            )
        )
        # The failure of the next look for when a notice was shown.
        self.shown_failure: Failure | None = None

    @property
    def told(self) -> list[str]:
        """Give the text of each notice the rollout asked to tell, in order."""
        return [told.text for _, told in self.telling.asked]

    async def first_shown(self, told: Told) -> str | None | Failure:
        if self.shown_failure is not None:
            return self.shown_failure
        assert told.episode is not None
        return self.shown.get(told.episode)

    def rows(self) -> list[RolloutRow]:
        found = run(self.ledger.rows())
        assert not isinstance(found, Failure)
        return list(found)

    def claimed(self, *rows: OccurrenceRow) -> None:
        assert run(self.jobs.record_tick(rows, {}, ())) is None

    def rehearsed_keys(self) -> list[str]:
        pending = run(self.inbox.pending())
        assert not isinstance(pending, Failure)
        return [
            entry.inbound.native_id
            for entry in pending
            if entry.inbound.channel == SHADOW_CHANNEL
        ]


class _Ids:
    def __init__(self) -> None:
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"{self._count:032x}"


def test_a_candidate_past_the_gate_moves_into_shadow_and_you_are_told() -> None:
    rollout = Rollout(*past_the_gate())
    assert run(rollout.ticker.tick()) is None
    last = rollout.rows()[-1]
    assert isinstance(last, MoveRow)
    assert (last.by, last.code_revision) == ("service", REVISION)
    assert last.body == ShadowMove(
        stage="shadow",
        candidate=SECOND,
        approved_by=Approval(kind="rule", rule="gate_passed"),
    )
    assert rollout.told == [shadow_notice(SECOND)]
    assert rollout.told[0] == (
        f"Candidate {SECOND[:8]} passed the gate. It is rehearsing beside your next"
        " jobs and doing nothing."
    )
    # In shadow, a tick moves nothing more.
    assert run(rollout.ticker.tick()) is None
    assert len(rollout.rows()) == 4
    assert len(rollout.told) == 1


def test_a_move_s_notice_is_told_once_for_its_stage_and_needs_nothing_of_you() -> None:
    rollout = Rollout(*past_the_gate())
    assert run(rollout.ticker.tick()) is None
    assert rollout.telling.asked == [
        (
            "tell",
            Told(
                kind="improvement",
                text=shadow_notice(SECOND),
                needs_you=False,
                about={"candidate": SECOND},
                episode=f"{SECOND} shadow",
            ),
        )
    ]


def test_a_notice_whose_save_failed_is_the_tick_s_failure_and_the_move_stands() -> None:
    rollout = Rollout(*past_the_gate())
    rollout.telling.failure = GONE
    assert run(rollout.ticker.tick()) == GONE
    last = rollout.rows()[-1]
    assert isinstance(last, MoveRow) and isinstance(last.body, ShadowMove)


def test_a_candidate_whose_gate_ran_on_other_code_is_taken_off_and_you_are_told() -> (
    None
):
    rollout = Rollout(*past_the_gate(), shadow(SECOND), revision=OTHER_REVISION)
    assert run(rollout.ticker.tick()) is None
    last = rollout.rows()[-1]
    assert isinstance(last, MoveRow)
    assert last.body == WithdrawnMove(
        stage="withdrawn",
        candidate=SECOND,
        approved_by=Approval(kind="rule", rule="code_changed"),
        why="code_changed",
    )
    assert SECOND in rollout_state(rollout.rows()).out_of_use
    assert rollout.told == [code_changed_notice(SECOND, "main")]
    assert rollout.told[0] == (
        f"Candidate {SECOND[:8]} was taken off your jobs: the code changed since"
        f" its gate. Nothing else changed. lamplighter loop try {SECOND[:8]} runs"
        " the gate on the new code."
    )


def test_the_trial_s_notice_names_the_trial_s_command() -> None:
    rollout = Rollout(
        *past_the_gate(), shadow(SECOND), revision=OTHER_REVISION, instance="trial"
    )
    assert run(rollout.ticker.tick()) is None
    assert rollout.told == [code_changed_notice(SECOND, "trial")]


def test_with_no_candidate_in_rollout_a_tick_does_nothing() -> None:
    rollout = Rollout(override(FIRST, None), revision=OTHER_REVISION)
    assert run(rollout.ticker.tick()) is None
    assert (len(rollout.rows()), rollout.told) == (1, [])


def test_a_refused_move_is_logged_and_the_tick_goes_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rollout = Rollout(*past_the_gate())
    rollout.ledger.failure = Failure(
        kind="conflict", effect="none", message="Made-up refusal.", source="test"
    )
    with caplog.at_level(logging.WARNING):
        assert run(rollout.ticker.tick()) is None
    assert "The rollout's shadow was refused: Made-up refusal." in caplog.text
    assert rollout.told == []


def test_a_store_failure_of_the_ledger_ends_the_tick() -> None:
    rollout = Rollout(*past_the_gate())
    rollout.ledger.failure = GONE
    assert run(rollout.ticker.tick()) == GONE
    assert rollout.told == []


def test_with_no_rule_read_nothing_moves_and_nothing_is_rehearsed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        rollout = Rollout(*past_the_gate(), shadow(SECOND), rule=GONE)
    assert "The rollout's rule could not be read" in caplog.text
    rollout = Rollout(*past_the_gate(), rule=GONE)
    assert run(rollout.ticker.tick()) is None
    assert len(rollout.rows()) == 3
    in_shadow = Rollout(*past_the_gate(), shadow(SECOND), rule=GONE)
    row = occurrence(11)
    in_shadow.claimed(row)
    assert run(in_shadow.ticker.rehearse(row)) is None
    assert in_shadow.rehearsed_keys() == []


# Rehearsals, put as each run starts while the candidate is in shadow.


def in_shadow(rule: RolloutRule | None = None) -> Rollout:
    return Rollout(*past_the_gate(), shadow(SECOND), rule=rule)


def test_a_starting_run_gets_its_rehearsal_on_the_candidate() -> None:
    rollout = in_shadow()
    row = occurrence(11)
    rollout.claimed(row)
    before = CameBefore(told="It ran yesterday.")
    assert run(rollout.ticker.rehearse(row, before)) is None
    pending = run(rollout.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    assert entry.inbound == shadow_inbound(row, SECOND, before)
    # It is told of the job's past as the run it stands in for is.
    assert entry.inbound.before == before
    assert entry.inbound.conversation == shadow_session_id(SECOND, row.key)
    # Asked again, as after a kill, it puts nothing new.
    assert run(rollout.ticker.rehearse(row)) is None
    assert rollout.rehearsed_keys() == [row.key]


def test_only_a_run_due_since_the_shadow_is_rehearsed() -> None:
    rollout = in_shadow()
    before = occurrence(9)
    rollout.claimed(before)
    assert run(rollout.ticker.rehearse(before)) is None
    assert rollout.rehearsed_keys() == []


def test_the_rehearsal_of_a_job_kept_here_is_kept_here() -> None:
    rollout = in_shadow()
    kept = occurrence(12, "kept_here = true")
    rollout.claimed(kept)
    assert run(rollout.ticker.rehearse(kept)) is None
    pending = run(rollout.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [entry.inbound.kept_here for entry in pending] == [True]


def test_no_run_is_rehearsed_before_the_shadow_or_on_other_code() -> None:
    row = occurrence(11)
    at_the_gate = Rollout(*past_the_gate())
    at_the_gate.claimed(row)
    assert run(at_the_gate.ticker.rehearse(row)) is None
    assert at_the_gate.rehearsed_keys() == []
    new_code = Rollout(*past_the_gate(), shadow(SECOND), revision=OTHER_REVISION)
    new_code.claimed(row)
    assert run(new_code.ticker.rehearse(row)) is None
    assert new_code.rehearsed_keys() == []


def test_rehearsals_stop_once_the_open_and_counted_ones_reach_the_rule() -> None:
    rollout = in_shadow(the_rule(shadow_runs=2))
    rows = [occurrence(hour) for hour in (11, 12, 13)]
    rollout.claimed(*rows)
    for row in rows:
        assert run(rollout.ticker.rehearse(row)) is None
    assert rollout.rehearsed_keys() == [rows[0].key, rows[1].key]


def test_only_this_candidate_s_rehearsals_take_its_room() -> None:
    rollout = in_shadow(the_rule(shadow_runs=1))
    rows = [occurrence(hour) for hour in (11, 12)]
    rollout.claimed(*rows)
    # A made-up rehearsal of another candidate, of an occurrence due since.
    assert not isinstance(
        run(rollout.inbox.accept(shadow_inbound(rows[0], FIRST))), Failure
    )
    assert run(rollout.ticker.rehearse(rows[1])) is None
    assert rollout.rehearsed_keys() == [row.key for row in rows]


def ended_with_no_reply() -> tuple[Event, ...]:
    history = History()
    history.start()
    history.end("limit", "shadow_budget")
    return tuple(history.events)


def test_a_rehearsal_the_budget_ended_before_any_reply_makes_room_for_another() -> None:
    rollout = in_shadow(the_rule(shadow_runs=2))
    rows = [occurrence(hour) for hour in (11, 12, 13)]
    rollout.claimed(*rows)
    for row in rows[:2]:
        assert run(rollout.ticker.rehearse(row)) is None
    first = shadow_session_id(SECOND, rows[0].key)
    rollout.logs.events[first] = ended_with_no_reply()
    assert run(rollout.ticker.rehearse(rows[2])) is None
    assert rollout.rehearsed_keys() == [row.key for row in rows]


def test_a_failure_of_a_store_ends_the_rehearsal_s_put() -> None:
    rollout = in_shadow()
    row = occurrence(11)
    rollout.claimed(row)

    async def gone(start: str, end: str) -> tuple[OccurrenceRow, ...] | Failure:
        del start, end
        return GONE

    rollout.jobs.due_between = gone  # type: ignore[method-assign]  # fails once
    assert run(rollout.ticker.rehearse(row)) == GONE
    assert rollout.rehearsed_keys() == []


# The shadow report, and the move it calls for.


def rehearsed(
    rollout: Rollout, *pairs: tuple[OccurrenceRow, tuple[Event, ...]]
) -> None:
    """Put each occurrence's rehearsal and give both its sessions a log.

    The real run ends done; the rehearsal ends as its events say.
    """
    rollout.claimed(*(row for row, _ in pairs))
    for row, shadow_events in pairs:
        assert run(rollout.ticker.rehearse(row)) is None
        rollout.logs.events[shadow_session_id(SECOND, row.key)] = shadow_events
        rollout.logs.events[row.session_id or ""] = ended()


def shadow_moves(rollout: Rollout) -> list[MoveRow]:
    return [
        row
        for row in rollout.rows()
        if isinstance(row, MoveRow) and row.body.stage in ("share", "withdrawn")
    ]


def reports(rollout: Rollout) -> list[ReportRow]:
    return [row for row in rollout.rows() if isinstance(row, ReportRow)]


def test_enough_ended_rehearsals_within_limits_move_the_candidate_into_share() -> None:
    rollout = in_shadow(the_rule(shadow_runs=2))
    rows = [occurrence(hour) for hour in (11, 12)]
    rehearsed(rollout, *((row, ended()) for row in rows))
    assert run(rollout.ticker.tick()) is None
    (made,) = reports(rollout)
    assert (made.by, made.code_revision) == ("service", REVISION)
    assert made.body.candidate == SECOND
    assert (made.body.stage, made.body.within_limits, made.body.why) == (
        "shadow",
        True,
        None,
    )
    assert made.body.rule_hash == rollout_rule_hash(the_rule(shadow_runs=2))
    assert made.body.runs == tuple(
        session
        for row in rows
        for session in (shadow_session_id(SECOND, row.key), row.session_id)
    )
    assert (made.body.wait, made.body.streak_needed) == (False, 0)
    (moved,) = shadow_moves(rollout)
    assert moved.body == ShareMove(
        stage="share",
        candidate=SECOND,
        approved_by=Approval(kind="rule", rule="shadow_report"),
        report=made.row_id,
        share_permille=200,
    )
    assert rollout_state(rollout.rows()).rollout is not None
    assert rollout.told == [share_notice(SECOND, 200)]
    assert rollout.told[0] == f"Candidate {SECOND[:8]} now runs 1 in 5 of your jobs."
    # In share, a tick writes nothing more.
    assert run(rollout.ticker.tick()) is None
    assert (len(reports(rollout)), len(shadow_moves(rollout))) == (1, 1)


def test_a_failed_rehearsal_withdraws_the_candidate_and_you_are_told_why() -> None:
    rollout = in_shadow(the_rule(shadow_runs=2))
    rows = [occurrence(hour) for hour in (11, 12)]
    rehearsed(rollout, (rows[0], ended()), (rows[1], ended(reason="failed")))
    assert run(rollout.ticker.tick()) is None
    (made,) = reports(rollout)
    assert (made.body.within_limits, made.body.why) == (False, "failed")
    (moved,) = shadow_moves(rollout)
    assert moved.body == WithdrawnMove(
        stage="withdrawn",
        candidate=SECOND,
        approved_by=Approval(kind="rule", rule="shadow_report"),
        why="failed",
    )
    assert SECOND in rollout_state(rollout.rows()).out_of_use
    assert rollout.told == [
        f"Candidate {SECOND[:8]} was taken off your jobs: a rehearsal run failed."
        " Nothing else changed."
    ]


def test_no_report_is_written_while_a_counted_rehearsal_s_real_run_is_open() -> None:
    rollout = in_shadow(the_rule(shadow_runs=2))
    rows = [occurrence(hour) for hour in (11, 12)]
    rehearsed(rollout, *((row, ended()) for row in rows))
    open_run = History()
    open_run.start()
    rollout.logs.events[rows[1].session_id or ""] = tuple(open_run.events)
    assert run(rollout.ticker.tick()) is None
    assert (reports(rollout), shadow_moves(rollout), rollout.told) == ([], [], [])


def test_a_shadow_past_its_days_is_reported_as_too_few_runs_and_withdrawn() -> None:
    rule = dataclasses.replace(the_rule(shadow_runs=2), stage_max_days=10)
    # The shadow move two hours after the gate, which the days count from.
    moved_at = "2026-11-29T12:00:00.000Z"
    into_shadow = ShadowMove(
        stage="shadow", candidate=SECOND, approved_by=by_rule("gate_passed")
    )
    rollout = Rollout(*past_the_gate(), move(into_shadow, at=moved_at), rule=rule)
    rehearsed(rollout, (occurrence(13), ended()))
    # Ten days after the gate, and not yet after the shadow move.
    rollout.clock.wall = datetime(2026, 12, 9, 11, 0, tzinfo=UTC)
    assert run(rollout.ticker.tick()) is None
    assert reports(rollout) == []
    rollout.clock.wall = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    assert run(rollout.ticker.tick()) is None
    (made,) = reports(rollout)
    assert (made.body.within_limits, made.body.why) == (False, "too_few_runs")
    assert len(made.body.runs) == 2
    (moved,) = shadow_moves(rollout)
    assert isinstance(moved.body, WithdrawnMove)
    assert moved.body.why == "too_few_runs"
    assert rollout.told == [
        f"Candidate {SECOND[:8]} was taken off your jobs: it did not get enough"
        " runs in 10 days. Nothing else changed."
    ]


def test_a_report_left_by_a_kill_gets_its_move_at_the_next_tick() -> None:
    within = report(SECOND, "shadow")
    rollout = Rollout(*past_the_gate(), shadow(SECOND), within)
    assert run(rollout.ticker.tick()) is None
    assert reports(rollout) == [within]
    (moved,) = shadow_moves(rollout)
    assert isinstance(moved.body, ShareMove)
    assert moved.body.report == within.row_id
    assert rollout.told == [share_notice(SECOND, 200)]
    not_within = report(SECOND, "shadow", why="cost")
    withdrawn_by = Rollout(*past_the_gate(), shadow(SECOND), not_within)
    assert run(withdrawn_by.ticker.tick()) is None
    (moved,) = shadow_moves(withdrawn_by)
    assert isinstance(moved.body, WithdrawnMove)
    assert moved.body.why == "cost"
    assert withdrawn_by.told == [
        f"Candidate {SECOND[:8]} was taken off your jobs: its rehearsals cost"
        " more than 1.25 times as much as the real runs that finished. Nothing"
        " else changed."
    ]


def test_a_refused_report_is_logged_and_a_failed_store_ends_the_tick(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rollout = in_shadow(the_rule(shadow_runs=1))
    rehearsed(rollout, (occurrence(11), ended(reason="failed")))
    # Only the report is refused, so a move after it would be written.
    rollout.ledger.report_failure = Failure(
        kind="conflict", effect="none", message="Made-up refusal.", source="test"
    )
    with caplog.at_level(logging.WARNING):
        assert run(rollout.ticker.tick()) is None
    assert "The rollout's shadow report was refused: Made-up refusal." in caplog.text
    rollout.ledger.report_failure = GONE
    assert run(rollout.ticker.tick()) == GONE
    rollout.ledger.report_failure = None
    assert (reports(rollout), shadow_moves(rollout), rollout.told) == ([], [], [])
