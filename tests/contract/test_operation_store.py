"""The promises of OperationStore, against every operation store.

Its rows are made by the act store, in the act's own transaction, so each
test makes them through it. It is SQLite, alone and inside its scrubbing
store.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.redacting import (
    RedactingActStore,
    RedactingOperationStore,
    Redaction,
)
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteOperationStore,
)
from lamplighter.ports import (
    ActChange,
    ActStore,
    Failure,
    FolderRow,
    OperationEnd,
    OperationRow,
    OperationStart,
    OperationStore,
    Secret,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, failure_of, opened, run

LIMIT = 2_000
LATER = "2026-11-26T07:40:00.000Z"
SECRET = Secret("anthropic", "made-up-operation-secret-5b2f8e0c91d4a637")


@dataclass
class World:
    """The act store that makes rows, and the store that keeps them."""

    acts: ActStore
    operations: OperationStore
    connection: sqlite3.Connection


@pytest.fixture(params=["sqlite", "redacting"])
def world(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    acts: ActStore = SqliteActStore(connection, FakeClock(), LIMIT)
    operations: OperationStore = SqliteOperationStore(connection, LIMIT)
    if request.param == "redacting":
        redaction = Redaction((SECRET,), lambda _s, _n: None)
        acts = RedactingActStore(acts, redaction)
        operations = RedactingOperationStore(operations, redaction)
    yield World(acts, operations, connection)
    connection.close()


def start(operation_id: str = "op-1", at: str = AT) -> OperationStart:
    return OperationStart(
        operation_id=operation_id,
        started_by="memory.test",
        started_at=at,
        params={"fact": "f-1"},
        session_id="sess-a",
    )


def started(world: World, *starts: OperationStart) -> None:
    pos = run(world.acts.save(None, ActChange(operations=starts)))
    assert isinstance(pos, int), pos


def row(world: World, operation_id: str = "op-1") -> OperationRow:
    found = run(world.operations.get(operation_id))
    assert isinstance(found, OperationRow), found
    return found


DONE = OperationEnd(state="done", at=LATER, result={"passed": 3})
FAILED = OperationEnd(
    state="failed",
    at=LATER,
    failure=Failure(
        kind="timeout", effect="none", message="It took too long.", source="t"
    ),
)


# --- long work


def test_new_work_is_running_with_what_started_it(world: World) -> None:
    started(world, start())
    assert row(world) == OperationRow(
        operation_id="op-1",
        started_by="memory.test",
        state="running",
        started_at=AT,
        params={"fact": "f-1"},
        session_id="sess-a",
    )


def test_work_never_saved_is_none_and_cannot_move(world: World) -> None:
    assert run(world.operations.get("op-9")) is None
    assert failure_of(run(world.operations.progress("op-9", 1, 2, "x"))).kind == (
        "invalid_input"
    )
    assert failure_of(run(world.operations.end("op-9", DONE))).kind == "invalid_input"


def test_every_row_is_given_oldest_first(world: World) -> None:
    started(world, start("op-b", LATER), start("op-a", LATER), start("op-c", AT))
    rows = run(world.operations.all())
    assert not isinstance(rows, Failure), rows
    assert [r.operation_id for r in rows] == ["op-c", "op-a", "op-b"]


def test_progress_is_saved_while_the_work_runs(world: World) -> None:
    started(world, start())
    assert run(world.operations.progress("op-1", 2, 5, "Checking fact 2.")) is None
    found = row(world)
    assert (found.done, found.of, found.line) == (2, 5, "Checking fact 2.")


@pytest.mark.parametrize("ending", [DONE, FAILED], ids=["done", "failed"])
def test_work_ends_once_and_its_repeat_changes_nothing(
    world: World, ending: OperationEnd
) -> None:
    started(world, start())
    assert run(world.operations.end("op-1", ending)) is None
    assert run(world.operations.end("op-1", ending)) is None
    found = row(world)
    assert (found.state, found.ended_at) == (ending.state, LATER)
    assert (found.result, found.failure) == (ending.result, ending.failure)


def test_work_that_ended_cannot_end_another_way_or_move_on(world: World) -> None:
    started(world, start())
    run(world.operations.end("op-1", DONE))
    assert failure_of(run(world.operations.end("op-1", FAILED))).kind == "conflict"
    other = OperationEnd(state="done", at=LATER, result={"passed": 4})
    assert failure_of(run(world.operations.end("op-1", other))).kind == "conflict"
    assert failure_of(run(world.operations.progress("op-1", 1, 1, None))).kind == (
        "conflict"
    )
    assert row(world).result == {"passed": 3}


def test_a_new_start_fails_the_work_left_running(world: World) -> None:
    started(world, start("op-1"), start("op-2"))
    run(world.operations.end("op-2", DONE))
    assert run(world.operations.fail_running(LATER)) == 1
    cut = row(world, "op-1")
    assert (cut.state, cut.ended_at) == ("failed", LATER)
    assert cut.failure is not None and cut.failure.kind == "cancelled"
    assert row(world, "op-2").state == "done"
    assert run(world.operations.fail_running(LATER)) == 0


def test_ended_work_before_a_time_is_dropped_and_running_work_stays(
    world: World,
) -> None:
    started(world, start("op-1"), start("op-2"), start("op-3"), start("op-4"))
    run(world.operations.end("op-1", OperationEnd(state="done", at=AT)))
    run(world.operations.end("op-2", OperationEnd(state="cancelled", at=AT)))
    run(world.operations.end("op-3", DONE))
    # Ended at AT: before LATER goes, at LATER stays.
    assert run(world.operations.drop_ended_before(LATER)) == 2
    assert run(world.operations.get("op-1")) is None
    assert run(world.operations.get("op-2")) is None
    assert row(world, "op-3").state == "done"
    # Running work stays however old it is.
    assert run(world.operations.drop_ended_before("2099-01-01T00:00:00.000Z")) == 1
    assert row(world, "op-4").state == "running"


def test_a_drop_before_a_time_not_in_the_saved_form_is_refused(world: World) -> None:
    started(world, start())
    run(world.operations.end("op-1", DONE))
    found = run(world.operations.drop_ended_before("yesterday"))
    assert failure_of(found).kind == "invalid_input"
    assert row(world).state == "done"


def test_a_cancel_asked_is_noted_on_running_work_only(world: World) -> None:
    started(world, start("op-1"), start("op-2"))
    run(world.operations.end("op-2", DONE))
    change = ActChange(cancel_asked=("op-1", "op-2"))
    assert isinstance(run(world.acts.save(None, change)), int)
    assert row(world, "op-1").cancel_asked
    assert not row(world, "op-2").cancel_asked
    unknown = run(world.acts.save(None, ActChange(cancel_asked=("op-9",))))
    assert failure_of(unknown).kind == "invalid_input"


def test_an_id_saved_twice_is_a_conflict(world: World) -> None:
    started(world, start())
    again = run(world.acts.save(None, ActChange(operations=(start(),))))
    assert failure_of(again).kind == "conflict"


BROKEN_ENDS = {
    "failed with no failure": OperationEnd(state="failed", at=LATER),
    "done with a failure": OperationEnd(state="done", at=LATER, failure=FAILED.failure),
    "cancelled with a result": OperationEnd(state="cancelled", at=LATER, result=1),
    "a time not in the saved form": OperationEnd(state="done", at="later"),
}


@pytest.mark.parametrize("ending", BROKEN_ENDS.values(), ids=BROKEN_ENDS.keys())
def test_an_end_that_breaks_its_rule_is_refused(
    world: World, ending: OperationEnd
) -> None:
    started(world, start())
    assert failure_of(run(world.operations.end("op-1", ending))).kind == (
        "invalid_input"
    )
    assert row(world).state == "running"


@pytest.mark.parametrize(
    ("done", "of"), [(-1, 3), (1, -1), (4, 3)], ids=["done", "of", "past the end"]
)
def test_counts_that_break_their_rule_are_refused(
    world: World, done: int, of: int
) -> None:
    started(world, start())
    refused = failure_of(run(world.operations.progress("op-1", done, of, None)))
    assert refused.kind == "invalid_input"


def test_a_line_or_result_over_the_size_limit_is_too_large(world: World) -> None:
    started(world, start())
    long = "x" * LIMIT
    assert failure_of(
        run(world.operations.progress("op-1", None, None, long))
    ).kind == ("too_large")
    big = OperationEnd(state="done", at=LATER, result=long)
    assert failure_of(run(world.operations.end("op-1", big))).kind == "too_large"


def test_a_cancelled_end_is_kept(world: World) -> None:
    started(world, start())
    cancelled = OperationEnd(state="cancelled", at=LATER)
    assert run(world.operations.end("op-1", cancelled)) is None
    assert row(world).state == "cancelled"


# --- secrets


def test_a_planted_secret_is_not_in_the_file(tmp_path: Path) -> None:
    # A made-up secret in long work's arguments, line, result and failure
    # (its words, its detail and its cause), and in a folder's name: each is
    # scrubbed before the file is written.
    connection = opened(tmp_path / "state.db")
    redaction = Redaction((SECRET,), lambda _s, _n: None)
    acts = RedactingActStore(SqliteActStore(connection, FakeClock(), LIMIT), redaction)
    operations = RedactingOperationStore(
        SqliteOperationStore(connection, LIMIT), redaction
    )
    secret = SECRET.reveal()
    first = OperationStart("op-1", "secret.scan", AT, {"look_for": secret})
    second = OperationStart("op-2", "secret.scan", AT, {})
    change = ActChange(
        operations=(first, second),
        folders=(FolderRow("fold-a", f"keys {secret}", AT),),
    )
    assert isinstance(run(acts.save(None, change)), int)
    assert run(operations.progress("op-1", 1, 2, f"found {secret}")) is None
    assert run(operations.end("op-1", OperationEnd("done", LATER, secret))) is None
    cause = Failure(kind="fatal", effect="none", message=f"was {secret}", source="t")
    failure = Failure(
        kind="fatal",
        effect="none",
        message=f"saw {secret}",
        source="t",
        detail={"stderr": f"key {secret}"},
        cause=cause,
    )
    assert (
        run(operations.end("op-2", OperationEnd("failed", LATER, None, failure)))
        is None
    )
    connection.close()
    stored = b"".join(path.read_bytes() for path in tmp_path.iterdir())
    assert secret.encode() not in stored


def test_saved_arguments_that_are_not_an_object_are_damage(world: World) -> None:
    started(world, start())
    world.connection.execute("UPDATE operations SET params = '[1]'")
    assert failure_of(run(world.operations.get("op-1"))).kind == "fatal"
