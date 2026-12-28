"""The port for the copies of artifacts that were sent out, and its record."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.handed_file import HandedFile

type SendPlace = Literal["google_drive", "notion", "gmail"]


@dataclass(frozen=True, slots=True)
class ArtifactSend:
    """A copy of an artifact that you pressed to send somewhere.

    `version` is the artifact's version it was made from. `session_id` is the
    session whose run asks you and sends it, which knows how it went. `file` is
    the file that was made for it, or None for a place that takes text.
    """

    send_id: str
    artifact_id: str
    version: int
    place: SendPlace
    made_at: str
    session_id: str
    file: HandedFile | None = None
    v: int = 1


class ArtifactSends(Protocol):
    """The copies of each artifact. `ActStore.save` adds one, with what starts it.

    Callers can rely on this:

    - `of` gives an artifact's copies, the newest first, and nothing for an
      artifact there is none of. A deleted artifact's are given still.
    - `get` gives one copy, or None for an id there is no copy of.
    - The bytes of a copy's file are kept while the copy is there.
    - Emptying a deleted artifact removes its copies.
    """

    async def of(self, artifact_id: str) -> tuple[ArtifactSend, ...] | Failure:
        """Give the artifact's copies, the newest first."""
        ...

    async def get(self, send_id: str) -> ArtifactSend | None | Failure:
        """Give the copy with this id."""
        ...
