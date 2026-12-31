"""The deleted things of the tests' link: there are none, and nothing deletes any."""

from collections.abc import Set
from typing import cast

from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.comment_delete import NO_HELPERS, CommentDelete
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.send_delete import SendDelete
from lamplighter.ports import (
    ActStore,
    ArtifactComments,
    ArtifactHead,
    ArtifactLibrary,
    ArtifactSends,
    ArtifactStore,
    DeletedThing,
    Failure,
    ThingName,
)
from tests.loop_kit import Loop


class NothingDeleted:
    """A store with nothing deleted in it. Satisfies DeletedStore."""

    async def get(self, name: ThingName) -> DeletedThing | None | Failure:
        """Give None: this was never deleted."""
        return None

    async def kept(self) -> tuple[DeletedThing, ...] | Failure:
        """Give no deleted thing."""
        return ()

    async def blobs_of(self, name: ThingName) -> frozenset[str] | Failure:
        """Give no hash."""
        return frozenset()


class NoArtifacts:
    """The one read of ArtifactLibrary that this link makes."""

    async def deleted(self) -> tuple[ArtifactHead, ...] | Failure:
        """Give no artifact."""
        return ()


def _no_files(hashes: Set[str]) -> None:
    raise AssertionError(f"the tests' link emptied files: {hashes}")


def _no_packets(session_id: str) -> bool:
    raise AssertionError(f"the tests' link emptied {session_id}")


def kept_things(loop: Loop) -> KeptThings:
    """Give the parts of a link with nothing deleted, over the loop's memory."""
    artifacts = ArtifactStores(
        store=cast(ArtifactStore, None),
        library=cast(ArtifactLibrary, NoArtifacts()),
        comments=cast(ArtifactComments, None),
        sends=cast(ArtifactSends, None),
    )
    return KeptThings(
        NothingDeleted(),
        loop.memory,
        artifacts,
        CommentDelete(NO_HELPERS, loop.log, cast(ActStore, None)),
        SendDelete(loop.log, cast(ActStore, None)),
        _no_files,
        _no_packets,
        lambda: True,
    )
