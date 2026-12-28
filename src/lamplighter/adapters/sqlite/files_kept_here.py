"""Which files a model on this Mac wrote: a list in SQLite, checked with the disk."""

import asyncio
import os
import sqlite3
import stat
import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from lamplighter.adapters.sqlite.transaction import Body, read, write
from lamplighter.ports import Clock, Failure, FileKeptHere, utc_text

_SOURCE = "FilesKeptHere/sqlite"


@dataclass(frozen=True, slots=True)
class _Row:
    # `inode` is the file's number on its disk, which stays when it is moved.
    # It is None once the file was looked for and not found.
    path: str
    inode: int | None
    session_id: str | None


@dataclass(frozen=True, slots=True)
class _Note:
    # `since_ns` is the disk's own time when the command started, and `pid` the
    # process that ran it.
    session_id: str
    since_ns: int
    pid: int


@dataclass(frozen=True, slots=True)
class _Seen:
    inode: int
    changed_ns: int


@dataclass(frozen=True, slots=True)
class _Found:
    # `here` is what was asked for, each file with its session. `moved` has the
    # files that left their path, each with where it is now, or "" for nowhere.
    here: dict[str, str | None]
    moved: list[tuple[_Row, str]]


class SqliteFilesKeptHere:
    """Keeps the list in two tables. Satisfies FilesKeptHere."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        pid: int,
        work: str,
        scratch: str,
    ) -> None:
        """Keep it through `connection`, for commands that write in the two folders.

        `pid` is this process's number.
        """
        self._connection = connection
        self._clock = clock
        self._pid = pid
        self._work = os.path.realpath(work)
        self._scratch = os.path.realpath(scratch)

    async def at(self, target: str) -> tuple[FileKeptHere, ...] | Failure:
        """Give each kept file at or under the target that is there now, by path."""
        settled = await self._settle_left()
        if isinstance(settled, Failure):
            return settled
        saved = self._read(lambda c: (_rows(c), _notes(c)))
        if isinstance(saved, Failure):
            return saved
        rows, notes = saved
        tops = self._tops(target)
        found = await asyncio.to_thread(self._look, tops, rows, tuple(notes.values()))
        if isinstance(found, Failure):
            return found
        here = found.here
        if found.moved:
            failed = self._write(lambda c: _save_moved(c, found.moved))
            if isinstance(failed, Failure):
                return failed
        return tuple(
            FileKeptHere(path, self._name(path), here[path]) for path in sorted(here)
        )

    async def keep(self, target: str, session_id: str) -> None | Failure:
        """Keep one file from now on, as written by the session."""
        path = self._whole(target)
        seen = _seen(path)
        inode = None if seen is None else seen.inode
        return self._save([_Row(path, inode, session_id)])

    async def drop(self, target: str) -> None | Failure:
        """Take back the `keep` of a file whose write did not happen."""
        path = self._whole(target)
        return self._write(lambda c: _forget(c, [path]))

    async def begin(self, session_id: str) -> int | Failure:
        """Note that a command of the session starts, and give the note's number."""
        since = await asyncio.to_thread(_disk_time, self._scratch)
        if isinstance(since, Failure):
            return since

        def body(c: sqlite3.Connection) -> int:
            (number,) = c.execute(
                "INSERT INTO commands_kept_here (session_id, since_ns, pid)"
                " VALUES (?, ?, ?) RETURNING number",
                (session_id, since, self._pid),
            ).fetchone()
            return number

        return self._write(body)

    async def settle(self, number: int) -> None | Failure:
        """Keep every file changed since the note was made, and end the note."""
        note = self._read(lambda c: _notes(c).get(number))
        if note is None or isinstance(note, Failure):
            return note
        changed = await asyncio.to_thread(self._changed, note)
        if isinstance(changed, Failure):
            return changed
        now = utc_text(self._clock.now())

        def body(c: sqlite3.Connection) -> None:
            _put(c, changed, now)
            c.execute("DELETE FROM commands_kept_here WHERE number = ?", (number,))

        return self._write(body)

    async def gone(self) -> tuple[str, ...] | Failure:
        """Give the paths of the kept files that are not there now."""
        rows = self._read(_rows)
        if isinstance(rows, Failure):
            return rows
        return tuple(row.path for row in rows if _seen(row.path) is None)

    async def let_go(self, paths: Sequence[str]) -> None | Failure:
        """Forget each of the paths where another run has made a file since."""
        again = [path for path in paths if _seen(path) is not None]
        return self._write(lambda c: _forget(c, again)) if again else None

    async def _settle_left(self) -> None | Failure:
        # A kill between `begin` and `settle` leaves a note. It ends here, or
        # every file changed from then on would be taken for the command's.
        notes = self._read(_notes)
        if isinstance(notes, Failure):
            return notes
        for number, note in notes.items():
            if note.pid != self._pid and not _is_running(note.pid):
                failed = await self.settle(number)
                if isinstance(failed, Failure):
                    return failed
        return None

    def _whole(self, target: str) -> str:
        # Only the folder is resolved: a file tool never writes through a link.
        folder, name = os.path.split(os.path.join(self._work, target))
        return os.path.join(os.path.realpath(folder), name)

    def _tops(self, target: str) -> tuple[str, ...]:
        if target == ".":
            return (self._work, self._scratch)
        return (self._whole(target),)

    def _name(self, path: str) -> str:
        inside = path.startswith(f"{self._work}/")
        return os.path.relpath(path, self._work) if inside else path

    def _look(
        self, tops: Sequence[str], rows: Sequence[_Row], notes: Sequence[_Note]
    ) -> _Found | Failure:
        here: dict[str, str | None] = {}
        lost: dict[int, _Row] = {}
        for row in rows:
            if _seen(row.path) is not None:
                here[row.path] = row.session_id
            elif row.inode is not None:
                lost[row.inode] = row
        moved = {inode: "" for inode in lost}
        # Every folder is walked only when something may have changed or moved.
        try:
            for path, seen in self._walk() if notes or lost else ():
                if seen.inode in lost:
                    moved[seen.inode] = path
                    here.setdefault(path, lost[seen.inode].session_id)
                for note in notes:
                    if seen.changed_ns >= note.since_ns:
                        here[path] = note.session_id
        except OSError as error:
            return _disk_failure(error)
        inside = {path: by for path, by in here.items() if _is_under(path, tops)}
        return _Found(inside, [(lost[inode], to) for inode, to in moved.items()])

    def _walk(self) -> Iterator[tuple[str, _Seen]]:
        return _files_in((self._work, self._scratch))

    def _changed(self, note: _Note) -> list[_Row] | Failure:
        try:
            return [
                _Row(path, seen.inode, note.session_id)
                for path, seen in self._walk()
                if seen.changed_ns >= note.since_ns
            ]
        except OSError as error:
            return _disk_failure(error)

    def _save(self, rows: Sequence[_Row]) -> None | Failure:
        now = utc_text(self._clock.now())
        return self._write(lambda c: _put(c, rows, now))

    def _read[T](self, body: Body[T]) -> T | Failure:
        return read(self._connection, _SOURCE, body)

    def _write[T](self, body: Body[T]) -> T | Failure:
        return write(self._connection, _SOURCE, body)


def _rows(connection: sqlite3.Connection) -> list[_Row]:
    found = connection.execute(
        "SELECT path, inode, session_id FROM files_kept_here ORDER BY path"
    )
    return [_Row(*row) for row in found]


def _notes(connection: sqlite3.Connection) -> dict[int, _Note]:
    found = connection.execute(
        "SELECT number, session_id, since_ns, pid FROM commands_kept_here"
        " ORDER BY number"
    )
    return {number: _Note(*rest) for number, *rest in found}


def _put(connection: sqlite3.Connection, rows: Sequence[_Row], now: str) -> None:
    connection.executemany(
        "INSERT INTO files_kept_here (path, inode, session_id, kept_at)"
        " VALUES (?, ?, ?, ?) ON CONFLICT (path) DO UPDATE SET"
        " inode = excluded.inode, session_id = excluded.session_id,"
        " kept_at = excluded.kept_at",
        [(row.path, row.inode, row.session_id, now) for row in rows],
    )


def _forget(connection: sqlite3.Connection, paths: Sequence[str]) -> None:
    connection.executemany(
        "DELETE FROM files_kept_here WHERE path = ?", [(path,) for path in paths]
    )


def _save_moved(
    connection: sqlite3.Connection, moved: Sequence[tuple[_Row, str]]
) -> None:
    # The old path stays on the list: an undo may put the file back there. Its
    # number goes, so a file that was deleted is looked for only once.
    for row, now_at in moved:
        connection.execute(
            "UPDATE files_kept_here SET inode = NULL WHERE path = ?", (row.path,)
        )
        if now_at:
            connection.execute(
                "INSERT INTO files_kept_here (path, inode, session_id, kept_at)"
                " SELECT ?, ?, session_id, kept_at FROM files_kept_here WHERE path = ?"
                " ON CONFLICT (path) DO NOTHING",
                (now_at, row.inode, row.path),
            )


def _files_in(folders: Sequence[str]) -> Iterator[tuple[str, _Seen]]:
    # Not through a link, so no folder is walked twice and none outside is.
    for folder in folders:
        try:
            entries = os.scandir(folder)
        except (FileNotFoundError, NotADirectoryError):
            # A command that still runs may remove what was just listed.
            continue
        with entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    yield from _files_in((entry.path,))
                    continue
                seen = _seen(entry.path)
                if seen is not None:
                    yield entry.path, seen


def _seen(path: str) -> _Seen | None:
    try:
        found = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    return None if stat.S_ISDIR(found.st_mode) else _Seen(found.st_ino, _changed(found))


def _changed(found: os.stat_result) -> int:
    # The time of the last change of any kind. A command can set the time of the
    # last write back, and never this one.
    return found.st_ctime_ns


def _disk_time(folder: str) -> int | Failure:
    # A new file's own time, so the start and each change are read off one clock.
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".started-") as made:
            return _changed(os.fstat(made.fileno()))
    except OSError as error:
        return _disk_failure(error)


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _is_under(path: str, tops: Sequence[str]) -> bool:
    return any(path == top or path.startswith(f"{top}/") for top in tops)


def _disk_failure(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message="The folder could not be read, so nothing in it was used.",
        source=_SOURCE,
        detail={"os_error": error.strerror or str(error)},
    )
