"""The port for what was sent out from artifacts, and its record."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.handed_file import HandedFile

type SendPlace = Literal[
    "google_drive", "notion", "gmail", "word", "pages", "calendar", "slack"
]


@dataclass(frozen=True, slots=True)
class SettledFile:
    """The file of a copy that changes were last settled with.

    `part_ids` has for each part of the text in it the part of the artifact it
    is, or None for one that you left out. `version` is the artifact's version
    then.
    """

    file: HandedFile
    part_ids: tuple[str | None, ...]
    version: int


@dataclass(frozen=True, slots=True)
class ArtifactSend:
    """A copy of an artifact that you pressed to send somewhere.

    For a page it is what a button on it proposed to do there, and no copy of it.
    `version` is the artifact's version it was made from. `session_id` is the
    session whose run asks you and sends it, which knows how it went. It is None
    for a copy that another app on this Mac opened, which nobody was asked about.
    `file` is the file that was made for it, or None for a place that takes text.
    `settled` is the file that came back last, once you chose what to do with the
    changes in it. `tab` is the tab it is a copy of, or None when the artifact had
    no tabs.
    """

    send_id: str
    artifact_id: str
    version: int
    place: SendPlace
    made_at: str
    session_id: str | None
    file: HandedFile | None = None
    settled: SettledFile | None = None
    tab: str | None = None
    v: int = 1


class ArtifactSends(Protocol):
    """The copies of each artifact. `ActStore.save` adds and settles them.

    Callers can rely on this:

    - `of` gives an artifact's copies, the newest first, and nothing for an
      artifact there is none of. A deleted artifact's are given still.
    - `get` gives one copy, or None for an id there is no copy of.
    - The bytes of a copy's files are kept while the copy is there.
    - Emptying a deleted artifact removes its copies.
    """

    async def of(self, artifact_id: str) -> tuple[ArtifactSend, ...] | Failure:
        """Give the artifact's copies, the newest first."""
        ...

    async def get(self, send_id: str) -> ArtifactSend | None | Failure:
        """Give the copy with this id."""
        ...
