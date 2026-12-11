"""Rows of long work the owner link starts, kept in SQLite."""

import sqlite3
from typing import Any, cast

from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    Failure,
    OperationEnd,
    OperationRow,
    OperationStart,
    OperationState,
    check_drop_before,
    check_ending,
    check_progress,
    from_stored,
    read_saved_json,
    saved_json,
)

_SOURCE = "OperationStore/sqlite"
_COLUMNS = (
    "operation_id, started_by, state, started_at, params, session_id, ended_at,"
    " done, of, line, failure, result, cancel_asked, v"
)
# What a piece of work that a kill cut off ends with: part of it may have
# happened, so its effect is not known.
_CUT_OFF = Failure(
    kind="cancelled",
    effect="unknown",
    message="The service stopped before this work ended. Start it again.",
    source=_SOURCE,
)


class SqliteOperationStore:
    """Keeps the `operations` table, whose rows the act store makes.

    Satisfies OperationStore.
    """

    def __init__(self, connection: sqlite3.Connection, max_record_bytes: int) -> None:
        """Keep rows through `connection`, each value within `max_record_bytes`."""
        self._connection = connection
        self._max_record_bytes = max_record_bytes

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        """Give the row of one piece of work, or None."""
        row = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_COLUMNS} FROM operations WHERE operation_id = ?",
                (operation_id,),
            ).fetchone(),
        )
        if row is None or isinstance(row, Failure):
            return row
        return _row_of(row)

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        """Give every row, oldest first, then by id."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_COLUMNS} FROM operations ORDER BY started_at, operation_id"
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        found: list[OperationRow] = []
        for row in rows:
            made = _row_of(row)
            if isinstance(made, Failure):
                return made
            found.append(made)
        return tuple(found)

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        """Save how far a running piece of work has come."""
        refused = check_progress(done, of, line, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused

        def body(c: sqlite3.Connection) -> None | Failure:
            state = _state(c, operation_id)
            if isinstance(state, Failure):
                return state
            if state != "running":
                return _conflict(f"The work {operation_id} has ended.")
            c.execute(
                "UPDATE operations SET done = ?, of = ?, line = ?"
                " WHERE operation_id = ?",
                (done, of, line, operation_id),
            )
            return None

        return write(self._connection, _SOURCE, body)

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        """Save how a piece of work ended, once."""
        refused = check_ending(ending, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused
        failure = _saved_or_none(ending.failure)
        result = saved_json(ending.result)

        def body(c: sqlite3.Connection) -> None | Failure:
            state = _state(c, operation_id)
            if isinstance(state, Failure):
                return state
            if state != "running":
                return _ended_before(c, operation_id, ending)
            c.execute(
                "UPDATE operations SET state = ?, ended_at = ?, failure = ?, result = ?"
                " WHERE operation_id = ?",
                (ending.state, ending.at, failure, result, operation_id),
            )
            return None

        return write(self._connection, _SOURCE, body)

    async def fail_running(self, at: str) -> int | Failure:
        """Fail every piece of work still running, as a new process's start does."""
        refused = check_ending(
            OperationEnd(state="failed", at=at, failure=_CUT_OFF),
            self._max_record_bytes,
            _SOURCE,
        )
        if refused is not None:
            return refused
        return write(
            self._connection,
            _SOURCE,
            lambda c: (
                c.execute(
                    "UPDATE operations SET state = 'failed', ended_at = ?, failure = ?,"
                    " result = 'null' WHERE state = 'running'",
                    (at, saved_json(_CUT_OFF)),
                ).rowcount
            ),
        )

    async def drop_ended_before(self, at: str) -> int | Failure:
        """Remove the rows of work that ended before `at`; give how many went."""
        refused = check_drop_before(at, _SOURCE)
        if refused is not None:
            return refused
        return write(
            self._connection,
            _SOURCE,
            lambda c: (
                c.execute(
                    "DELETE FROM operations WHERE state != 'running' AND ended_at < ?",
                    (at,),
                ).rowcount
            ),
        )


def start_operations(
    connection: sqlite3.Connection, starts: tuple[OperationStart, ...]
) -> None:
    """Save each checked piece of work as `running`, inside the caller's transaction.

    An id already saved fails the insert, and the whole transaction with
    it, as `conflict`. Every writer of new rows in this package uses it.
    """
    connection.executemany(
        "INSERT INTO operations (operation_id, started_by, state, started_at,"
        " params, session_id, v) VALUES (?, ?, 'running', ?, ?, ?, 1)",
        [
            (
                s.operation_id,
                s.started_by,
                s.started_at,
                saved_json(s.params),
                s.session_id,
            )
            for s in starts
        ],
    )


def ask_cancel(connection: sqlite3.Connection, operation_id: str) -> Failure | None:
    """Note that you asked to cancel a piece of work, inside the caller's transaction.

    Work that has ended stays as it is, since there is nothing to cancel.
    """
    state = _state(connection, operation_id)
    if isinstance(state, Failure):
        return state
    if state == "running":
        connection.execute(
            "UPDATE operations SET cancel_asked = 1 WHERE operation_id = ?",
            (operation_id,),
        )
    return None


def _state(c: sqlite3.Connection, operation_id: str) -> str | Failure:
    row = c.execute(
        "SELECT state FROM operations WHERE operation_id = ?", (operation_id,)
    ).fetchone()
    if row is None:
        return Failure(
            kind="invalid_input",
            effect="none",
            message=f"No work has the id {operation_id}.",
            source=_SOURCE,
        )
    return row[0]


def _ended_before(
    c: sqlite3.Connection, operation_id: str, ending: OperationEnd
) -> None | Failure:
    # Ending work again the same way is a repeat of the first end.
    state, failure, result = c.execute(
        "SELECT state, failure, result FROM operations WHERE operation_id = ?",
        (operation_id,),
    ).fetchone()
    try:
        same = (
            state == ending.state
            and _plain(failure) == _plain(_saved_or_none(ending.failure))
            and _plain(result) == _plain(saved_json(ending.result))
        )
    except ValueError:
        return damaged(f"The work {operation_id} does not fit.", _SOURCE)
    return None if same else _conflict(f"The work {operation_id} has ended already.")


def _saved_or_none(failure: Failure | None) -> str | None:
    return None if failure is None else saved_json(failure)


def _plain(text: str | None) -> object:
    # Saved JSON is compared as values, so key order or spacing never differ.
    return None if text is None else read_saved_json(text)


def _row_of(row: tuple[Any, ...]) -> OperationRow | Failure:
    (operation_id, started_by, state, started_at, params, session_id, ended_at) = row[
        :7
    ]
    done, of, line, failure, result, cancel_asked, v = row[7:]
    try:
        saved_params = read_saved_json(params)
        if not isinstance(saved_params, dict):
            raise ValueError("The arguments are not an object.")
        return OperationRow(
            operation_id=operation_id,
            started_by=started_by,
            state=cast(OperationState, state),
            started_at=started_at,
            params=saved_params,
            session_id=session_id,
            ended_at=ended_at,
            done=done,
            of=of,
            line=line,
            failure=None
            if failure is None
            else from_stored(Failure, read_saved_json(failure)),
            result=None if result is None else read_saved_json(result),
            cancel_asked=bool(cancel_asked),
            v=v,
        )
    except ValueError:
        return damaged(f"The work {operation_id} does not fit.", _SOURCE)


def _conflict(message: str) -> Failure:
    return Failure(kind="conflict", effect="none", message=message, source=_SOURCE)
