"""The port that knows which files a model on this Mac wrote."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class FileKeptHere:
    """One file that is there now, and that a run kept on this Mac wrote.

    `path` is its whole path. `name` is the path as a chat calls it: from the
    work folder for a file in it, and whole for any other. `session_id` is the
    session that wrote in it last, or None when that isn't known.
    """

    path: str
    name: str
    session_id: str | None


class FilesKeptHere(Protocol):
    """Keeps which files a run on this Mac's own model wrote, by path.

    A target is a path as the tools give one: from the work folder, or whole for
    a file outside it. The target `.` stands for every folder a command may
    write in, the scratch folder among them.
    Callers can rely on this:

    - `at` gives each file at or under the target that is there now, and that
      was kept by `keep` or `settle`. A file that moved since within a folder a
      command may write in is given at its new place, if it is the same file on
      the disk.
    - What a command between `begin` and `settle` changed is given by `at` from
      the moment it changed, also after a kill in between. The disk's own time
      of a file's last change decides, which no command can set back. So a file
      that you or another run changed in the same stretch is given too.
    - `gone` names the kept files that are not there now, wherever they were.
      `let_go` forgets those of the given paths where a file is there again, and
      leaves the rest.
    - An expected failure is returned, never raised.
    """

    async def at(self, target: str) -> tuple[FileKeptHere, ...] | Failure:
        """Give each kept file at or under the target that is there now, by path."""
        ...

    async def keep(self, target: str, session_id: str) -> None | Failure:
        """Keep one file from now on, as written by the session."""
        ...

    async def drop(self, target: str) -> None | Failure:
        """Take back the `keep` of a file whose write did not happen."""
        ...

    async def begin(self, session_id: str) -> int | Failure:
        """Note that a command of the session starts, and give the note's number."""
        ...

    async def settle(self, number: int) -> None | Failure:
        """Keep every file changed since the note was made, and end the note."""
        ...

    async def gone(self) -> tuple[str, ...] | Failure:
        """Give the paths of the kept files that are not there now."""
        ...

    async def let_go(self, paths: Sequence[str]) -> None | Failure:
        """Forget each of the paths where another run has made a file since."""
        ...
