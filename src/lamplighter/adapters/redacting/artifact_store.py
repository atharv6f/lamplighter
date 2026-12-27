"""Artifact stores that scrub the secrets in use out of every value they save."""

import dataclasses
from typing import TYPE_CHECKING, get_type_hints

from lamplighter.adapters.redacting.changed_by import scrubbed_by
from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import (
    ArtifactChange,
    ArtifactComment,
    ArtifactComments,
    ArtifactEdit,
    ArtifactStore,
    Asker,
    ByRun,
    ByYou,
    ChangedBy,
    Failure,
    JsonObject,
    NewArtifact,
    NewComment,
    NewCommentLine,
    SavedVersion,
    check_nesting,
    from_plain,
    to_plain,
)

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

_STORE = "artifact store"
_COMMENTS = "artifact comments"
_SOURCE = "redacting"


class RedactingArtifactStore:
    """Scrubs an artifact and each change of it, then saves. Satisfies ArtifactStore.

    Every text is scrubbed before the store compares it with what is saved,
    so the same change again is still the same.
    """

    def __init__(self, inner: ArtifactStore, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def make(self, new: NewArtifact) -> SavedVersion | Failure:
        """Make the scrubbed artifact in `inner`."""
        wrong = check_nesting(new.parts, _SOURCE)
        if wrong is not None:
            return wrong
        clean = _scrubbed(self._redaction, _STORE, new)
        return clean if isinstance(clean, Failure) else await self._inner.make(clean)

    async def save(self, change: ArtifactChange) -> SavedVersion | Failure:
        """Save the scrubbed change in `inner`."""
        wrong = check_nesting(change.edits, _SOURCE)
        if wrong is not None:
            return wrong
        # An edit's fields don't say which edit it is, so each is read back
        # as what it was, and the change is scrubbed without them.
        edits: list[ArtifactEdit] = []
        for edit in change.edits:
            clean = _scrubbed(self._redaction, _STORE, edit)
            if isinstance(clean, Failure):
                return clean
            edits.append(clean)
        bare = dataclasses.replace(change, edits=())
        rest = _scrubbed(self._redaction, _STORE, bare)
        if isinstance(rest, Failure):
            return rest
        return await self._inner.save(dataclasses.replace(rest, edits=tuple(edits)))

    async def delete(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        """Delete it in `inner`."""
        return await self._inner.delete(artifact_id, self._by(by), asker)

    async def bring_back(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        """Bring it back in `inner`."""
        return await self._inner.bring_back(artifact_id, self._by(by), asker)

    async def empty(self, artifact_id: str, by: ChangedBy) -> None | Failure:
        """Empty it in `inner`."""
        return await self._inner.empty(artifact_id, self._by(by))

    def _by(self, by: ChangedBy) -> ChangedBy:
        return scrubbed_by(self._redaction, _STORE, by)


class RedactingArtifactComments:
    """Scrubs a comment and each line of it, then saves. Satisfies ArtifactComments."""

    def __init__(self, inner: ArtifactComments, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def add(self, comment: NewComment) -> None | Failure:
        """Save the scrubbed comment in `inner`."""
        clean = _scrubbed(self._redaction, _COMMENTS, comment)
        return clean if isinstance(clean, Failure) else await self._inner.add(clean)

    async def add_line(
        self, line: NewCommentLine, by: ChangedBy, asker: Asker, outside: bool
    ) -> None | Failure:
        """Add the scrubbed line in `inner`."""
        clean = _scrubbed(self._redaction, _COMMENTS, line)
        if isinstance(clean, Failure):
            return clean
        clean_by = scrubbed_by(self._redaction, _COMMENTS, by)
        return await self._inner.add_line(clean, clean_by, asker, outside)

    async def on(self, artifact_id: str) -> tuple[ArtifactComment, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.on(artifact_id)

    async def get(self, comment_id: str) -> ArtifactComment | None | Failure:
        """Give what `inner` gives."""
        return await self._inner.get(comment_id)

    async def waiting(self) -> tuple[ArtifactComment, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.waiting()

    async def mark(self) -> str | Failure:
        """Give what `inner` gives."""
        return await self._inner.mark()

    async def in_chat(self, session_id: str) -> tuple[ArtifactComment, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.in_chat(session_id)


def _scrubbed[T: "DataclassInstance"](
    redaction: Redaction, store: str, record: T
) -> T | Failure:
    # Field by field, since who made a change is one of two records that
    # their saved form alone doesn't tell apart.
    hints = get_type_hints(type(record))
    clean: dict[str, object] = {}
    for field in dataclasses.fields(record):
        value = getattr(record, field.name)
        if isinstance(value, ByYou | ByRun):
            clean[field.name] = scrubbed_by(redaction, store, value)
            continue
        plain: JsonObject = {"value": to_plain(value)}
        scrubbed = redaction.json(store, plain)
        if isinstance(scrubbed, Failure):
            return scrubbed
        if scrubbed is plain:
            continue
        try:
            clean[field.name] = from_plain(hints[field.name], scrubbed["value"])
        except ValueError:
            return Failure(
                kind="invalid_input",
                effect="none",
                message="A secret's value is in a field that is not free text.",
                source=_SOURCE,
            )
    return dataclasses.replace(record, **clean)
