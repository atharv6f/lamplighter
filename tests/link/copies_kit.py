"""Copies of a made-up repository on a link, with sessions that worked in them."""

import asyncio
import dataclasses
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
    InMemoryRepoHost,
    InMemoryWorkspace,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core import NoCoding
from lamplighter.ports import Failure, RepoHost, Snapshot, WorkspaceHandle
from tests.fake_clock import FakeClock
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.link.test_notices import context_of
from tests.workspace_kit import CODE_RULES, REPOS, code_request

FIRST, SECOND, THIRD = "w" + "1" * 16, "w" + "2" * 16, "w" + "3" * 16
GIT_GONE = Failure(
    kind="unavailable", effect="none", message="git is gone.", source="made-up"
)
EARLY, LATE = "2026-12-01T09:00:00.000Z", "2026-12-01T10:00:00.000Z"


@dataclass
class CopiesBench:
    """Made-up copies, a log of sessions, and the link that reads both."""

    workspace: InMemoryWorkspace
    log: InMemoryEventLog = field(default_factory=lambda: InMemoryEventLog({}, 200_000))
    blobs: InMemoryBlobStore = field(default_factory=lambda: InMemoryBlobStore(10**8))
    holders: dict[str, str] | None = field(default_factory=dict[str, str])
    coding_on: bool = True
    host: RepoHost | NoCoding = field(default_factory=lambda: InMemoryRepoHost(()))
    github: dict[str, str] = field(default_factory=lambda: {"shop": "made-up/shop"})

    def context(self) -> LinkContext:
        coding = LinkCoding(
            copies=self._copies, holders=lambda: self.holders, host=lambda: self.host
        )
        record = RunRecordParts(
            effects=InMemoryEffectLedger(FakeClock(), 10**6),
            blobs=self.blobs,
            undoer=None,
            summarized_by=frozenset(),
        )
        own = OwnParts([SessionShelf(), coding, record])
        return dataclasses.replace(context_of(self.log), own=own)

    def make(self, workspace_id: str, at: str = EARLY) -> WorkspaceHandle:
        made = asyncio.run(self.workspace.create(workspace_id, code_request(), at))
        assert isinstance(made, WorkspaceHandle), made
        return made

    def save(self, handle: WorkspaceHandle, files: dict[str, bytes]) -> Snapshot:
        for path, data in files.items():
            place = Path(handle.folder) / path
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(data)
        saved = asyncio.run(self.workspace.diff(handle.workspace_id, LATE))
        assert isinstance(saved, Snapshot), saved
        return saved

    def worked_in(self, session: str, workspace_id: str, began: int = 0) -> None:
        """Save a session whose run works in the copy, begun `began` seconds in."""
        made = Log(pos=began, session=session)
        copy = {"workspace_id": workspace_id, "mode": "code", "tainted": False}
        events = (made.started(), made.run(workspace=copy))
        asyncio.run(save_made(self.log, *events))

    def _copies(self) -> Copies | None:
        if not self.coding_on:
            return None
        return Copies(
            self.workspace,
            {"shop": CODE_RULES},
            {"shop": "main"},
            self.github,
        )


def copies_bench(folder: Path) -> CopiesBench:
    return CopiesBench(InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES}))


def failing(failure: Failure) -> object:
    """Give a method that always fails with `failure`."""

    async def fails(*args: object) -> Failure:
        del args
        return failure

    return fails
