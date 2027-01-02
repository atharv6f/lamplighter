"""Gives a Word file as the text a document is written as."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import count

from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_looks import PLAIN
from lamplighter.ports import (
    FIRST,
    ArtifactAt,
    ArtifactForm,
    ArtifactHead,
    Failure,
    NotText,
    PartDraft,
    WordReader,
    added,
)


@dataclass(frozen=True, slots=True)
class WordText:
    """What a Word file says, empty for nothing, and what did not come along."""

    text: str
    left_out: tuple[NotText, ...] = ()


async def word_text(
    reader: WordReader, documents: ArtifactForm, data: bytes
) -> WordText | Failure:
    """Read the file. `documents` is the form that writes its parts.

    What the model reads of a file and what a document is made of are this same
    text, so the two never differ.
    """
    found = await reader.read(data)
    if isinstance(found, Failure):
        return found
    # A long file takes seconds, in which the service must do other things.
    text = await asyncio.to_thread(_written, documents, found.parts)
    return WordText(text, found.left_out)


def _written(documents: ArtifactForm, parts: Sequence[PartDraft]) -> str:
    # A form writes the parts of an artifact, so they are put in one that is
    # never saved.
    ids = count(1)
    edits = added(parts, None, FIRST, lambda: f"p-{next(ids):012x}")
    head = ArtifactHead(
        artifact_id="a-000000000000",
        type=documents.type,
        title="",
        kept_here=False,
        outside=True,
        version=1,
        made_at="",
        changed_at="",
        deleted_at=None,
    )
    at = with_edits(ArtifactAt(head, 1, PLAIN, ()), edits)
    return documents.written(at, [part.part_id for part in at.parts])
