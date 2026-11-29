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
from lamplighter.app.rollout_ticker import (
    RolloutParts,
    RolloutTicker,
    code_changed_notice,
    shadow_notice,
)
from lamplighter.core import UPCASTERS, RolloutRule, rollout_rule, shadow_inbound
from lamplighter.ports import (
    SHADOW_CHANNEL,
    Approval,
    Event,
    Failure,
    MoveRow,
    OccurrenceRow,
    RolloutRow,
    ShadowMove,
    WithdrawnMove,
    job_session_id,
    rollout_state,
    shadow_session_id,
)
from tests.fake_clock import FakeClock
from tests.rollout_kit import (
    FIRST,
    OTHER_REVISION,
    REVISION,
    SECOND,
    candidate,
    gate_passed,
    override,
    shadow,
)
from tests.run_history import History
from tests.test_job_runs import row_of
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

    async def append(self, row: RolloutRow) -> Failure | None:
        if self.failure is not None:
            return self.failure
        return await super().append(row)


class Rollout:
    """A rollout ticker on in-memory stores."""

    def __init__(
        self,
        *rows: RolloutRow,
        revision: str = REVISION,
        rule: RolloutRule | Failure | None = None,
    ) -> None:
        self.ledger = Ledger(*rows)
        self.jobs = InMemoryJobLedger()
        self.inbox = InMemoryInbox(MOST)
        self.logs = Logs()
        self.told: list[str] = []
        clock = FakeClock()
        # The evening after the kit's shadow move, when its rows are due.
        clock.wall = datetime(2026, 11, 29, 20, 0, tzinfo=UTC)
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
                tell=self.tell,
            )
        )

    async def tell(self, text: str) -> None:
        self.told.append(text)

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
    assert rollout.told == [code_changed_notice(SECOND)]
    assert rollout.told[0] == (
        f"Candidate {SECOND[:8]} was taken off your jobs: the code changed since"
        f" its gate. Nothing else changed. lamplighter loop try {SECOND[:8]} runs"
        " the gate on the new code."
    )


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
    assert run(rollout.ticker.rehearse(row)) is None
    pending = run(rollout.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    assert entry.inbound == shadow_inbound(row, SECOND)
    assert entry.inbound.conversation == shadow_session_id(SECOND, row.key)
    # Asked again, as after a kill, it puts nothing new.
    assert run(rollout.ticker.rehearse(row)) is None
    assert rollout.rehearsed_keys() == [row.key]


def test_only_a_run_due_since_the_shadow_of_a_job_not_private_is_rehearsed() -> None:
    rollout = in_shadow()
    before = occurrence(9)
    private = occurrence(12, "private = true", 'channel = "terminal"')
    rollout.claimed(before, private)
    assert run(rollout.ticker.rehearse(before)) is None
    assert run(rollout.ticker.rehearse(private)) is None
    assert rollout.rehearsed_keys() == []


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
