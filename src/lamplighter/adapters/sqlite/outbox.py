"""The outbox on the store's SQLite file."""

import dataclasses
import sqlite3
from typing import Any, cast

from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    Clock,
    DeliveryReceipt,
    Failure,
    Outbound,
    OutboxRow,
    OutboxState,
    SentRow,
    as_saved,
    check_enqueue,
    check_give_up,
    check_receipt,
    from_stored,
    read_saved_json,
    saved_json,
    unknown_outbound,
    utc_text,
)

_SOURCE = "Outbox/sqlite"


class SqliteOutbox:
    """Keeps messages to send in the store's outbox table. Satisfies Outbox.

    It shares the connection that `open_database` gave, and runs each call as
    one transaction on the caller's thread, so calls never interleave. The
    lasting mark that a row may have gone out is the `maybe_duplicate`
    column, and nothing ever sets it back to 0. The native ids of each
    receipt are copied to their own table, keyed by channel and id, in the
    transaction that saves the receipt.
    """

    def __init__(
        self, connection: sqlite3.Connection, clock: Clock, max_record_bytes: int
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._max_record_bytes = max_record_bytes

    async def enqueue(self, out: Outbound) -> None | Failure:
        """Save a message to send, or find the same one already saved."""
        refused = check_enqueue(out, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused
        at = utc_text(self._clock.now())
        return write(self._connection, _SOURCE, lambda c: insert_outbound(c, out, at))

    async def due(self) -> tuple[Outbound, ...] | Failure:
        """Give every message still waiting to be sent, oldest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                "SELECT outbox_id, state, maybe_duplicate, outbound FROM outbox"
                " WHERE state IN ('pending', 'sending') ORDER BY outbox_id"
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        found: list[Outbound] = []
        for outbox_id, state, mark, text in rows:
            try:
                out = _read_outbound(text)
            except ValueError:
                return damaged(f"The outbox row {outbox_id} does not fit.", _SOURCE)
            maybe = state == "sending" or bool(mark)
            found.append(dataclasses.replace(out, maybe_duplicate=maybe))
        return tuple(found)

    async def start_send(self, out_id: str) -> None | Failure:
        """Save that a send of this row is about to begin."""

        def body(connection: sqlite3.Connection) -> None | Failure:
            state = _state(connection, out_id)
            if state is None:
                return unknown_outbound(out_id, _SOURCE)
            if state in _END_STATES:
                return _ended(state)
            # A row found in "sending" was being sent when a process died.
            connection.execute(
                "UPDATE outbox SET maybe_duplicate = CASE WHEN state = 'sending'"
                " THEN 1 ELSE maybe_duplicate END, state = 'sending'"
                " WHERE out_id = ?",
                (out_id,),
            )
            return None

        return write(self._connection, _SOURCE, body)

    async def mark_sent(self, out_id: str, receipt: DeliveryReceipt) -> None | Failure:
        """Save that the row was sent, with the channel's receipt."""
        refused = check_receipt(receipt, _SOURCE)
        if refused is not None:
            return refused
        at = utc_text(self._clock.now())
        return write(
            self._connection, _SOURCE, lambda c: mark_row_sent(c, out_id, receipt, at)
        )

    async def mark_failed(self, out_id: str, failure: Failure) -> None | Failure:
        """Save that a send failed, so the row is tried again later."""
        text = saved_json(failure)
        mark = 0 if failure.effect == "none" else 1

        def body(connection: sqlite3.Connection) -> None | Failure:
            state = _state(connection, out_id)
            if state is None:
                return unknown_outbound(out_id, _SOURCE)
            if state in _END_STATES:
                return _ended(state)
            connection.execute(
                "UPDATE outbox SET state = 'pending', last_failure = ?,"
                " maybe_duplicate = MAX(maybe_duplicate, ?) WHERE out_id = ?",
                (text, mark, out_id),
            )
            return None

        return write(self._connection, _SOURCE, body)

    async def give_up(self, out_id: str, reason: str) -> None | Failure:
        """Save that the channel will never take this message, and why."""
        refused = check_give_up(reason, _SOURCE)
        if refused is not None:
            return refused

        def body(connection: sqlite3.Connection) -> None | Failure:
            row = connection.execute(
                "SELECT state, reason FROM outbox WHERE out_id = ?", (out_id,)
            ).fetchone()
            if row is None:
                return unknown_outbound(out_id, _SOURCE)
            if tuple(row) == ("given_up", reason):
                return None
            if row[0] != "sending":
                return _conflict(f"A {row[0]} message cannot be given up.")
            connection.execute(
                "UPDATE outbox SET state = 'given_up', reason = ? WHERE out_id = ?",
                (reason, out_id),
            )
            return None

        return write(self._connection, _SOURCE, body)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the message the channel showed with this id."""
        return read(
            self._connection,
            _SOURCE,
            lambda connection: _one(
                connection,
                "SELECT session_id FROM sent_native_ids"
                " WHERE channel = ? AND native_id = ?",
                (channel, native_id),
            ),
        )

    async def session_of_approval(self, approval_id: str) -> str | None | Failure:
        """Give the session of the approval request with this id."""
        return read(
            self._connection,
            _SOURCE,
            lambda connection: _one(
                connection,
                "SELECT session_id FROM outbox WHERE approval_id = ?"
                " ORDER BY outbox_id LIMIT 1",
                (approval_id,),
            ),
        )

    async def rows_of(self, session_id: str) -> tuple[OutboxRow, ...] | Failure:
        """Give where each message of the session stands, oldest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_ROW_COLUMNS} FROM outbox"
                " WHERE session_id = ? ORDER BY outbox_id",
                (session_id,),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        found: list[OutboxRow] = []
        for row in rows:
            read_row = _outbox_row(row)
            if isinstance(read_row, Failure):
                return read_row
            found.append(read_row)
        return tuple(found)

    async def sent_between(self, start: str, end: str) -> tuple[SentRow, ...] | Failure:
        """Give each message sent from `start` up to `end`, and its channel."""
        # Only a row marked sent has a time sent.
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_ROW_COLUMNS}, receipt FROM outbox"
                " WHERE sent_at >= ? AND sent_at < ?"
                " ORDER BY sent_at, outbox_id",
                (start, end),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        found: list[SentRow] = []
        for row in rows:
            sent = _sent_row(row)
            if isinstance(sent, Failure):
                return sent
            found.append(sent)
        return tuple(found)

    async def row(self, out_id: str) -> OutboxRow | None | Failure:
        """Give where one message stands, or None when it was never enqueued."""
        found = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_ROW_COLUMNS} FROM outbox WHERE out_id = ?",
                (out_id,),
            ).fetchone(),
        )
        if isinstance(found, Failure) or found is None:
            return found
        return _outbox_row(found)


# The columns `_outbox_row` reads, in its order.
_ROW_COLUMNS = "out_id, session_id, state, reason, enqueued_at, sent_at, outbound"


def _outbox_row(row: tuple[Any, ...]) -> OutboxRow | Failure:
    out_id, session_id, state, reason, enqueued_at, sent_at, text = row
    # The place is kept only inside the saved message.
    try:
        out = _read_outbound(text)
    except ValueError:
        return damaged(f"The outbox row {out_id} does not fit.", _SOURCE)
    return OutboxRow(
        out_id=out_id,
        session_id=session_id,
        state=cast(OutboxState, state),
        reason=reason,
        enqueued_at=enqueued_at,
        sent_at=sent_at,
        place=out.place,
    )


_END_STATES = ("sent", "given_up")


def insert_outbound(
    connection: sqlite3.Connection, out: Outbound, at: str
) -> None | Failure:
    """Save a checked message to send, or find the same one already saved.

    It runs inside a transaction the caller holds. Another message under
    the same out id is `conflict`. Every writer of outbox rows in this
    package uses it, so each row is made one way.
    """
    row = connection.execute(
        "SELECT outbound FROM outbox WHERE out_id = ?", (out.out_id,)
    ).fetchone()
    if row is None:
        approval_id = None if out.approval is None else out.approval.approval_id
        connection.execute(
            "INSERT INTO outbox (out_id, session_id, v, state, outbound,"
            " enqueued_at, approval_id) VALUES (?, ?, ?, 'pending', ?, ?, ?)",
            (out.out_id, out.session_id, out.v, saved_json(out), at, approval_id),
        )
        return None
    if _read_outbound(row[0]) == as_saved(Outbound, out):
        return None
    return _conflict("Another message is saved under this out_id.")


def mark_open_row_sent(
    connection: sqlite3.Connection, out_id: str, receipt: DeliveryReceipt, at: str
) -> None | Failure:
    """Mark a row sent if it is still pending or being sent, as of `at`.

    It runs inside a transaction the caller holds. A row already sent or
    given up is left as it is, since a client's receipt can come after
    another client's, or after the sender's own. A row never enqueued is
    `invalid_input`.
    """
    state = _state(connection, out_id)
    if state is None:
        return unknown_outbound(out_id, _SOURCE)
    if state in _END_STATES:
        return None
    return mark_row_sent(connection, out_id, receipt, at)


def mark_row_sent(
    connection: sqlite3.Connection, out_id: str, receipt: DeliveryReceipt, at: str
) -> None | Failure:
    """Mark a row sent with a checked receipt, as of `at`.

    It runs inside a transaction the caller holds. Marking a row sent again
    with the same receipt changes nothing; with another it is `conflict`.
    Every writer that marks a row sent in this package uses it.
    """
    row = connection.execute(
        "SELECT state, receipt, session_id FROM outbox WHERE out_id = ?",
        (out_id,),
    ).fetchone()
    if row is None:
        return unknown_outbound(out_id, _SOURCE)
    state, saved, session_id = row
    if state == "sent":
        if _read_receipt(saved) == as_saved(DeliveryReceipt, receipt):
            return None
        return _conflict("The message was already sent with another receipt.")
    if state == "given_up":
        return _ended(state)
    connection.execute(
        "UPDATE outbox SET state = 'sent', receipt = ?, sent_at = ? WHERE out_id = ?",
        (saved_json(receipt), at, out_id),
    )
    # A native id already saved for another row fails the insert, and the
    # whole transaction with it, as `conflict`.
    connection.executemany(
        "INSERT INTO sent_native_ids (channel, native_id, out_id, session_id)"
        " VALUES (?, ?, ?, ?)",
        [
            (receipt.channel, native_id, out_id, session_id)
            for native_id in receipt.native_ids
        ],
    )
    return None


def _one(
    connection: sqlite3.Connection, query: str, values: tuple[str, ...]
) -> str | None:
    row = connection.execute(query, values).fetchone()
    return None if row is None else row[0]


def _ended(state: str) -> Failure:
    word = "sent" if state == "sent" else "given up"
    return _conflict(f"The message was already {word}.")


def _state(connection: sqlite3.Connection, out_id: str) -> str | None:
    row = connection.execute(
        "SELECT state FROM outbox WHERE out_id = ?", (out_id,)
    ).fetchone()
    return None if row is None else row[0]


def _read_outbound(text: str) -> Outbound:
    return from_stored(Outbound, read_saved_json(text))


def _sent_row(row: tuple[Any, ...]) -> SentRow | Failure:
    read_row = _outbox_row(row[:-1])
    if isinstance(read_row, Failure):
        return read_row
    try:
        receipt = _read_receipt(row[-1])
    except ValueError:
        return damaged(
            f"The receipt of outbox row {read_row.out_id} does not fit.", _SOURCE
        )
    return SentRow(read_row, receipt.channel)


def _read_receipt(text: str) -> DeliveryReceipt:
    return from_stored(DeliveryReceipt, read_saved_json(text))


def _conflict(message: str) -> Failure:
    return Failure(kind="conflict", effect="none", message=message, source=_SOURCE)
