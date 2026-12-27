"""The commits that wait for a check, that are being checked, and that are done.

Each request is one file, and the folder it is in says where it stands:
`waiting`, `running` or `done`. A move between folders is one step on the
disk, so a queue killed part way holds each request once.
"""

import contextlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from scripts.mac_checks.one_command import Ended


@dataclass(frozen=True)
class Request:
    """One commit to check, and who asked."""

    number: int
    commit: str
    checks: tuple[str, ...]
    asked_by: str
    # The classes of screen tests to run. None named: all of them.
    screen_tests: tuple[str, ...] = ()


class WaitingLine:
    """The requests under one folder, oldest first."""

    def __init__(self, folder: Path) -> None:
        """Use the folder, making its parts when they are missing."""
        self._waiting = folder / "waiting"
        self._running = folder / "running"
        self._done = folder / "done"
        for part in (self._waiting, self._running, self._done):
            part.mkdir(parents=True, exist_ok=True)

    def add(
        self,
        commit: str,
        checks: Sequence[str],
        asked_by: str,
        screen_tests: Sequence[str] = (),
    ) -> Request:
        """Put a commit at the end of the line, under a number of its own.

        One at a time: two that add at the same moment may get one number.
        """
        number = max(self._numbers(), default=0) + 1
        request = Request(number, commit, tuple(checks), asked_by, tuple(screen_tests))
        _write(self._waiting / f"{number}.json", asdict(request))
        return request

    def take(self) -> Request | None:
        """Move the oldest waiting request to the running ones, and give it."""
        waiting = _in_order(self._waiting)
        if not waiting:
            return None
        taken = waiting[0].rename(self._running / waiting[0].name)
        return _request(json.loads(taken.read_text()))

    def finish(self, request: Request, result: Mapping[str, Ended]) -> None:
        """Move a running request to the done ones, with what was found."""
        ended = {name: asdict(end) for name, end in result.items()}
        name = f"{request.number}.json"
        _write(self._done / name, asdict(request) | {"result": ended})
        (self._running / name).unlink()

    def put_back(self) -> None:
        """Let a request that a run was stopped in the middle of wait again.

        Only for the one run going on, since a request another is checking
        would be taken twice.
        """
        for file in _in_order(self._running):
            file.rename(self._waiting / file.name)

    def waiting(self) -> list[Request]:
        """Give the requests nobody has started on."""
        return [_request(kept) for kept in _read_all(self._waiting)]

    def running(self) -> list[Request]:
        """Give the requests a run has taken and not finished."""
        return [_request(kept) for kept in _read_all(self._running)]

    def done(self) -> list[tuple[Request, dict[str, Ended]]]:
        """Give the finished requests, each with how its checks ended."""
        return [(_request(kept), _result(kept)) for kept in _read_all(self._done)]

    def _numbers(self) -> list[int]:
        # In the order a request moves, so one that moves meanwhile is seen.
        files = [
            *self._waiting.glob("*.json"),
            *self._running.glob("*.json"),
            *self._done.glob("*.json"),
        ]
        return [int(file.stem) for file in files]


def _in_order(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.json"), key=lambda file: int(file.stem))


def _read_all(folder: Path) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for file in _in_order(folder):
        # A run may move one on between the look and the read.
        with contextlib.suppress(FileNotFoundError):
            kept.append(json.loads(file.read_text()))
    return kept


def _write(file: Path, kept: dict[str, Any]) -> None:
    # Whole under another name first, so nobody reads half of it.
    draft = file.with_suffix(".draft")
    draft.write_text(json.dumps(kept, indent=2))
    draft.rename(file)


def _request(kept: dict[str, Any]) -> Request:
    return Request(
        kept["number"],
        kept["commit"],
        tuple(kept["checks"]),
        kept["asked_by"],
        # A request made before classes could be named holds none.
        tuple(kept.get("screen_tests", ())),
    )


def _result(kept: dict[str, Any]) -> dict[str, Ended]:
    return {name: Ended(**ended) for name, ended in kept["result"].items()}
