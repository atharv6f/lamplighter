"""The commits that wait for a check, that are being checked, and that are done.

Each request is one file, and the folder it is in says where it stands:
`waiting`, `running/<copy>` for the copy of the code it is checked in, or
`done`. A move between folders is one step on the disk, so a queue killed
part way holds each request once, and two that take at the same moment
never get the same one.
"""

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from scripts.mac_checks.one_command import Ended


@dataclass(frozen=True)
class Request:
    """One commit to check, and who asked."""

    number: int
    commit: str
    checks: tuple[str, ...]
    asked_by: str


class WaitingLine:
    """The requests under one folder, oldest first."""

    def __init__(self, folder: Path) -> None:
        """Use the folder, making its parts when they are missing."""
        self._waiting = folder / "waiting"
        self._running = folder / "running"
        self._done = folder / "done"
        for part in (self._waiting, self._done):
            part.mkdir(parents=True, exist_ok=True)

    def add(self, commit: str, checks: Sequence[str], asked_by: str) -> Request:
        """Put a commit at the end of the line, under the next free number."""
        # Written whole under a name of its own first, so no run ever takes a
        # half-written request.
        draft = self._waiting / f"draft-{os.getpid()}"
        number = max(self._numbers(), default=0) + 1
        while True:
            request = Request(number, commit, tuple(checks), asked_by)
            draft.write_text(json.dumps(asdict(request)))
            try:
                # A link is refused when the name is taken, so two that ask
                # at the same moment never share a number.
                (self._waiting / f"{number}.json").hardlink_to(draft)
            except FileExistsError:
                number += 1
            else:
                draft.unlink()
                return request

    def take(self, copy: str) -> Request | None:
        """Move the oldest waiting request to those the copy runs, and give it."""
        running = self._running / copy
        running.mkdir(parents=True, exist_ok=True)
        for file in _in_order(self._waiting):
            try:
                return _read(file.rename(running / file.name))
            except FileNotFoundError:
                # The other copy took it first.
                continue
        return None

    def finish(self, copy: str, request: Request, result: Mapping[str, Ended]) -> None:
        """Move a request the copy ran to the done ones, with what was found."""
        file = self._running / copy / f"{request.number}.json"
        ended = {name: asdict(end) for name, end in result.items()}
        kept = asdict(request) | {"result": ended}
        file.write_text(json.dumps(kept, indent=2))
        file.rename(self._done / file.name)

    def put_back(self, copy: str) -> None:
        """Let a request that the copy was stopped in the middle of wait again.

        Only for the one that now holds the copy, since a request another
        is running would be taken twice.
        """
        for file in _in_order(self._running / copy):
            file.rename(self._waiting / file.name)

    def waiting(self) -> list[Request]:
        """Give the requests nobody has started on."""
        return [_read(file) for file in _in_order(self._waiting)]

    def running(self) -> list[Request]:
        """Give the requests being checked now."""
        return [_read(file) for file in _in_order(self._running, "*/*.json")]

    def done(self) -> list[tuple[Request, dict[str, Ended]]]:
        """Give the finished requests, each with how its checks ended."""
        return [(_read(file), _read_result(file)) for file in _in_order(self._done)]

    def _numbers(self) -> list[int]:
        # In the order a request moves, so one that moves meanwhile is seen.
        files = [
            *self._waiting.glob("*.json"),
            *self._running.glob("*/*.json"),
            *self._done.glob("*.json"),
        ]
        return [int(file.stem) for file in files]


def _in_order(folder: Path, pattern: str = "*.json") -> list[Path]:
    return sorted(folder.glob(pattern), key=lambda file: int(file.stem))


def _read(file: Path) -> Request:
    kept = json.loads(file.read_text())
    return Request(
        kept["number"], kept["commit"], tuple(kept["checks"]), kept["asked_by"]
    )


def _read_result(file: Path) -> dict[str, Ended]:
    result = json.loads(file.read_text())["result"]
    return {name: Ended(**ended) for name, ended in result.items()}
