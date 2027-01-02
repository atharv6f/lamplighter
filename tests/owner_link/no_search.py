"""The search parts of the tests' link, which finds nothing in its stores in memory."""

import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteDeletedStore,
    SqliteLinkStore,
)
from lamplighter.app.link.search import SearchParts
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    ArtifactPart,
    ArtifactVersion,
    Failure,
    FoundArtifact,
    FoundInRun,
    FoundName,
    FoundText,
    SavedLookUp,
    YourHand,
)
from tests.loop_kit import Loop
from tests.saved_jobs_kit import NoJobs


class NoSessions:
    """A search of no saved words. Satisfies SessionSearch."""

    async def names(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundName, ...] | Failure:
        """Find no name."""
        return ()

    async def texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Find no text."""
        return ()

    async def open_texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Find no text."""
        return ()

    async def chats(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Find no chat."""
        return ()

    async def runs(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundInRun, ...] | Failure:
        """Find no run."""
        return ()


class NoArtifacts:
    """A library with no artifact in it. Satisfies ArtifactLibrary."""

    async def head(self, artifact_id: str) -> ArtifactHead | None | Failure:
        """Give none."""
        return None

    async def get(self, artifact_id: str) -> ArtifactAt | None | Failure:
        """Give none."""
        return None

    async def get_at(
        self, artifact_id: str, version: int
    ) -> ArtifactAt | None | Failure:
        """Give none."""
        return None

    async def part_at(
        self, artifact_id: str, version: int, part_id: str
    ) -> ArtifactPart | None | Failure:
        """Give none."""
        return None

    async def versions(self, artifact_id: str) -> tuple[ArtifactVersion, ...] | Failure:
        """Give none."""
        return ()

    async def all(self, kept_here: bool) -> tuple[ArtifactHead, ...] | Failure:
        """Give none."""
        return ()

    async def with_setting(
        self, name: str, value: str, kept_here: bool
    ) -> tuple[ArtifactHead, ...] | Failure:
        """Give none."""
        return ()

    async def your_hand(self, artifact_id: str, version: int) -> YourHand | Failure:
        """Give nothing you did."""
        return YourHand()

    async def look_ups(self, artifact_id: str) -> tuple[SavedLookUp, ...] | Failure:
        """Give none."""
        return ()

    async def mark(self) -> str | Failure:
        """Give the mark of no artifacts."""
        return "none"

    async def deleted(self) -> tuple[ArtifactHead, ...] | Failure:
        """Give none."""
        return ()

    async def find(
        self, typed: str, limit: int, kept_here: bool
    ) -> tuple[FoundArtifact, ...] | Failure:
        """Find none."""
        return ()


def search_parts(loop: Loop) -> SearchParts:
    """Give the search parts of a link with nothing in it to find but its facts."""
    # Neither is read, since no artifact is found.
    unread = sqlite3.connect(":memory:")
    return SearchParts(
        sessions=NoSessions(),
        artifacts=NoArtifacts(),
        links=SqliteLinkStore(unread),
        deleted=SqliteDeletedStore(unread),
        memory=loop.memory,
        jobs=NoJobs(),
        configs=InMemoryConfigStore(lambda _record: None),
        rollout=InMemoryRolloutLedger(),
    )
