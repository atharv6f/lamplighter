"""The port that reads artifacts, their earlier versions and what they say."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

from lamplighter.ports.artifact_look_up import SavedLookUp
from lamplighter.ports.artifact_store import ArtifactType, Look
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.thing_change import ChangedBy


@dataclass(frozen=True, slots=True)
class ArtifactHead:
    """What an artifact is, without its parts. `deleted_at` is None while it is kept."""

    artifact_id: str
    type: ArtifactType
    title: str
    kept_here: bool
    outside: bool
    version: int
    made_at: str
    changed_at: str
    deleted_at: str | None


@dataclass(frozen=True, slots=True)
class ArtifactPart:
    """One part as it is at a version.

    `layout_since` and `contents_since` are the versions that last changed
    where it is and what it holds.
    """

    part_id: str
    kind: str
    parent: str | None
    name: str
    settings: JsonObject
    body: JsonObject
    layout_since: int
    contents_since: int


@dataclass(frozen=True, slots=True)
class ArtifactAt:
    """An artifact at one version: its look, and its parts in reading order.

    Each part comes before the parts under it. `head` is as it is now. `tab` is None
    for all of it. For what one of its tabs holds alone, it is that tab's id, and
    `others` are the parts of the other tabs, which a formula of it may use.
    """

    head: ArtifactHead
    version: int
    look: Look
    parts: tuple[ArtifactPart, ...]
    tab: str | None = None
    others: tuple[ArtifactPart, ...] = ()


@dataclass(frozen=True, slots=True)
class ArtifactVersion:
    """One version: who made it, when, and the line that says what it was.

    `layout` says that it changed the layout or the look, not only contents.
    `parts` says that it changed, added, moved or took out a part.
    `titled` says that it gave the artifact its title or another one.
    `back_to` is the version it put back, when it did, and `undid` says that
    it took back what an earlier version had changed.
    """

    version: int
    at: str
    by: ChangedBy
    line: str
    layout: bool
    parts: bool
    titled: bool
    back_to: int | None = None
    undid: bool = False


@dataclass(frozen=True, slots=True)
class TakenOutRow:
    """A row you took out: the part it was under, and its cells by their columns."""

    parent: str | None
    cells: JsonObject


@dataclass(frozen=True, slots=True)
class YourHand:
    """What you yourself last did to the rows of a sheet, in the app.

    `cells` holds, by the row's id, the columns whose cell you wrote last, each
    with what stood there before you wrote. An emptied cell is one of them, and
    None stood in a cell that was empty. `taken_out` are the rows you took out
    and that are out still.
    """

    cells: Mapping[str, JsonObject] = field(default_factory=dict[str, JsonObject])
    taken_out: tuple[TakenOutRow, ...] = ()


@dataclass(frozen=True, slots=True)
class FoundArtifact:
    """An artifact a search found: by its title, or by a part and its words.

    `line` is the text around the found words. `part_id` is None when the
    title was found. For words in different places it is the first written
    part that holds one of them.
    """

    head: ArtifactHead
    part_id: str | None
    line: str


class ArtifactLibrary(Protocol):
    """Reads the artifacts. It saves nothing.

    Callers can rely on this:
    - `head`, `get`, `part_at` and `versions` don't ask who reads: the gate
      does, before the call. A run named in `versions` is a name too, and
      goes through the gate by itself. They give a deleted artifact too. Once it is
      emptied, `get` and `part_at` give None and `versions` none, and `head` still says
      that it was there, with no title. An id that was never made gives
      None, and no version.
    - `get` of an earlier version gives exactly the parts and the look it
      had. A version that was never made gives None.
    - `kept_here` says whether the asker may know of private artifacts.
      Without it, `all` and `find` give what they would give if there were
      none, the `limit` included. Neither gives a deleted one.
    - `your_hand` counts only what you did in the app, up to that version. What
      a chat or a job wrote there later is no longer yours. Going back to an
      earlier version writes no cell of your own: all it changes is as if a run
      had written it.
    - `with_setting` gives those that have a part now whose setting is that
      text, and leaves out what `all` leaves out.
    - `deleted` gives the deleted ones, kept ones too, until each is
      emptied. It is for the owner alone.
    - `find` takes what was typed. Every word must be somewhere in the
      artifact, and the last one may be half typed. A title that holds the
      whole words comes first, then a title with the last one half typed,
      then one part in the same two steps, then words that stand in
      different places, and in each the newest change first. An artifact is
      given once.
    - A search of over 256 characters or a `limit` over 1,000 is
      `invalid_input`.
    - `find` looks only at what the artifact says now, and of a row only at
      the cells whose column is there.
    - `mark` is a short text that differs once any artifact was made, changed,
      deleted or brought back.
    - An expected failure is returned, never raised.
    """

    async def head(self, artifact_id: str) -> ArtifactHead | None | Failure:
        """Give what the artifact is, without its parts."""
        ...

    async def get(self, artifact_id: str) -> ArtifactAt | None | Failure:
        """Give the artifact as it is now."""
        ...

    async def get_at(
        self, artifact_id: str, version: int
    ) -> ArtifactAt | None | Failure:
        """Give the artifact as it was at a version."""
        ...

    async def part_at(
        self, artifact_id: str, version: int, part_id: str
    ) -> ArtifactPart | None | Failure:
        """Give one part as it was at a version, or None when it was not there."""
        ...

    async def versions(self, artifact_id: str) -> tuple[ArtifactVersion, ...] | Failure:
        """Give every version, newest first."""
        ...

    async def your_hand(self, artifact_id: str, version: int) -> YourHand | Failure:
        """Give what you wrote and took out yourself, as it was at a version."""
        ...

    async def look_ups(self, artifact_id: str) -> tuple[SavedLookUp, ...] | Failure:
        """Give what last filled the tables of a sheet, in order, or none."""
        ...

    async def all(self, kept_here: bool) -> tuple[ArtifactHead, ...] | Failure:
        """Give every artifact that is not deleted, newest change first."""
        ...

    async def with_setting(
        self, name: str, value: str, kept_here: bool
    ) -> tuple[ArtifactHead, ...] | Failure:
        """Give each with a part whose setting `name` is `value`, newest first."""
        ...

    async def mark(self) -> str | Failure:
        """Give the mark of all artifacts together, as they are now."""
        ...

    async def deleted(self) -> tuple[ArtifactHead, ...] | Failure:
        """Give every deleted artifact not emptied yet, the newest delete first."""
        ...

    async def find(
        self, typed: str, limit: int, kept_here: bool
    ) -> tuple[FoundArtifact, ...] | Failure:
        """Give at most `limit` artifacts that hold what was typed."""
        ...
