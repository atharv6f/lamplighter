"""Exports, deletes and measures whole sessions in the store's SQLite file.

These sit outside the ports: deleting a session touches every table that
holds a row of it in one transaction, and only the owner of the file can
do that.
"""

import hashlib
import os
import re
import shutil
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.drive import flush_folder, is_full, write_flushed
from lamplighter.adapters.sqlite.copied_blobs import listed_blobs
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.event_log import insert_events, last_seq
from lamplighter.adapters.sqlite.outbox import insert_outbound
from lamplighter.adapters.sqlite.saved_handle import handle_of
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    BlobHandle,
    BlobStore,
    Clock,
    Failure,
    NewEvent,
    Outbound,
    check_append,
    check_enqueue,
    is_blob_damage,
    is_id,
    read_saved_json,
    saved_json,
    service_session_id,
    side_log_id,
    utc_text,
)

_SOURCE = "retention/sqlite"

# Format 3 added the outbox columns `reason` and `approval_id`, format 4
# the inbox column `taken_back`, and format 5 the side log's events.
EXPORT_FORMAT = 5

MANIFEST = "manifest.json"

# An inbox row not yet routed that is for a session: its conversation is the
# session, as a terminal's message names it, or a chat whose current session
# it is. Both "?" stand for the session's id.
_UNROUTED_FOR = (
    "routed_session_id IS NULL AND (json_extract(inbound, '$.conversation') = ?"
    " OR EXISTS (SELECT 1 FROM conversations AS c WHERE c.session_id = ?"
    " AND c.channel = inbox.channel"
    " AND c.conversation = json_extract(inbox.inbound, '$.conversation')))"
)

# How many of the session's messages wait to be read, not taken back.
_WAITING = f"SELECT count(*) FROM inbox WHERE taken_back = 0 AND {_UNROUTED_FOR}"

# The session's inbox rows: those routed to it, and those taken back that
# no run has used up yet, which hold its words too.
_INBOX_OF = f"routed_session_id = ? OR (taken_back = 1 AND {_UNROUTED_FOR})"

# Each table's rows of one session, and the columns that hold saved JSON.
# An export writes those columns as nested values, not as text inside text.
# The side log's rows are read by its own id, which `_id_of` gives.
_SESSION_ROWS = {
    "events.jsonl": "SELECT * FROM events WHERE session_id = ? ORDER BY seq",
    "side_log.jsonl": "SELECT * FROM events WHERE session_id = ? ORDER BY seq",
    "effects.jsonl": "SELECT * FROM effects WHERE session_id = ? ORDER BY effect_id",
    "inbox.jsonl": f"SELECT * FROM inbox WHERE {_INBOX_OF} ORDER BY inbox_id",
    "outbox.jsonl": "SELECT * FROM outbox WHERE session_id = ? ORDER BY outbox_id",
}
_JSON_COLUMNS = frozenset(
    {
        "payload",
        "action",
        "probe",
        "undo",
        "result",
        "resolution",
        "inbound",
        "outbound",
        "receipt",
        "last_failure",
    }
)

# Every saved JSON value in the file, for the list of blob hashes in use.
_EVERY_JSON = """
SELECT payload FROM events
UNION ALL SELECT action FROM effects
UNION ALL SELECT probe FROM effects WHERE probe IS NOT NULL
UNION ALL SELECT undo FROM effects WHERE undo IS NOT NULL
UNION ALL SELECT result FROM effects WHERE result IS NOT NULL
UNION ALL SELECT resolution FROM effects WHERE resolution IS NOT NULL
UNION ALL SELECT inbound FROM inbox
UNION ALL SELECT outbound FROM outbox
UNION ALL SELECT receipt FROM outbox WHERE receipt IS NOT NULL
UNION ALL SELECT last_failure FROM outbox WHERE last_failure IS NOT NULL
"""

_HEX_RUN = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")


@dataclass(frozen=True, slots=True)
class ExportReport:
    """What an export wrote: the folder, the row counts and the blobs copied.

    `blobs_gone` names each file a command's copy listed that the store no
    longer had, or held damaged, so it could not be copied: an undo of that
    command could not put it back either.
    """

    folder: str
    last_seq: int
    events: int
    effects: int
    inbox: int
    outbox: int
    side_log: int
    blobs: tuple[str, ...]
    files_sha256: Mapping[str, str]
    blobs_gone: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DeleteReport:
    """What a delete did. `log_cleared` is false when another process was busy.

    In that case the deleted rows stay readable in the write-ahead log file
    until the next open of the store clears it. `packets_removed` is false
    when the session's audit packets are still in `packets`, which could
    not be removed.
    """

    export: ExportReport
    log_cleared: bool
    packets: Path
    packets_removed: bool


@dataclass(frozen=True, slots=True)
class DeletedNotice:
    """What a delete saves in the service's own session, built by its caller.

    `started` is that session's first event, written only when the session
    has none yet. `deleted` is the `session_deleted` event and `notice` the
    Mac's outbox row it names.
    """

    started: NewEvent
    deleted: NewEvent
    notice: Outbound


@dataclass(frozen=True, slots=True)
class TableSize:
    """The rows of one table and the bytes of their saved JSON."""

    table: str
    rows: int
    json_bytes: int


@dataclass(frozen=True, slots=True)
class SessionSize:
    """The events of one session and the bytes of their payloads."""

    session_id: str
    events: int
    json_bytes: int


@dataclass(frozen=True, slots=True)
class SizeReport:
    """How large the store's file is and what fills it."""

    file_bytes: int
    log_bytes: int
    page_bytes: int
    pages: int
    free_pages: int
    tables: tuple[TableSize, ...]
    largest_sessions: tuple[SessionSize, ...]


@dataclass(frozen=True, slots=True)
class _SessionTexts:
    """The export files of one session, as text, and what they hold."""

    texts: dict[str, str]
    counts: dict[str, int]
    last_seq: int
    handles: tuple[BlobHandle, ...]
    named: frozenset[str]
    recipes: tuple[object, ...]


async def export_session(
    connection: sqlite3.Connection,
    blobs: BlobStore,
    session_id: str,
    folder: Path,
    clock: Clock,
) -> ExportReport | Failure:
    """Write one session into a new folder: its rows and the blobs they point at.

    The blobs a command's copy lists go too, so the export holds what an
    undo of that command would put back. The rows are read in one
    transaction, so the copy is of one moment. Each blob is read through
    the port, so its hash is checked on the way. The manifest is written
    last, so a folder with a manifest holds a whole export. Every file is
    forced to the drive. A row that names a stored blob by its hash alone,
    without its handle, gives `needs_user` before anything is written,
    because that blob could not be copied and checked.
    """
    if not is_id(session_id):
        return _invalid("The session id breaks the id rule.")
    if folder.exists():
        return _invalid(f"The export folder {folder} already exists.")
    rows = read(connection, _SOURCE, lambda c: _session_texts(c, session_id))
    if isinstance(rows, Failure):
        return rows
    if rows.last_seq == 0:
        return _invalid(f"There is no session {session_id}.")
    bare = await _blobs_named_by_hash_alone(blobs, rows)
    if isinstance(bare, Failure):
        return bare
    if bare:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"The session names the blob {bare[0]} by its hash alone, so"
            " the export cannot copy it and check it. Nothing was written.",
            source=_SOURCE,
        )
    listed = await _listed_only(blobs, rows)
    if isinstance(listed, Failure):
        return listed
    written = await _write_export(blobs, folder, rows, listed)
    if isinstance(written, Failure):
        return written
    copied, gone = written
    files_sha256 = {name: _sha256(text) for name, text in rows.texts.items()}
    manifest = {
        "format": EXPORT_FORMAT,
        "session_id": session_id,
        "exported_at": utc_text(clock.now()),
        "last_seq": rows.last_seq,
        "events": rows.counts["events.jsonl"],
        "effects": rows.counts["effects.jsonl"],
        "inbox": rows.counts["inbox.jsonl"],
        "outbox": rows.counts["outbox.jsonl"],
        "side_log": rows.counts["side_log.jsonl"],
        "blobs": list(copied),
        "blobs_gone": list(gone),
        "sha256": files_sha256,
    }
    try:
        write_flushed(folder / MANIFEST, (saved_json(manifest) + "\n").encode())
        flush_folder(folder)
    except OSError as error:
        return _os_failure(error)
    return _report_of(folder, manifest)


def export_folder_name(session_id: str, request_id: str) -> str:
    """Name the folder of an export a request asked for.

    The first 8 characters of the session's id, then 16 of the request
    id's hash, so a request tried again names the same folder. Not the
    request id's own start: the client makes the id, and two ids that
    begin alike, such as `delete-chat-1` and `delete-chat-2`, would name
    one folder, so the second request would find the first's export and
    take it as its own. A hash also keeps a `/` or `..` in the id from
    naming a folder elsewhere.
    """
    return f"{session_id[:8]}-{_sha256(request_id)[:16]}"


async def export_for_request(
    connection: sqlite3.Connection,
    blobs: BlobStore,
    session_id: str,
    folder: Path,
    clock: Clock,
) -> ExportReport | Failure:
    """Export one session into a folder named from a request, once.

    A folder with a manifest holds a whole export, the first try's, and it
    is used as it is. A folder without one was left by a try cut off part
    way, so it is removed and the export written again. Whether the rows
    still match a whole export is for the delete to check, as it does for
    any export.
    """
    if (folder / MANIFEST).is_file():
        return _found_export(folder, session_id)
    if folder.exists():
        try:
            shutil.rmtree(folder)
        except OSError as error:
            return _os_failure(error)
    return await export_session(connection, blobs, session_id, folder, clock)


def _found_export(folder: Path, session_id: str) -> ExportReport | Failure:
    try:
        manifest = read_saved_json((folder / MANIFEST).read_text("utf-8"))
    except (OSError, ValueError):
        return _invalid(f"The manifest in {folder} does not read.")
    if not isinstance(manifest, dict) or manifest.get("session_id") != session_id:
        return _invalid(f"The export in {folder} is not of session {session_id}.")
    if manifest.get("format") != EXPORT_FORMAT:
        return _invalid(f"The export in {folder} was written by other code.")
    return _report_of(folder, cast(dict[str, Any], manifest))


def _report_of(folder: Path, manifest: Mapping[str, Any]) -> ExportReport:
    return ExportReport(
        folder=str(folder),
        last_seq=manifest["last_seq"],
        events=manifest["events"],
        effects=manifest["effects"],
        inbox=manifest["inbox"],
        outbox=manifest["outbox"],
        side_log=manifest["side_log"],
        blobs=tuple(manifest["blobs"]),
        files_sha256=dict(manifest["sha256"]),
        blobs_gone=tuple(manifest["blobs_gone"]),
    )


async def delete_session(
    connection: sqlite3.Connection,
    blobs: BlobStore,
    session_id: str,
    export_to: Path,
    clock: Clock,
    audit_dir: Path,
    told: Callable[[ExportReport], DeletedNotice],
    max_record_bytes: int,
) -> DeleteReport | Failure:
    """Export one session, then delete it by `delete_rows` in one transaction.

    `told` gives what the service's own session saves about the delete,
    from the export, and `max_record_bytes` bounds it as the log and the
    outbox bound any row.

    After the delete commits, `clear_after_delete` empties the log file
    and removes the session's audit packets. Its labels stay in the
    ledger without their text.

    The refusals of `delete_rows` are checked before the export too, so a
    session that cannot be deleted is not exported. Blobs are not touched
    here: the sweep removes them.
    """
    refused = delete_refused(connection, session_id, frozenset())
    if refused is not None:
        return refused
    exported = await export_session(connection, blobs, session_id, export_to, clock)
    if isinstance(exported, Failure):
        return exported
    notice = told(exported)
    deleted = write(
        connection,
        _SOURCE,
        lambda c: delete_rows(c, session_id, exported, notice, max_record_bytes),
    )
    if isinstance(deleted, Failure):
        return deleted
    after = clear_after_delete(connection, audit_dir, session_id)
    return DeleteReport(
        export=exported,
        log_cleared=after.log_cleared,
        packets=after.packets,
        packets_removed=after.packets_removed,
    )


def delete_refused(
    connection: sqlite3.Connection, session_id: str, unshown: Set[str]
) -> Failure | None:
    """Give the refusal a delete of the session would meet now, or None.

    These are the checks `delete_rows` makes inside its transaction, read
    once before, so a session that cannot be deleted is not exported.
    `unshown` is as `remove_session` takes it.
    """
    return read(connection, _SOURCE, lambda c: _refusal(c, session_id, unshown))


@dataclass(frozen=True, slots=True)
class ClearedAfterDelete:
    """What was cleared once a delete committed. See `DeleteReport`."""

    log_cleared: bool
    packets: Path
    packets_removed: bool


def clear_after_delete(
    connection: sqlite3.Connection, audit_dir: Path, session_id: str
) -> ClearedAfterDelete:
    """Clear what still holds a deleted session's words outside its rows.

    It empties the write-ahead log file, which still holds the deleted
    rows, and removes the session's audit packets: its folder in
    `audit_dir`. The audit writes a packet before it reads the session
    again, so either this removes the packet or the audit sees the session
    gone. Doing it twice is harmless.
    """
    packets = audit_dir / session_id
    return ClearedAfterDelete(
        log_cleared=_clear_log(connection),
        packets=packets,
        packets_removed=_remove_folder(packets),
    )


def delete_rows(
    c: sqlite3.Connection,
    session_id: str,
    exported: ExportReport,
    told: DeletedNotice,
    max_record_bytes: int,
) -> int | Failure:
    """Delete every row of one session, and save that it went, inside one transaction.

    It runs inside a write transaction its caller opened. When it gives a
    Failure the caller rolls back, as `write` does, since it may have
    written part of the change by then. It removes the
    session's events, effects, inbox and outbox rows, the native ids its
    outbox rows took, the conversations whose current session it was, its
    side log's events, and its rows of `act_requests` and `operations`,
    which can hold its words. In the same transaction it saves
    `told.deleted` in the service's own session, after `told.started` when
    that session has no event yet, and enqueues `told.notice`. So the record
    that a session was deleted is never in the store without the delete.

    It gives `conflict`, naming the check in `detail["check"]`, for a
    session with a run that did not end (`open_run`), an effect not yet
    settled (`effects`), a message to you not yet sent (`unsent`), a job's
    run not yet settled (`occurrences`), or a message of it still waiting
    in the inbox (`waiting_message`): an open question about the world must
    be settled before its record goes. It also gives `conflict` when the
    session's rows no longer match `exported`, because something was added
    or changed since the export. It gives the session's last seq.

    It removes the session's rows of `act_requests`, so a caller that saves
    its own request with the session's id saves it after this returns.
    """
    saved = _save_told(c, told, max_record_bytes)
    if saved is not None:
        return saved
    return remove_session(c, session_id, exported.files_sha256, frozenset())


def remove_session(
    c: sqlite3.Connection,
    session_id: str,
    export_sha256: Mapping[str, str],
    unshown: Set[str],
) -> int | Failure:
    """Remove every row of one session inside the caller's transaction.

    The checks and the rows are those `delete_rows` gives; this saves no
    record of the delete, which its caller writes in the same transaction.
    `export_sha256` is the export's list of each file and its hash. A
    pending message whose out id is in `unshown` does not hold the session:
    it only waits for a client on the Mac to show it. It gives the
    session's last seq.
    """
    refused = _refusal(c, session_id, unshown)
    if refused is not None:
        return refused
    now = _session_texts(c, session_id)
    if isinstance(now, Failure):
        return now
    hashes_now = {name: _sha256(text) for name, text in now.texts.items()}
    if hashes_now != dict(export_sha256):
        return Failure(
            kind="conflict",
            effect="none",
            message="The session changed after it was exported. Nothing was"
            " deleted. Export it again.",
            source=_SOURCE,
            detail={"check": "changed_since_export"},
        )
    side_log = side_log_id(session_id)
    c.execute("DELETE FROM events WHERE session_id IN (?, ?)", (session_id, side_log))
    c.execute("DELETE FROM effects WHERE session_id = ?", (session_id,))
    # Before the conversations go, since a taken-back row is found by them.
    c.execute(f"DELETE FROM inbox WHERE {_INBOX_OF}", (session_id,) * 3)
    c.execute("DELETE FROM outbox WHERE session_id = ?", (session_id,))
    # The native ids are a copy of what the outbox's receipts hold.
    c.execute("DELETE FROM sent_native_ids WHERE session_id = ?", (session_id,))
    # A conversation whose current session goes starts a new one. The
    # phone's current session is one of these rows.
    c.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
    c.execute("DELETE FROM act_requests WHERE session_id = ?", (session_id,))
    c.execute("DELETE FROM operations WHERE session_id = ?", (session_id,))
    return now.last_seq


def _save_told(
    c: sqlite3.Connection, told: DeletedNotice, max_record_bytes: int
) -> Failure | None:
    # The same checks and statements the log and the outbox use. The seq is
    # read here, inside the transaction, because a running service can
    # write the service's session from its own process.
    service = service_session_id()
    newest = last_seq(c, service)
    events = (told.deleted,) if newest else (told.started, told.deleted)
    refused = check_append(service, events, newest, max_record_bytes, _SOURCE)
    if refused is None:
        refused = check_enqueue(told.notice, max_record_bytes, _SOURCE)
    if refused is not None:
        return refused
    insert_events(c, service, newest, events)
    return insert_outbound(c, told.notice, told.deleted.at)


def _remove_folder(folder: Path) -> bool:
    # The rows are gone by now, so a failure here is reported, not undone.
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _clear_log(connection: sqlite3.Connection) -> bool:
    # Folds the log back into the file and empties it, so deleted rows do not
    # stay readable there. It answers busy, and does nothing, while another
    # process is reading or writing. The delete has already happened, so an
    # error here only means the log waits for the next open, which clears it.
    try:
        (busy, _, _) = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    except sqlite3.Error:
        return False
    return busy == 0


def hashes_in_use(connection: sqlite3.Connection) -> frozenset[str] | Failure:
    """Give every run of 64 hex characters in any saved JSON value of the file.

    That is a superset of the blob hashes in use: an id such as an event_id
    can also match. It errs only one way, keeping a blob longer than needed.
    """

    def body(c: sqlite3.Connection) -> frozenset[str]:
        found: set[str] = set()
        for (text,) in c.execute(_EVERY_JSON):
            found.update(_HEX_RUN.findall(text))
        return frozenset(found)

    return read(connection, _SOURCE, body)


def store_sizes(connection: sqlite3.Connection, path: Path) -> SizeReport | Failure:
    """Report the sizes of the store's file, its log, its tables and largest sessions.

    It reads the whole events table, which takes seconds on a file of hundreds
    of megabytes.
    """

    def body(c: sqlite3.Connection) -> SizeReport:
        (page_bytes,) = c.execute("PRAGMA page_size").fetchone()
        (pages,) = c.execute("PRAGMA page_count").fetchone()
        (free_pages,) = c.execute("PRAGMA freelist_count").fetchone()
        tables = tuple(
            TableSize(table, *c.execute(sql).fetchone())
            for table, sql in (
                ("events", _COUNT_EVENTS),
                ("effects", _COUNT_EFFECTS),
                ("inbox", _COUNT_INBOX),
                ("outbox", _COUNT_OUTBOX),
            )
        )
        largest = tuple(SessionSize(*row) for row in c.execute(_LARGEST_SESSIONS))
        return SizeReport(
            file_bytes=_size(path),
            log_bytes=_size(path.with_name(path.name + "-wal")),
            page_bytes=page_bytes,
            pages=pages,
            free_pages=free_pages,
            tables=tables,
            largest_sessions=largest,
        )

    return read(connection, _SOURCE, body)


_COUNT_EVENTS = (
    "SELECT count(*), COALESCE(SUM(length(CAST(payload AS BLOB))), 0) FROM events"
)
_COUNT_EFFECTS = (
    "SELECT count(*), COALESCE(SUM(length(CAST(action AS BLOB))"
    " + COALESCE(length(CAST(probe AS BLOB)), 0)"
    " + COALESCE(length(CAST(undo AS BLOB)), 0)"
    " + COALESCE(length(CAST(result AS BLOB)), 0)"
    " + COALESCE(length(CAST(resolution AS BLOB)), 0)), 0) FROM effects"
)
_COUNT_INBOX = (
    "SELECT count(*), COALESCE(SUM(length(CAST(inbound AS BLOB))), 0) FROM inbox"
)
_COUNT_OUTBOX = (
    "SELECT count(*), COALESCE(SUM(length(CAST(outbound AS BLOB))"
    " + COALESCE(length(CAST(receipt AS BLOB)), 0)"
    " + COALESCE(length(CAST(last_failure AS BLOB)), 0)), 0) FROM outbox"
)
_LARGEST_SESSIONS = (
    "SELECT session_id, count(*), SUM(length(CAST(payload AS BLOB))) AS bytes"
    " FROM events GROUP BY session_id ORDER BY bytes DESC, session_id LIMIT 10"
)


def _refusal(
    c: sqlite3.Connection, session_id: str, unshown: Set[str]
) -> Failure | None:
    if not is_id(session_id):
        return _invalid("The session id breaks the id rule.")
    if session_id == service_session_id():
        return _invalid("The service's own session holds its notices to you.")
    mark = c.execute(
        "SELECT type FROM events WHERE session_id = ? AND type IN (?, ?)"
        " ORDER BY seq DESC LIMIT 1",
        (session_id, RUN_STARTED, RUN_END),
    ).fetchone()
    if mark is not None and mark[0] == RUN_STARTED:
        return _refused(
            "open_run", f"The session {session_id} has a run that did not end."
        )
    for check, sql, message in _OPEN_WORK:
        # Each "?" of a check stands for the session's id.
        (count,) = c.execute(sql, (session_id,) * sql.count("?")).fetchone()
        if count:
            return _refused(check, message.format(session_id))
    if _has_unsent(c, session_id, unshown):
        return _refused(
            "unsent", f"The session {session_id} has a message not yet sent."
        )
    return None


def _has_unsent(c: sqlite3.Connection, session_id: str, unshown: Set[str]) -> bool:
    # A row being sent may be on its way to the phone, so it holds the
    # session whatever its place is now.
    rows = c.execute(
        "SELECT out_id, state FROM outbox WHERE session_id = ?"
        " AND state IN ('pending', 'sending')",
        (session_id,),
    )
    return any(state == "sending" or out_id not in unshown for out_id, state in rows)


# Each check after the run's: its name, a count of the session's rows that
# hold it open, and what the refusal says.
_OPEN_WORK = (
    (
        "effects",
        "SELECT count(*) FROM effects WHERE session_id = ?"
        " AND state IN ('intended', 'unknown')",
        "The session {} has effects not yet settled.",
    ),
    # The ticker puts a job's brief in again for a session with no events,
    # so deleting it before its row settles would run it twice.
    (
        "occurrences",
        "SELECT count(*) FROM occurrences WHERE session_id = ?"
        " AND state IN ('running', 'waiting')",
        "The session {} is a job run not yet settled.",
    ),
    # A message not yet routed names its session as its conversation, or
    # names a chat whose current session it is. Routed after the delete, it
    # would bring the session back with its first message missing. A
    # message taken back is used up with no run, so it holds nothing open.
    (
        "waiting_message",
        _WAITING,
        "The session {} has a message still waiting to be read.",
    ),
)


def has_waiting_message(c: sqlite3.Connection, session_id: str) -> bool:
    """Say whether a message of the session waits in the inbox, not taken back.

    It is the delete's own `waiting_message` check, for a caller that must
    know it inside its transaction.
    """
    (count,) = c.execute(_WAITING, (session_id,) * _WAITING.count("?")).fetchone()
    return count > 0


def _session_texts(c: sqlite3.Connection, session_id: str) -> _SessionTexts | Failure:
    texts: dict[str, str] = {}
    counts: dict[str, int] = {}
    handles: dict[str, BlobHandle] = {}
    recipes: list[object] = []
    last_seq = 0
    for name, sql in _SESSION_ROWS.items():
        # Each "?" of a query stands for the stream's id.
        cursor = c.execute(sql, (_id_of(name, session_id),) * sql.count("?"))
        columns = [description[0] for description in cursor.description]
        try:
            rows = [_plain_row(columns, row) for row in cursor.fetchall()]
        except ValueError:
            return damaged(f"A row for {name} holds JSON that does not read.", _SOURCE)
        texts[name] = "".join(saved_json(row) + "\n" for row in rows)
        counts[name] = len(rows)
        for row in rows:
            handles.update((h.sha256, h) for h in _handles_in(row))
            if name == "effects.jsonl" and row["undo"] is not None:
                recipes.append(row["undo"])
        if name == "events.jsonl" and rows:
            last_seq = rows[-1]["seq"]
    return _SessionTexts(
        texts=texts,
        counts=counts,
        last_seq=last_seq,
        handles=tuple(handles[sha256] for sha256 in sorted(handles)),
        named=frozenset(_HEX_RUN.findall("".join(texts.values()))),
        recipes=tuple(recipes),
    )


def _id_of(name: str, session_id: str) -> str:
    # The side log is a stream of its own, kept under an id worked out from
    # the session's.
    return side_log_id(session_id) if name == "side_log.jsonl" else session_id


def _plain_row(columns: list[str], row: tuple[Any, ...]) -> dict[str, Any]:
    plain = dict(zip(columns, row, strict=True))
    for column in _JSON_COLUMNS.intersection(columns):
        if plain[column] is not None:
            plain[column] = read_saved_json(plain[column])
    return plain


def _handles_in(value: object) -> Iterator[BlobHandle]:
    # A blob is pointed at by a saved BlobHandle. Any other hex text, such as
    # an event id, names no blob and is not copied.
    if isinstance(value, dict):
        fields = cast(dict[str, Any], value)
        handle = handle_of(fields)
        if handle is not None:
            yield handle
        for item in fields.values():
            yield from _handles_in(item)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            yield from _handles_in(item)


async def _blobs_named_by_hash_alone(
    blobs: BlobStore, rows: _SessionTexts
) -> tuple[str, ...] | Failure:
    # The sweep keeps a blob for any 64 hex characters in a row, so a blob a
    # row names without its handle would be swept once the row is deleted.
    # An export copies through a handle, for its size check, so it cannot
    # take that blob, and must stop instead. Most such names, such as event
    # ids, name no blob at all.
    copied = {handle.sha256 for handle in rows.handles}
    found: list[str] = []
    for sha256 in sorted(rows.named - copied):
        there = await blobs.exists(BlobHandle(sha256, 0, "application/octet-stream"))
        if isinstance(there, Failure):
            return there
        if there:
            found.append(sha256)
    return tuple(found)


async def _listed_only(
    blobs: BlobStore, rows: _SessionTexts
) -> tuple[BlobHandle, ...] | Failure:
    # Each blob a command's copy lists that no row names itself, once each.
    named = {handle.sha256 for handle in rows.handles}
    listed: dict[str, BlobHandle] = {}
    for recipe in rows.recipes:
        found = await listed_blobs(blobs, recipe)
        if isinstance(found, Failure):
            return found
        listed.update((h.sha256, h) for h in found if h.sha256 not in named)
    return tuple(listed[sha256] for sha256 in sorted(listed))


async def _write_export(
    blobs: BlobStore, folder: Path, rows: _SessionTexts, listed: tuple[BlobHandle, ...]
) -> tuple[tuple[str, ...], tuple[str, ...]] | Failure:
    """Write the rows and copy the blobs. Give the hashes copied, and those gone.

    A blob a row names must be copied. A blob only a copy lists is left out
    when the store no longer has it, or holds it damaged, so one lost file
    does not make the session impossible to export or delete.
    """
    try:
        folder.mkdir(mode=0o700, parents=True)
        # The folder's own entry must outlast a power cut too, since the
        # rows go once the export is written.
        flush_folder(folder.parent)
        (folder / "blobs").mkdir(mode=0o700)
        for name, text in rows.texts.items():
            write_flushed(folder / name, text.encode("utf-8"))
    except OSError as error:
        return _os_failure(error)
    copied: list[str] = []
    gone: list[str] = []
    for handle in (*rows.handles, *listed):
        data = await blobs.get(handle)
        if isinstance(data, Failure) and handle in listed and is_blob_damage(data):
            gone.append(handle.sha256)
            continue
        if isinstance(data, Failure):
            return data
        try:
            write_flushed(folder / "blobs" / handle.sha256, data)
        except OSError as error:
            return _os_failure(error)
        copied.append(handle.sha256)
    try:
        flush_folder(folder / "blobs")
    except OSError as error:
        return _os_failure(error)
    return tuple(sorted(copied)), tuple(gone)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _size(path: Path) -> int:
    try:
        return os.path.getsize(path)
    except FileNotFoundError:
        return 0


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)


def _refused(check: str, message: str) -> Failure:
    return Failure(
        kind="conflict",
        effect="none",
        message=message,
        source=_SOURCE,
        detail={"check": check},
    )


def _os_failure(error: OSError) -> Failure:
    full = is_full(error)
    return Failure(
        kind="unavailable" if full else "fatal",
        effect="none",
        message="The drive is full." if full else "The export could not be written.",
        source=_SOURCE,
        detail={"os_error": error.strerror or str(error)},
    )
