"""Exports, deletes and measures whole sessions in the store's SQLite file.

These sit outside the ports: an export reads every table that holds a row of
the session at one moment, and only the owner of the file can do that.
"""

import hashlib
import os
import shutil
import sqlite3
from collections.abc import Iterator, Mapping, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.drive import flush_folder, is_full, write_flushed
from lamplighter.adapters.sqlite.copied_blobs import listed_blobs
from lamplighter.adapters.sqlite.deleted_things import HEX_RUN, set_aside
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.event_log import last_seq
from lamplighter.adapters.sqlite.saved_handle import handle_of
from lamplighter.adapters.sqlite.tables import INBOX_OF, TABLES, UNROUTED_FOR, ids_of
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    BlobHandle,
    BlobStore,
    Clock,
    Failure,
    SessionDelete,
    is_blob_damage,
    is_id,
    read_saved_json,
    saved_json,
    service_session_id,
    utc_text,
)

_SOURCE = "retention/sqlite"

# Format 3 added the outbox columns `reason` and `approval_id`, format 4
# the inbox column `taken_back`, and format 5 the side log's events.
EXPORT_FORMAT = 5

MANIFEST = "manifest.json"

# How many of the session's messages wait to be read, not taken back.
_WAITING = f"SELECT count(*) FROM inbox WHERE taken_back = 0 AND {UNROUTED_FOR}"

# The rows an export writes, a file each. The side log's are read by its own
# id, which `_ids_of` gives.
_SESSION_ROWS = {
    "events.jsonl": "SELECT * FROM events WHERE session_id = :id ORDER BY seq",
    "side_log.jsonl": "SELECT * FROM events WHERE session_id = :side_log ORDER BY seq",
    "effects.jsonl": "SELECT * FROM effects WHERE session_id = :id ORDER BY effect_id",
    "inbox.jsonl": f"SELECT * FROM inbox WHERE {INBOX_OF} ORDER BY inbox_id",
    "outbox.jsonl": "SELECT * FROM outbox WHERE session_id = :id ORDER BY outbox_id",
}
# An export writes these columns as nested values, not as text inside text.
_JSON_COLUMNS = frozenset(column for table in TABLES for column in table.json)

# Every saved JSON value in the file, for the list of blob hashes in use.
_EVERY_JSON = " UNION ALL ".join(
    f"SELECT {column} FROM {table.name} WHERE {column} IS NOT NULL"
    for table in TABLES
    for column in table.json
)


@dataclass(frozen=True, slots=True)
class ExportReport:
    """What an export wrote: the folder, the row counts and the blobs copied.

    `blobs_gone` names each blob no row holds a handle of that the store no
    longer had, or held damaged, so it could not be copied. Most are files a
    command's copy listed: an undo of that command could not put them back
    either.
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
    undo of that command would put back. So does a stored blob that a row
    names by its hash alone, since the sweep may take it once the rows are
    gone. The rows are read in one transaction, so the copy is of one
    moment. Each blob is read through the port, so its hash is checked on
    the way. The manifest is written last, so a folder with a manifest holds
    a whole export. Every file is forced to the drive.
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
    others = await _without_a_handle(blobs, rows)
    if isinstance(others, Failure):
        return others
    written = await _write_export(blobs, folder, rows, others)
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
    way, so it is removed and the export written again.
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


def delete_refused(
    connection: sqlite3.Connection, session_id: str, unshown: Set[str]
) -> Failure | None:
    """Give the refusal a delete of the session would meet now, or None.

    These are the checks `remove_session` makes inside its transaction, read
    once before, so you are told why before you are asked to confirm.
    `unshown` is as `SessionDelete` has it.
    """
    return read(connection, _SOURCE, lambda c: _refusal(c, session_id, unshown))


def remove_packets(audit_dir: Path, session_id: str) -> bool:
    """Remove a deleted session's audit packets, and say whether they are gone.

    They are its folder in `audit_dir`, a copy of its words outside its rows.
    The audit writes a packet before it reads the session again, so either
    this removes the packet or the audit sees the session gone. Doing it
    twice is harmless.
    """
    return _remove_folder(audit_dir / session_id)


def remove_session(c: sqlite3.Connection, delete: SessionDelete) -> Failure | None:
    """Put a session's rows aside, inside the caller's transaction.

    It gives `conflict`, naming the check in `detail["check"]`, for a
    session with a run that did not end (`open_run`), an effect not yet
    settled (`effects`), a message to you not yet sent (`unsent`), a job's
    run not yet settled (`occurrences`), or a message of it still waiting
    in the inbox (`waiting_message`): an open question about the world must
    be settled before its record goes. Its caller saves the record of the
    delete in the same transaction.
    """
    session_id = delete.thing.name.id
    refused = _refusal(c, session_id, delete.unshown)
    if refused is not None:
        return refused
    if last_seq(c, session_id) == 0:
        return _invalid(f"There is no session {session_id}.")
    set_aside(c, delete.thing)
    return None


def _remove_folder(folder: Path) -> bool:
    # The rows are gone by now, so a failure here is reported, not undone.
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def clear_log(connection: sqlite3.Connection) -> bool:
    """Empty the write-ahead log file, so rows just removed don't stay readable there.

    It says false, and does nothing, while another process is reading or
    writing. The rows are gone from the store already, so then the log only
    waits for the next open, which clears it.
    """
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
            found.update(HEX_RUN.findall(text))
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
        (count,) = c.execute(sql, ids_of(session_id)).fetchone()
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
        "SELECT count(*) FROM effects WHERE session_id = :id"
        " AND state IN ('intended', 'unknown')",
        "The session {} has effects not yet settled.",
    ),
    # The ticker puts a job's brief in again for a session with no events,
    # so deleting it before its row settles would run it twice.
    (
        "occurrences",
        "SELECT count(*) FROM occurrences WHERE session_id = :id"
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
    (count,) = c.execute(_WAITING, ids_of(session_id)).fetchone()
    return count > 0


def _session_texts(c: sqlite3.Connection, session_id: str) -> _SessionTexts | Failure:
    texts: dict[str, str] = {}
    counts: dict[str, int] = {}
    handles: dict[str, BlobHandle] = {}
    recipes: list[object] = []
    last_seq = 0
    for name, sql in _SESSION_ROWS.items():
        cursor = c.execute(sql, ids_of(session_id))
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
        named=frozenset(HEX_RUN.findall("".join(texts.values()))),
        recipes=tuple(recipes),
    )


def _plain_row(columns: list[str], row: tuple[Any, ...]) -> dict[str, Any]:
    plain = dict(zip(columns, row, strict=True))
    for column in _JSON_COLUMNS.intersection(columns):
        if plain[column] is not None:
            plain[column] = read_saved_json(plain[column])
    return plain


def _handles_in(value: object) -> Iterator[BlobHandle]:
    # A blob is pointed at by a saved BlobHandle. Any other hex text is most
    # often an id or a fingerprint: `_held_under` looks at those.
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


async def _without_a_handle(
    blobs: BlobStore, rows: _SessionTexts
) -> tuple[BlobHandle, ...] | Failure:
    # Each blob the session uses that no row holds a handle of, once each:
    # those a row names by hash alone, and those a command's copy lists.
    with_handle = {handle.sha256 for handle in rows.handles}
    named = await _held_under(blobs, rows.named - with_handle)
    if isinstance(named, Failure):
        return named
    others = {handle.sha256: handle for handle in named}
    for recipe in rows.recipes:
        listed = await listed_blobs(blobs, recipe)
        if isinstance(listed, Failure):
            return listed
        others.update((h.sha256, h) for h in listed if h.sha256 not in with_handle)
    return tuple(others[sha256] for sha256 in sorted(others))


async def _held_under(
    blobs: BlobStore, hashes: Set[str]
) -> tuple[BlobHandle, ...] | Failure:
    # Most hashes a row holds alone point at no blob: they are ids, or the
    # fingerprint of a text. The store may hold the same bytes all the same.
    # A chat begun with no memory saves the hash of no bytes, which is the
    # name of every empty file a command copied. The sweep keeps such a blob
    # while the row lives, so it is copied, and no delete can lose it.
    found: list[BlobHandle] = []
    for sha256 in sorted(hashes):
        held = await blobs.held_as(sha256)
        if isinstance(held, Failure):
            return held
        if held is not None:
            found.append(held)
    return tuple(found)


async def _write_export(
    blobs: BlobStore, folder: Path, rows: _SessionTexts, others: tuple[BlobHandle, ...]
) -> tuple[tuple[str, ...], tuple[str, ...]] | Failure:
    """Write the rows and copy the blobs. Give the hashes copied, and those gone.

    A blob a row holds a handle of must be copied. One of the `others` is
    left out when the store no longer has it, or holds it damaged, so one
    lost file does not make the session impossible to export.
    """
    try:
        folder.mkdir(mode=0o700, parents=True)
        # The folder's own entry must outlast a power cut too, since you may
        # delete the session once its export is written.
        flush_folder(folder.parent)
        (folder / "blobs").mkdir(mode=0o700)
        for name, text in rows.texts.items():
            write_flushed(folder / name, text.encode("utf-8"))
    except OSError as error:
        return _os_failure(error)
    copied: list[str] = []
    gone: list[str] = []
    for handle in (*rows.handles, *others):
        data = await blobs.get(handle)
        if isinstance(data, Failure) and handle in others and is_blob_damage(data):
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
