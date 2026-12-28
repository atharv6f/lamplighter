"""Which files a model on this Mac wrote: a list in SQLite, checked with the disk."""

import asyncio
import os
import sqlite3
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from lamplighter.adapters.sqlite.transaction import Body, read, write
from lamplighter.ports import Failure, FileKeptHere, name_key

_SOURCE = "FilesKeptHere/sqlite"


@dataclass(frozen=True, slots=True)
class _Row:
    # `inode` is the file's number on its disk, which stays when it is moved.
    # It is None while no file of this row is known to be there. `other` is the
    # number of the file at the path that isn't kept, or None.
    path: str
    inode: int | None
    writer: str | None
    other: int | None = None


@dataclass(frozen=True, slots=True)
class _Note:
    # `since_ns` is the disk's own time when the command started.
    writer: str
    since_ns: int


@dataclass(frozen=True, slots=True)
class _Seen:
    # `inode` is None where the disk says that something is there and no more.
    inode: int | None
    changed_ns: int


# Something the disk doesn't let us look at. It counts as still there, and as
# just changed, so nothing is opened for not knowing.
_CANT_TELL = _Seen(None, sys.maxsize)


@dataclass(slots=True)
class _Found:
    # `here` is each kept file that is there now, with its writer. `numbers` are
    # the rows whose file has another number now, or none. `moved` are the files
    # found at a new path, and `changed` the paths each note's command changed.
    here: dict[str, str | None] = field(default_factory=lambda: {})
    numbers: list[tuple[_Row, int | None]] = field(default_factory=lambda: [])
    moved: list[_Row] = field(default_factory=lambda: [])
    changed: dict[int, list[_Row]] = field(default_factory=lambda: {})

    def add(self, path: str, writer: str | None) -> None:
        # Two that wrote in one file leave a file that is neither's alone.
        both = path in self.here and self.here[path] != writer
        self.here[path] = None if both else writer


class SqliteFilesKeptHere:
    """Keeps the list in two tables. Satisfies FilesKeptHere.

    One process at a time has the store, so a note that this one didn't make
    was left by one that has ended.
    """

    def __init__(self, connection: sqlite3.Connection, work: str, scratch: str) -> None:
        """Keep it through `connection`, for commands that write in the two folders."""
        self._connection = connection
        self._work = os.path.realpath(work)
        self._scratch = os.path.realpath(scratch)
        self._begun: set[int] = set()

    async def at(self, target: str) -> tuple[FileKeptHere, ...] | Failure:
        """Give each kept file at or under the target that is there now, by path."""
        settled = await self._settle_left()
        if isinstance(settled, Failure):
            return settled
        found = await self._look()
        if isinstance(found, Failure):
            return found
        failed = self._write(lambda c: _save_found(c, found))
        if isinstance(failed, Failure):
            return failed
        return await asyncio.to_thread(self._under, target, found.here)

    async def keep(self, target: str, writer: str) -> None | Failure:
        """Keep one file from now on, as written by the writer."""
        path = await asyncio.to_thread(lambda: _as_spelled(self._whole(target)))
        seen = _look_at(path)
        row = _Row(path, None if seen is None else seen.inode, writer)
        return self._write(lambda c: _put(c, [row]))

    async def drop(self, target: str) -> None | Failure:
        """Take back the `keep` of a file whose write did not happen."""
        path = await asyncio.to_thread(lambda: _as_spelled(self._whole(target)))

        def body(c: sqlite3.Connection) -> None:
            c.execute("DELETE FROM files_kept_here WHERE path = ?", (path,))

        return self._write(body)

    async def begin(self, writer: str) -> int | Failure:
        """Note that a command of the writer starts, and give the note's number."""
        since = await asyncio.to_thread(_disk_time, self._scratch)
        if isinstance(since, Failure):
            return since

        def body(c: sqlite3.Connection) -> int:
            (number,) = c.execute(
                "INSERT INTO commands_kept_here (writer, since_ns)"
                " VALUES (?, ?) RETURNING number",
                (writer, since),
            ).fetchone()
            return number

        number = self._write(body)
        if not isinstance(number, Failure):
            self._begun.add(number)
        return number

    async def settle(self, number: int) -> None | Failure:
        """Keep every file changed since the note was made, and end the note."""
        found = await self._look()
        if isinstance(found, Failure):
            return found

        def body(c: sqlite3.Connection) -> None:
            # First where the files moved to: a new one may have an old one's path.
            _save_found(c, found)
            _put(c, found.changed.get(number, []))
            c.execute("DELETE FROM commands_kept_here WHERE number = ?", (number,))

        failed = self._write(body)
        if failed is None:
            self._begun.discard(number)
        return failed

    async def gone(self) -> tuple[str, ...] | Failure:
        """Give the paths on the list where no kept file is now."""
        rows = self._read(_rows)
        if isinstance(rows, Failure):
            return rows
        return await asyncio.to_thread(
            lambda: tuple(row.path for row in rows if not _is_kept(row))
        )

    async def let_go(self, paths: Sequence[str]) -> None | Failure:
        """Take the file at each path for another's, where one is there now."""
        there = await asyncio.to_thread(
            lambda: [(path, seen) for path in paths if (seen := _look_at(path))]
        )

        def body(c: sqlite3.Connection) -> None:
            c.executemany(
                "UPDATE files_kept_here SET inode = NULL, other = ? WHERE path = ?",
                [(seen.inode, path) for path, seen in there],
            )

        return self._write(body) if there else None

    async def _settle_left(self) -> None | Failure:
        # A kill between `begin` and `settle` leaves a note. It ends here, or
        # every file changed from then on would be taken for the command's.
        notes = self._read(_notes)
        if isinstance(notes, Failure):
            return notes
        for number in notes.keys() - self._begun:
            failed = await self.settle(number)
            if isinstance(failed, Failure):
                return failed
        return None

    async def _look(self) -> _Found | Failure:
        saved = self._read(lambda c: (_rows(c), _notes(c)))
        if isinstance(saved, Failure):
            return saved
        return await asyncio.to_thread(self._compared, *saved)

    def _compared(self, rows: Sequence[_Row], notes: Mapping[int, _Note]) -> _Found:
        """Compare the list with what is on the disk now."""
        found = _Found(changed={number: [] for number in notes})
        lost: dict[int, _Row] = {}
        for row in rows:
            seen = _look_at(row.path)
            if _is_others(row, seen):
                continue
            # Whatever took its place counts as well: most programs save a file
            # by putting a new one at its name.
            if seen is not None:
                found.add(row.path, row.writer)
            number = None if seen is None else seen.inode
            if seen is _CANT_TELL or number == row.inode:
                continue
            found.numbers.append((row, number))
            if row.inode is not None:
                lost[row.inode] = row
        # Every folder is walked only when something may have changed or moved.
        for path, seen in self._walk() if notes or lost else ():
            old = None if seen.inode is None else lost.get(seen.inode)
            if old is not None:
                found.add(path, old.writer)
                found.moved.append(_Row(path, seen.inode, old.writer))
            for number, note in notes.items():
                if seen.changed_ns >= note.since_ns:
                    found.add(path, note.writer)
                    found.changed[number].append(_Row(path, seen.inode, note.writer))
        return found

    def _walk(self) -> Iterator[tuple[str, _Seen]]:
        return _files_in((self._work, self._scratch))

    def _under(
        self, target: str, here: Mapping[str, str | None]
    ) -> tuple[FileKeptHere, ...]:
        if target == ".":
            tops = {name_key(self._work), name_key(self._scratch)}
        else:
            # Its own place, and where it leads when it is a link.
            whole = self._whole(target)
            tops = {name_key(whole), name_key(os.path.realpath(whole))}
        given: list[FileKeptHere] = []
        for path in sorted(here):
            key = name_key(path)
            is_target = any(_is_at_or_under(top, key) for top in tops)
            if is_target or any(_is_at_or_under(key, top) for top in tops):
                given.append(self._file(path, here[path], is_target))
        return tuple(given)

    def _file(self, path: str, writer: str | None, is_target: bool) -> FileKeptHere:
        for top in (self._work, self._scratch):
            if path.startswith(f"{top}/"):
                name = os.path.relpath(path, top) if top == self._work else path
                return FileKeptHere(path, name, writer, top, is_target)
        return FileKeptHere(path, path, writer, os.path.dirname(path), is_target)

    def _whole(self, target: str) -> str:
        # Only the folder is resolved: a file tool never writes through a link.
        folder, name = os.path.split(os.path.join(self._work, target))
        return os.path.join(os.path.realpath(folder), name)

    def _read[T](self, body: Body[T]) -> T | Failure:
        return read(self._connection, _SOURCE, body)

    def _write[T](self, body: Body[T]) -> T | Failure:
        return write(self._connection, _SOURCE, body)


def _rows(connection: sqlite3.Connection) -> list[_Row]:
    found = connection.execute(
        "SELECT path, inode, writer, other FROM files_kept_here ORDER BY path"
    )
    return [_Row(*row) for row in found]


def _notes(connection: sqlite3.Connection) -> dict[int, _Note]:
    found = connection.execute(
        "SELECT number, writer, since_ns FROM commands_kept_here ORDER BY number"
    )
    return {number: _Note(*rest) for number, *rest in found}


def _put(connection: sqlite3.Connection, rows: Sequence[_Row]) -> None:
    # A file two have written in belongs to neither: your yes for one of them
    # was not for the words of the other.
    connection.executemany(
        "INSERT INTO files_kept_here (path, inode, writer) VALUES (?, ?, ?)"
        " ON CONFLICT (path) DO UPDATE SET inode = excluded.inode, other = NULL,"
        " writer = CASE WHEN writer IS excluded.writer THEN writer END",
        [(row.path, row.inode, row.writer) for row in rows],
    )


def _save_found(connection: sqlite3.Connection, found: _Found) -> None:
    # A row whose file is gone stays on the list: an undo may put it back there.
    # Its number goes, so a file that was deleted is looked for only once.
    connection.executemany(
        "UPDATE files_kept_here SET inode = ? WHERE path = ? AND inode IS ?",
        [(number, row.path, row.inode) for row, number in found.numbers],
    )
    _put(connection, found.moved)


def _is_others(row: _Row, seen: _Seen | None) -> bool:
    return seen is not None and row.other is not None and seen.inode == row.other


def _is_kept(row: _Row) -> bool:
    seen = _look_at(row.path)
    return seen is not None and not _is_others(row, seen)


def _files_in(folders: Sequence[str]) -> Iterator[tuple[str, _Seen]]:
    # Not through a link, so no folder is walked twice and none outside is. The
    # folders still to walk are in a list, since a command can make them deeper
    # than calls can go.
    waiting = list(folders)
    while waiting:
        folder = waiting.pop()
        try:
            with os.scandir(folder) as entries:
                inside = [(e.path, e.is_dir(follow_symlinks=False)) for e in entries]
        except (FileNotFoundError, NotADirectoryError):
            # A command that still runs may remove what was just listed.
            continue
        except OSError:
            # It can't be listed, so it stands for all in it.
            seen = _look_at(folder)
            if seen is not None:
                yield folder, seen
            continue
        for path, is_folder in inside:
            if is_folder:
                waiting.append(path)
                continue
            seen = _look_at(path)
            if seen is not None:
                yield path, seen


def _look_at(path: str) -> _Seen | None:
    try:
        found = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return _CANT_TELL
    return _Seen(found.st_ino, _changed(found))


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
        return Failure(
            kind="unavailable",
            effect="none",
            message="The folder could not be read, so nothing in it was used.",
            source=_SOURCE,
            detail={"os_error": error.strerror or str(error)},
        )


def _as_spelled(path: str) -> str:
    """Give a path as the disk spells it.

    A Mac's disk opens `shop/notes.md` by `Shop/NOTES.md` too, and the wall
    compares letter by letter with the disk's own spelling.
    """
    spelled = "/"
    for part in path.split("/")[1:]:
        there = os.path.lexists(os.path.join(spelled, part))
        name = _spelled_in(spelled, part) if there else part
        spelled = os.path.join(spelled, name)
    return spelled


def _spelled_in(folder: str, part: str) -> str:
    try:
        names = os.listdir(folder)
    except OSError:
        return part
    key = name_key(part)
    alike = (name for name in names if name_key(name) == key)
    return part if part in names else next(alike, part)


def _is_at_or_under(path: str, top: str) -> bool:
    return path == top or path.startswith(f"{top}/")
