"""Opens a reader's real browser for the tools provider, and keeps the guard's log.

Each open is a new start, with new names. The guard's lines are read as
they come, kept for the next result's network line, and written to the
log file, one per browser in a chat and one per trial in a trial.
"""

import asyncio
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.browser.held_browser import HeldBrowser, OpenBrowser
from lamplighter.adapters.browser.leftovers import Leftovers
from lamplighter.adapters.browser.reader_start import (
    Reader,
    StartPlan,
    close_made,
    start,
)
from lamplighter.adapters.browser.run_lines import Fixture, Live, labels, names_for
from lamplighter.adapters.browser.settings import BrowserSettings
from lamplighter.ports import Clock, Failure, IdSource, JsonObject

_BROWSER_FOLDER = Path(__file__).parent


@dataclass(frozen=True, slots=True)
class ReaderPlace:
    """What every browser of one process is started with.

    `owner` and `token` are the process's id and run token, which tie each
    container to this process for the sweep. `log_path` gives the file the
    guard's lines go to, from the 12 characters that name a browser.
    """

    settings: BrowserSettings
    mode: Live | Fixture
    docker: DockerRunner
    leftovers: Leftovers
    clock: Clock
    ids: IdSource
    owner: int
    token: str
    client_version: str
    log_path: Callable[[str], Path]


def browser_opener(place: ReaderPlace) -> OpenBrowser:
    """Give the function a provider calls to start each of its browsers."""

    async def open_browser() -> HeldBrowser | Failure:
        unique = _unique(place.ids)
        plan = StartPlan(
            settings=place.settings,
            mode=place.mode,
            names=names_for(unique),
            tied_to=tuple(labels(place.owner, place.token)),
            guard_path=_BROWSER_FOLDER / "egress_guard.py",
            seccomp_path=_BROWSER_FOLDER / "seccomp.json",
            client_version=place.client_version,
        )
        reader = await start(plan, place.docker, place.leftovers, place.clock)
        if isinstance(reader, Failure):
            return reader
        return _held(place, reader, place.log_path(unique))

    return open_browser


def _held(place: ReaderPlace, reader: Reader, log: Path) -> HeldBrowser:
    kept: list[JsonObject] = []
    reading = asyncio.ensure_future(_read_guard(reader.guard_lines, kept, log))
    guard = reader.made.guard_process

    def take() -> list[JsonObject]:
        taken = list(kept)
        kept.clear()
        return taken

    async def close() -> None:
        await close_made(reader.made, place.docker, place.leftovers, place.clock)
        # The guard's output has ended with its container, so the reading
        # has its last line; a cancel ends it if Docker kept the pipe open.
        reading.cancel()

    return HeldBrowser(
        session=reader.session,
        guard_ended=lambda: guard is None or guard.returncode is not None,
        guard_lines=take,
        close=close,
        sign_in_values=frozenset(),
    )


async def _read_guard(
    lines: asyncio.StreamReader, kept: list[JsonObject], log: Path
) -> None:
    # Every line the guard prints is one JSON object of its own making.
    # A line that is not is kept out of the result and the log alike.
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as written:
        while line := await lines.readline():
            try:
                said: object = json.loads(line)
            except ValueError:
                continue
            if isinstance(said, dict):
                kept.append(cast(JsonObject, said))
                # A line is short, so it is written at once, and flushed,
                # so a kill leaves every line before it in the file.
                written.write(json.dumps(said, sort_keys=True) + "\n")
                written.flush()


def _unique(ids: IdSource) -> str:
    # Names take 12 hex characters, which a hash gives of any id.
    return hashlib.sha256(ids.new_id().encode()).hexdigest()[:12]
