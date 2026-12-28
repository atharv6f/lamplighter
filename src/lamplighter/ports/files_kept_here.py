"""The port that knows which files a model on this Mac wrote."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class FileKeptHere:
    """One file that is there now, and that a run kept on this Mac wrote.

    `path` is its whole path. `name` is the path as a chat calls it: from the
    work folder for a file in it, and whole for any other. `writer` is who wrote
    in it, as `keep` or `begin` was told, or None when more than one did. `top`
    is the work folder or the scratch folder when it lies in one, and its own
    folder when it doesn't. `is_target` says that the target is the file itself,
    and no folder above it. A folder that can't be listed is given as one file.
    """

    path: str
    name: str
    writer: str | None
    top: str
    is_target: bool = False


class FilesKeptHere(Protocol):
    """Keeps which files the runs on this Mac's own model wrote, by path.

    A target is a path as the tools give one: from the work folder, or whole for
    a file outside it. The target `.` stands for every folder a command may
    write in, the scratch folder among them.
    Callers can rely on this:

    - `at` gives each file at or under the target that is there now, and that
      was kept by `keep` or `settle`. A file that moved since within a folder a
      command may write in is given at its new place, if it is the same file on
      the disk. A target counts however the disk lets it be written: in another
      case, with its accents apart, or through a link.
    - What a command between `begin` and `settle` changed is given by `at` from
      the moment it changed, also after a kill in between. The disk's own time
      of a file's last change decides, which no command can set back. So a file
      that you or another run changed in the same stretch is given too.
    - `gone` names the paths of kept files where none is now. `let_go` takes
      what is at such a path for another's, as long as it is the same file on
      the disk. An undo that puts the kept file back makes it kept again.
    - What the disk doesn't let it look at counts as still there.
    - An expected failure is returned, never raised.
    """

    async def at(self, target: str) -> tuple[FileKeptHere, ...] | Failure:
        """Give each kept file at or under the target that is there now, by path."""
        ...

    async def keep(self, target: str, writer: str) -> None | Failure:
        """Keep one file from now on, as written by the writer."""
        ...

    async def drop(self, target: str) -> None | Failure:
        """Take back the `keep` of a file whose write did not happen."""
        ...

    async def begin(self, writer: str) -> int | Failure:
        """Note that a command of the writer starts, and give the note's number."""
        ...

    async def settle(self, number: int) -> None | Failure:
        """Keep every file changed since the note was made, and end the note."""
        ...

    async def gone(self) -> tuple[str, ...] | Failure:
        """Give the paths on the list where no kept file is now."""
        ...

    async def let_go(self, paths: Sequence[str]) -> None | Failure:
        """Take the file at each path for another's, where one is there now."""
        ...
