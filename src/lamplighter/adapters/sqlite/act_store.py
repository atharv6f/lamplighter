"""Your acts, each saved in one SQLite transaction with the change it makes."""

import sqlite3
from collections.abc import Sequence
from functools import partial

from lamplighter.adapters.sqlite.artifact_sends import (
    add_artifact_send,
    settle_artifact_send,
)
from lamplighter.adapters.sqlite.change_store import insert_changes
from lamplighter.adapters.sqlite.conversations import put_current
from lamplighter.adapters.sqlite.deleted_things import (
    empty,
    is_deleted,
    restore,
    set_aside,
)
from lamplighter.adapters.sqlite.disk_folder_store import save_disk_folders
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.event_log import head_pos, insert_events, last_seq
from lamplighter.adapters.sqlite.folder_store import save_folders
from lamplighter.adapters.sqlite.inbox import insert_inbound
from lamplighter.adapters.sqlite.job_ledger import insert_occurrences
from lamplighter.adapters.sqlite.job_store import put_job, remove_job
from lamplighter.adapters.sqlite.operation_store import ask_cancel, start_operations
from lamplighter.adapters.sqlite.outbox import insert_outbound, mark_open_row_sent
from lamplighter.adapters.sqlite.put_off_store import save_put_off
from lamplighter.adapters.sqlite.retention import has_waiting_message, remove_session
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    ActChange,
    Clock,
    Failure,
    Hold,
    JobNotRunning,
    LogUnchanged,
    NewEvent,
    NoEventWithId,
    NoMessageWaiting,
    OutboxRowOpen,
    RunOpen,
    SavedAct,
    SavedProof,
    ThingName,
    check_act,
    check_append,
    check_change,
    check_drop_before,
    from_stored,
    read_saved_json,
    saved_json,
    service_session_id,
    side_log_id,
    utc_text,
)

_SOURCE = "ActStore/sqlite"

# A session's newest run mark and its run, read back from the session's
# newest event, which is near when a run is open.
_NEWEST_RUN_MARK = (
    "SELECT type, run_id FROM events WHERE session_id = ?"
    " AND type IN ('run_started', 'run_end') ORDER BY seq DESC LIMIT 1"
)

# One remembered act's columns, in the order `_INSERT_ACT` names them.
_ACT_COLUMNS = "request_id, call, args_hash, result, proof, session_id, saved_at, v"
_INSERT_ACT = (
    f"INSERT INTO act_requests ({_ACT_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)


class SqliteActStore:
    """Writes an act's change into the store's own tables. Satisfies ActStore.

    Each kind of row is written by the same function that table's own
    adapter uses, so a row made here cannot differ from one made there.
    """

    def __init__(
        self, connection: sqlite3.Connection, clock: Clock, max_record_bytes: int
    ) -> None:
        """Write through `connection`; `clock` stamps outbox rows."""
        self._connection = connection
        self._clock = clock
        self._max_record_bytes = max_record_bytes

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        """Save the change and the act in one transaction; give the newest position."""
        refused = check_change(change, self._max_record_bytes, _SOURCE)
        if refused is None and act is not None:
            refused = check_act(act, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused
        at = utc_text(self._clock.now())

        def body(c: sqlite3.Connection) -> int | Failure:
            if act is not None:
                seen = _seen_before(c, act)
                if seen is not None:
                    return seen
            written = self._write_change(c, change, at)
            if written is not None:
                return written
            if act is not None:
                c.execute(_INSERT_ACT, _act_values(act))
            return head_pos(c)

        return write(self._connection, _SOURCE, body)

    async def note(self, act: SavedAct) -> int | Failure:
        """Save an act whose change was already made; give the newest position."""
        refused = check_act(act, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused

        def body(c: sqlite3.Connection) -> int | Failure:
            seen = _seen_before(c, act)
            if seen is not None:
                return seen
            c.execute(_INSERT_ACT, _act_values(act))
            return head_pos(c)

        return write(self._connection, _SOURCE, body)

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        """Give the act saved under the request id, or None."""
        row = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_ACT_COLUMNS} FROM act_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone(),
        )
        if row is None or isinstance(row, Failure):
            return row
        return _act_of(row)

    async def drop_before(self, at: str) -> int | Failure:
        """Remove the acts saved before `at`, and give how many went."""
        refused = check_drop_before(at, _SOURCE)
        if refused is not None:
            return refused
        return write(
            self._connection,
            _SOURCE,
            lambda c: (
                c.execute("DELETE FROM act_requests WHERE saved_at < ?", (at,)).rowcount
            ),
        )

    def _write_change(
        self, c: sqlite3.Connection, change: ActChange, at: str
    ) -> Failure | None:
        broken = _broken_hold(c, change.holds)
        if broken is not None:
            return broken
        refused = _write_deleted(c, change, at)
        if refused is not None:
            return refused
        refused = self._write_events(c, change)
        if refused is not None:
            return refused
        for inbound in change.accept:
            insert_inbound(c, inbound)
        for inbox_id in change.take_back:
            refused = _take_back(c, inbox_id)
            if refused is not None:
                return refused
        for out in change.enqueue:
            refused = insert_outbound(c, out, at)
            if refused is not None:
                return refused
        return self._write_last(c, change, at)

    def _write_events(self, c: sqlite3.Connection, change: ActChange) -> Failure | None:
        for part in change.side_logs:
            if is_deleted(c, ThingName("chat", part.session_id)):
                return _conflict("deleted", "The session was deleted.")
            refused = self._append(c, side_log_id(part.session_id), part.events)
            if refused is not None:
                return refused
        service = change.service
        if service is None:
            return None
        stream = service_session_id()
        first = () if last_seq(c, stream) else (service.started,)
        return self._append(c, stream, (*first, *service.events))

    def _append(
        self, c: sqlite3.Connection, stream: str, events: Sequence[NewEvent]
    ) -> Failure | None:
        # The seq is read here, inside the transaction, because a command at
        # the Mac can write the service's session from its own process.
        newest = last_seq(c, stream)
        refused = check_append(stream, events, newest, self._max_record_bytes, _SOURCE)
        if refused is not None:
            return refused
        insert_events(c, stream, newest, events)
        return None

    def _write_last(
        self, c: sqlite3.Connection, change: ActChange, at: str
    ) -> None | Failure:
        if change.mark_sent is not None:
            sent = mark_open_row_sent(
                c, change.mark_sent.out_id, change.mark_sent.receipt, at
            )
            if sent is not None:
                return sent
        current = change.current
        if current is not None:
            put_current(c, current.channel, current.conversation, current.session_id)
        return _write_rows(c, change, at)


def _write_deleted(c: sqlite3.Connection, change: ActChange, at: str) -> Failure | None:
    if change.delete is not None:
        refused = remove_session(c, change.delete)
        if refused is not None:
            return refused
    for thing in change.set_aside:
        set_aside(c, thing)
    steps = (
        *(partial(restore, c, name) for name in change.restore),
        *(partial(empty, c, name, at) for name in change.empty),
    )
    return next(filter(None, (step() for step in steps)), None)


def _write_rows(c: sqlite3.Connection, change: ActChange, at: str) -> Failure | None:
    save_folders(c, change.folders)
    insert_changes(c, change.changes)
    save_put_off(c, change.put_off, change.bring_back, at)
    save_disk_folders(c, change.open_on_disk, change.close_on_disk)
    if change.send is not None:
        add_artifact_send(c, change.send)
    if change.settle is not None:
        settle_artifact_send(c, *change.settle)
    # A due time skipped twice is skipped once.
    c.executemany(
        "INSERT INTO job_skips (job_id, due_at, saved_at, v) VALUES (?, ?, ?, 1)"
        " ON CONFLICT (job_id, due_at) DO NOTHING",
        [(skip.job_id, skip.due_at, at) for skip in change.skips],
    )
    refused = _change_jobs(c, change, at)
    if refused is not None:
        return refused
    if change.ledger_row is not None:
        insert_occurrences(c, (change.ledger_row,))
    start_operations(c, change.operations)
    for operation_id in change.cancel_asked:
        refused = ask_cancel(c, operation_id)
        if refused is not None:
            return refused
    return None


def _change_jobs(c: sqlite3.Connection, change: ActChange, at: str) -> Failure | None:
    if change.put_job is not None:
        refused = put_job(c, change.put_job, at)
        if refused is not None:
            return refused
    return None if change.remove_job is None else remove_job(c, change.remove_job, at)


def _seen_before(c: sqlite3.Connection, act: SavedAct) -> int | Failure | None:
    # A request saved before writes nothing again: the same hash gives the
    # newest position, another hash is a client reusing an id.
    row = c.execute(
        "SELECT args_hash FROM act_requests WHERE request_id = ?", (act.request_id,)
    ).fetchone()
    if row is None:
        return None
    if row[0] == act.args_hash:
        return head_pos(c)
    return _conflict("same_request", "Another act is saved under this request id.")


def _broken_hold(c: sqlite3.Connection, holds: Sequence[Hold]) -> Failure | None:
    for hold in holds:
        if not _holds(c, hold):
            return _conflict(_hold_name(hold), f"This no longer holds: {hold}.")
    return None


def _holds(c: sqlite3.Connection, hold: Hold) -> bool:
    match hold:
        case NoEventWithId(session_id=session_id, event_id=event_id):
            found = c.execute(
                "SELECT 1 FROM events WHERE session_id = ? AND event_id = ?",
                (session_id, event_id),
            ).fetchone()
            return found is None
        case NoMessageWaiting(session_id=session_id):
            return not has_waiting_message(c, session_id)
        case JobNotRunning(job_id=job_id):
            found = c.execute(
                "SELECT 1 FROM occurrences WHERE job_id = ?"
                " AND state IN ('running', 'waiting')",
                (job_id,),
            ).fetchone()
            return found is None
        case LogUnchanged(session_id=session_id, seq=seq):
            found = c.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM events WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            return found[0] == seq
        case RunOpen(session_id=session_id, run_id=run_id):
            found = c.execute(_NEWEST_RUN_MARK, (session_id,)).fetchone()
            return found == ("run_started", run_id)
        case _:
            found = c.execute(
                "SELECT state FROM outbox WHERE out_id = ?", (hold.out_id,)
            ).fetchone()
            return found is not None and found[0] in ("pending", "sending")


def _hold_name(hold: Hold) -> str:
    match hold:
        case NoEventWithId():
            return "no_event_with_id"
        case NoMessageWaiting():
            return "no_message_waiting"
        case JobNotRunning():
            return "job_not_running"
        case OutboxRowOpen():
            return "outbox_row_open"
        case LogUnchanged():
            return "log_unchanged"
        case RunOpen():
            return "run_open"


def _take_back(c: sqlite3.Connection, inbox_id: int) -> Failure | None:
    row = c.execute(
        "SELECT routed_session_id IS NULL AND taken_back = 0 FROM inbox"
        " WHERE inbox_id = ?",
        (inbox_id,),
    ).fetchone()
    if row is None:
        return _unknown(f"No inbox row has the id {inbox_id}.")
    if not row[0]:
        return _conflict(
            "inbox_row_waiting", f"The inbox row {inbox_id} no longer waits."
        )
    c.execute("UPDATE inbox SET taken_back = 1 WHERE inbox_id = ?", (inbox_id,))
    return None


def _act_values(act: SavedAct) -> tuple[object, ...]:
    proof = None if act.proof is None else saved_json(act.proof)
    return (
        act.request_id,
        act.call,
        act.args_hash,
        saved_json(act.result),
        proof,
        act.session_id,
        act.saved_at,
        act.v,
    )


def _act_of(row: tuple[object, ...]) -> SavedAct | Failure:
    request_id, call, args_hash, result, proof, session_id, saved_at, v = row
    try:
        saved_proof = (
            None
            if proof is None
            else from_stored(SavedProof, read_saved_json(str(proof)))
        )
        return SavedAct(
            request_id=str(request_id),
            call=str(call),
            args_hash=str(args_hash),
            result=read_saved_json(str(result)),
            saved_at=str(saved_at),
            proof=saved_proof,
            session_id=None if session_id is None else str(session_id),
            v=int(str(v)),
        )
    except ValueError:
        return damaged(f"The act {request_id} does not fit.", _SOURCE)


def _unknown(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)


def _conflict(check: str, message: str) -> Failure:
    return Failure(
        kind="conflict",
        effect="none",
        message=message,
        source=_SOURCE,
        detail={"check": check},
    )
