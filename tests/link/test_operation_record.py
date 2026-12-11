"""Long work as a client reads it: the record, the failure, the list and its mark."""

from datetime import timedelta

from lamplighter.core.link import (
    ENDED_SHOWN,
    error_of,
    operation_of,
    operations_listed,
    operations_mark,
)
from lamplighter.ports import Failure, OperationRow
from lamplighter.ports import owner_records as records
from lamplighter.ports.operation_store import OperationState
from tests.fake_clock import START

STARTED = "2026-11-26T07:00:00.000Z"
CUT_OFF = Failure(
    kind="cancelled",
    effect="unknown",
    message="The service stopped before this work ended. Start it again.",
    source="sqlite_operation_store",
    detail={"path": "/made/up/state.db"},
)


def _row(
    operation_id: str, state: OperationState = "running", ended_at: str | None = None
) -> OperationRow:
    return OperationRow(
        operation_id=operation_id,
        started_by="memory.test",
        state=state,
        started_at=STARTED,
        params={},
        ended_at=ended_at,
    )


def test_a_row_reads_as_the_record_with_its_line_marked() -> None:
    row = OperationRow(
        operation_id="op-1",
        started_by="memory.test",
        state="running",
        started_at=STARTED,
        params={"fact": "f-1"},
        done=2,
        of=5,
        line="Checking\tfact 2.",
    )
    found = operation_of(row)
    assert (found.id, found.started_by, found.state) == (
        "op-1",
        "memory.test",
        "running",
    )
    assert (found.done, found.of, found.failure, found.result) == (2, 5, None, None)
    assert found.line is not None
    assert (found.line.text, found.line.source) == ("Checking\tfact 2.", "harness")
    # The tab is a character a reader could miss.
    assert [(u.start, u.name) for u in found.line.unseen] == [(8, "U+0009")]


def test_work_cut_off_by_a_stop_fails_with_its_kind_and_no_detail() -> None:
    found = error_of(CUT_OFF)
    assert (found.kind, found.effect, found.reason, found.detail) == (
        "cancelled",
        "unknown",
        "service_fault",
        None,
    )
    assert found.message.text == CUT_OFF.message


def test_a_refusal_s_reason_is_given_back_and_an_unknown_one_is_not() -> None:
    kept = Failure(
        kind="unavailable",
        effect="none",
        message="The model on this Mac is not up.",
        source="long_work",
        detail={"reason": "local_model_down"},
    )
    assert error_of(kept).reason == "local_model_down"
    made_up = Failure(
        kind="unavailable",
        effect="none",
        message="Made up.",
        source="long_work",
        detail={"reason": "no_such_reason"},
    )
    assert error_of(made_up).reason == "service_fault"


def test_the_list_keeps_running_work_and_work_ended_within_a_day() -> None:
    now = START
    edge = (now - ENDED_SHOWN).strftime("%Y-%m-%dT%H:%M:%S.") + "345Z"
    just_out = (now - ENDED_SHOWN - timedelta(milliseconds=1)).strftime(
        "%Y-%m-%dT%H:%M:%S."
    ) + "344Z"
    rows = (
        _row("op-a", "done", just_out),
        _row("op-b", "failed", edge),
        _row("op-c"),
        _row("op-d", "cancelled", "2026-11-26T07:30:00.000Z"),
    )
    listed = operations_listed(rows, now)
    # The store's order, oldest first, turned round.
    assert [row.operation_id for row in listed] == ["op-d", "op-c", "op-b"]


def test_the_mark_moves_when_work_ends_or_leaves_and_not_otherwise() -> None:
    running = (_row("op-1"), _row("op-2"))
    same = (_row("op-1"), _row("op-2"))
    ended = (_row("op-1"), _row("op-2", "done", "2026-11-26T07:30:00.000Z"))
    left = (_row("op-1"),)
    marks = {operations_mark(rows) for rows in (running, ended, left)}
    assert operations_mark(running) == operations_mark(same)
    assert len(marks) == 3


def test_an_operation_record_carries_a_done_result() -> None:
    row = OperationRow(
        operation_id="op-1",
        started_by="memory.test",
        state="done",
        started_at=STARTED,
        params={},
        ended_at="2026-11-26T07:30:00.000Z",
        result={"passed": 3},
    )
    assert operation_of(row) == records.Operation(
        id="op-1",
        started_by="memory.test",
        state="done",
        started_at=STARTED,
        ended_at="2026-11-26T07:30:00.000Z",
        result={"passed": 3},
    )
