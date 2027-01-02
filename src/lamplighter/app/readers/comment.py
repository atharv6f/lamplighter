"""Reads what a comment on an artifact is."""

from dataclasses import dataclass

from lamplighter.app.readers.gone import gone
from lamplighter.core import Deleted, Thing
from lamplighter.ports import (
    ArtifactComments,
    ArtifactLibrary,
    DeletedStore,
    Failure,
    ThingName,
)


@dataclass(frozen=True)
class CommentReader:
    """Reads the comments. One is kept here when the artifact is, which it is on."""

    comments: ArtifactComments
    library: ArtifactLibrary
    deleted: DeletedStore

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the comment, titled by what you wrote first."""
        comment = await self.comments.get(name.id)
        if isinstance(comment, Failure):
            return comment
        if comment is None:
            return await gone(self.deleted, name)
        head = await self.library.head(comment.artifact_id)
        if head is None or isinstance(head, Failure):
            return head
        if head.deleted_at is not None:
            return Deleted(name, head.kept_here)
        first, last = comment.lines[0], comment.lines[-1]
        return Thing(name, first.text, head.kept_here, head.outside, str(last.number))
