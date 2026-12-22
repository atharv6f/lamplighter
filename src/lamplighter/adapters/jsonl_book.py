"""A book of JSON lines, only added to, guarded by a lock file beside it.

Both ledgers of this repo keep their rows this way. Each gives the book
how to read a line, write a row and check a new row against the rows
before it, so neither adapter imports the other.
"""

import contextlib
import fcntl
import os
from collections.abc import Callable, Generator, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.drive import flush
from lamplighter.ports import Failure, read_saved_json


@dataclass(frozen=True, slots=True)
class RowForm[R]:
    """How one book's rows are read, written and checked.

    `read` raises ValueError for a line that is not a row. `unreadable`
    gives the words after `Line N of FILE` for such a line. `refused` is
    the book's rules for a new row after the rows already in.
    """

    read: Callable[[str], R]
    text: Callable[[R], str]
    refused: Callable[[Sequence[R], R], Failure | None]
    unreadable: Callable[[str], str]
    source: str


class _NotARow(Exception):
    """A whole line of the file that is not a row of this book."""

    def __init__(self, number: int, line: str) -> None:
        """Keep the line's number, from 1, and its text."""
        super().__init__(number)
        self.number = number
        self.line = line


@dataclass(frozen=True, slots=True)
class _Parsed[R]:
    """The whole lines of the file as last read, and the rows they hold."""

    lines: bytes
    rows: tuple[R, ...]


class JsonlBook[R]:
    """One file of JSON lines, one row per line.

    It reads no clock and makes no id. Each append takes the lock, reads
    every row, checks the new one against them, writes it as one line and
    forces it to the drive. A last line with no newline is a row whole
    when it is JSON, and a torn row from a kill when it is not: a reader
    leaves a torn row out, and the next writer cuts it away. Its methods
    block, so an adapter calls them on a thread.

    The file is read whole at each call, but a line is parsed only once:
    the book keeps the rows of the whole lines it last read, and when the
    file still starts with those same bytes, it parses only the lines
    after them. The rows are frozen records, so the same ones are handed
    to every caller.
    """

    def __init__(self, path: Path, form: RowForm[R]) -> None:
        """Keep the book at `path`, with its lock beside it."""
        self._path = path
        self._lock = path.with_name(f"{path.name}.lock")
        self._form = form
        self._last = _Parsed[R](b"", ())

    def append(self, row: R) -> Failure | None:
        """Add the row unless a rule refuses it."""
        try:
            with self._locked(fcntl.LOCK_EX):
                data = self._mended()
                refused = self._form.refused(self._parsed(data), row)
                if refused is not None:
                    return refused
                self._write((self._form.text(row) + "\n").encode("utf-8"))
        except _NotARow as error:
            return self._not_a_row(error)
        except OSError as error:
            return self._unusable(error)
        return None

    def rows(self) -> Sequence[R] | Failure:
        """Give every row, leaving a torn last line out and the file as it is."""
        try:
            with self._locked(fcntl.LOCK_SH):
                return self._parsed(self._bytes())
        except _NotARow as error:
            return self._not_a_row(error)
        except OSError as error:
            return self._unusable(error)

    def _mended(self) -> bytes:
        # A whole row with no newline gets one. A row cut by a kill is cut
        # away, so that the next row does not join it.
        data = self._bytes()
        tail = data[data.rfind(b"\n") + 1 :]
        if tail and _is_json(tail):
            self._write(b"\n")
            return data + b"\n"
        if tail:
            os.truncate(self._path, len(data) - len(tail))
            descriptor = os.open(self._path, os.O_WRONLY)
            try:
                flush(descriptor)
            finally:
                os.close(descriptor)
            return data[: len(data) - len(tail)]
        return data

    def _parsed(self, data: bytes) -> tuple[R, ...]:
        # Every whole line, and a last line with no newline when it is JSON.
        end = data.rfind(b"\n") + 1
        rows = self._whole_rows(data[:end])
        tail = data[end:]
        if tail and _is_json(tail):
            rows += tuple(self._rows_of([tail], len(rows) + 1))
        return rows

    def _whole_rows(self, lines: bytes) -> tuple[R, ...]:
        # A status reads the rollout's rows several times a second, and
        # parsing each row again took most of its time. A book is only
        # added to, so its old lines are almost always still in front. The
        # bytes are compared, not a size or a time, so a file rewritten in
        # any other way is parsed again whole.
        last = self._last
        if lines.startswith(last.lines):
            added = lines[len(last.lines) :].split(b"\n")[:-1]
            rows = last.rows + tuple(self._rows_of(added, len(last.rows) + 1))
        else:
            rows = tuple(self._rows_of(lines.split(b"\n")[:-1], 1))
        # Two threads may read at once: each keeps a reading of its own,
        # and either one is right for the next read to start from.
        self._last = _Parsed(lines, rows)
        return rows

    def _rows_of(self, lines: Sequence[bytes], first: int) -> Iterator[R]:
        # `first` is the number of the first line, from 1, for the failure.
        for number, line in enumerate(lines, start=first):
            text = line.decode("utf-8", errors="replace")
            try:
                yield self._form.read(line.decode("utf-8"))
            except ValueError as error:
                raise _NotARow(number, text) from error

    def _bytes(self) -> bytes:
        try:
            return self._path.read_bytes()
        except FileNotFoundError:
            return b""

    def _write(self, data: bytes) -> None:
        descriptor = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view) :]
            flush(descriptor)
        finally:
            os.close(descriptor)

    @contextlib.contextmanager
    def _locked(self, how: int) -> Generator[None]:
        descriptor = os.open(self._lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(descriptor, how)
            yield
        finally:
            os.close(descriptor)

    def _not_a_row(self, error: _NotARow) -> Failure:
        words = self._form.unreadable(error.line)
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"Line {error.number} of {self._path} {words}.",
            source=self._form.source,
        )

    def _unusable(self, error: OSError) -> Failure:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The book {self._path} cannot be read, written or locked.",
            source=self._form.source,
            detail={"os_error": error.strerror or str(error)},
        )


def _is_json(line: bytes) -> bool:
    # A row is one JSON object, and no front part of one is itself JSON, so
    # a row cut short never reads.
    try:
        read_saved_json(line.decode("utf-8"))
    except ValueError:
        return False
    return True
