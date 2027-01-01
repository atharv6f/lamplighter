"""The port that makes and changes artifacts: documents, slides, sheets and more."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol

from lamplighter.ports.artifact_comments import NewCommentLine
from lamplighter.ports.artifact_look_up import SavedLookUp
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.read_gate import Asker
from lamplighter.ports.thing_change import ChangedBy
from lamplighter.ports.thing_name import ThingName

# The type says how the parts are read. The store keeps all five alike.
type ArtifactType = Literal["document", "slides", "sheet", "page", "whiteboard"]
type Spacing = Literal["tight", "normal", "airy"]

# The kinds of part the store itself knows. A row's body holds its cells, by the id
# of the column each is in. A row and its columns sit under the same part. A tab
# holds an artifact of its own, and stands at the top, where then are only tabs.
ROW = "row"
COLUMN = "column"
TAB = "tab"

# Where a part goes when it is not put right after another one.
FIRST = "first"
LAST = "last"


@dataclass(frozen=True, slots=True)
class Look:
    """The colors, fonts and spacing of one artifact, which keeps its own copy.

    A color is `#` and six small hex digits. A font's name is letters,
    digits and spaces. So all of a look can be written into a page's style
    and hold nothing else, but for `name`, which is free text and must
    never go there. Sizes are in points.
    """

    name: str
    page: str
    text: str
    quiet: str
    accent: str
    heading_font: str
    text_font: str
    heading_size: int
    text_size: int
    spacing: Spacing
    corners: int


@dataclass(frozen=True, slots=True)
class AddPart:
    """Puts a new part under `parent`, or at the top, after a part or at an end.

    `after` is a part's id, `FIRST` or `LAST`. `settings` is part of the
    layout, such as which columns show, and `body` is what the part holds.
    `words` is the plain text of the body, for the search. A row's words
    are worked out from its cells, and those of a part with an empty body
    are its name. What is given for these is not used.
    """

    part_id: str
    kind: str
    parent: str | None
    after: str
    body: JsonObject = field(default_factory=dict[str, JsonValue])
    words: str = ""
    name: str = ""
    settings: JsonObject = field(default_factory=dict[str, JsonValue])


@dataclass(frozen=True, slots=True)
class WritePart:
    """Replaces what a part holds. `read_at` is as `ArtifactStore` says."""

    part_id: str
    read_at: int
    body: JsonObject
    words: str = ""


@dataclass(frozen=True, slots=True)
class WriteCells:
    """Writes some cells of a row, by their columns' ids. None empties a cell."""

    part_id: str
    read_at: int
    cells: Mapping[str, JsonValue]


@dataclass(frozen=True, slots=True)
class MovePart:
    """Puts a part, with all that is under it, in another place."""

    part_id: str
    read_at: int
    parent: str | None
    after: str


@dataclass(frozen=True, slots=True)
class ShapePart:
    """Changes a part's name and settings."""

    part_id: str
    read_at: int
    name: str
    settings: JsonObject


@dataclass(frozen=True, slots=True)
class TakeOutPart:
    """Takes a part out, with all that is under it."""

    part_id: str
    read_at: int


@dataclass(frozen=True, slots=True)
class SetLook:
    """Gives the artifact another look."""

    read_at: int
    look: Look


@dataclass(frozen=True, slots=True)
class SetTitle:
    """Gives the artifact another title. `before` is the title the writer read."""

    before: str
    title: str


@dataclass(frozen=True, slots=True)
class GoBack:
    """Makes every part, and the look, as they were at version `to`.

    The title stays: it is a name, and links and search use it.
    """

    to: int
    read_at: int


@dataclass(frozen=True, slots=True)
class GoBackLayout:
    """Makes the layout and the look as they were at `to`, and keeps the contents.

    The rows are contents. A row stays in the list it is in, if that list
    was there at `to`. If not, it goes to the list it was in then. If it
    was in none, it goes with its list, and comes back with it.
    """

    to: int
    read_at: int


@dataclass(frozen=True, slots=True)
class TakeBack:
    """Makes what `version` changed as it was before it, and leaves the rest.

    The title stays, also when that version changed nothing else.
    `read_at` is `version`, or a later one when you agreed to lose what
    the versions up to it changed in the same places.
    """

    version: int
    read_at: int


type ArtifactEdit = (
    AddPart
    | WritePart
    | WriteCells
    | MovePart
    | ShapePart
    | TakeOutPart
    | SetLook
    | SetTitle
    | GoBack
    | GoBackLayout
    | TakeBack
)


@dataclass(frozen=True, slots=True)
class NewArtifact:
    """An artifact to make, with its first parts.

    `made_from` names what it was made from, such as another artifact, whose
    private and outside marks it gets. For a thing of another kind the
    caller says so itself, with the marks the gate gave for it, in `asker`
    and `outside`, which are as in `ArtifactChange`.
    """

    artifact_id: str
    type: ArtifactType
    title: str
    look: Look
    parts: tuple[AddPart, ...]
    by: ChangedBy
    asker: Asker
    outside: bool
    line: str = ""
    made_from: tuple[ThingName, ...] = ()


@dataclass(frozen=True, slots=True)
class ArtifactChange:
    """Edits to save together, or not at all.

    `change_id` is the change's own id, such as a tool call's key or a
    client's request id. `asker` is `private_run` also for what you write
    beside a private chat. `outside` says that the writer has read text
    from outside. `line` is what Earlier versions shows. `comment_line`
    answers a comment in the same save. `look_ups` are what filled the tables
    with these edits, kept so that the same can be looked up again.
    """

    artifact_id: str
    change_id: str
    edits: tuple[ArtifactEdit, ...]
    by: ChangedBy
    asker: Asker
    outside: bool
    line: str = ""
    comment_line: NewCommentLine | None = None
    look_ups: tuple[SavedLookUp, ...] = ()


@dataclass(frozen=True, slots=True)
class SavedVersion:
    """The artifact's version after a save, and what the save changed.

    With no part, no title and no look, nothing was changed, and the
    version is the one before.
    """

    version: int
    parts: tuple[str, ...]
    title: bool
    look: bool


class ArtifactStore(Protocol):
    """Keeps artifacts in parts, and every version of them.

    Callers can rely on this:
    - A save is one transaction: the parts, the version, who made it, the
      links, the search and the comment's line are all saved, or none is.
    - The same `change_id` again writes nothing and gives the first answer.
      With another change under it, it is `conflict` with `detail["check"]`
      `same_change`. `make` does the same by the artifact's id. Once the
      artifact is deleted, the same change is `conflict` as any other.
    - `read_at` of an edit is the version at which its writer last read or
      wrote that part. When the part has changed since, the save is
      `conflict` with `detail["check"]` `part_changed`, and `detail["parts"]`
      names the parts. Cells of a row are compared one by one. Edits of
      other parts never clash. Edits of one save see each other.
    - At the top are only tabs or none. A save that would leave a tab beside
      another part is the same `conflict`, and names the parts that would be in
      no tab: the artifact got its tabs, or the parts, after the writer read it.
    - Taking a part out counts what was changed or added under it since,
      and so does going back for each part it would change. A column that
      goes, or moves to another list, counts the cells written in it since.
    - A part's id is never used twice, also after the part is gone: adding
      it again is `conflict` with `detail["check"]` `part_id_used`.
    - A part's JSON that goes over 32 levels deep is `invalid_input`, and so
      is a title, a name or a line that would not show as one line. A part
      over the store's size limit is `too_large`, a row with all its cells
      included, and so is one more part between the same two when thousands
      were put there one by one.
    - A part that was never there, an `after` that is not under `parent`, a
      cell of no column beside its row and a part put under itself are
      `invalid_input`. When going back would leave a part under nothing, it
      is `conflict` with `detail["check"]` `part_changed`.
    - A save that leaves everything as it was makes no version.
    - The look-ups of a change are kept in the same save, also when it changed
      nothing else. One takes the place of the same call for the same table, and
      of all that another run made.
    - `private` and `outside` of an artifact are never lost: a save by a
      private run makes it private, one by a writer that has read outside
      text marks it so, also when nothing else changed.
    - To `run`, a private artifact is one that was never made. Its id is
      still used, so `make` under it is `conflict`, and says no more.
    - A deleted artifact takes no save: `conflict` with `detail["check"]`
      `deleted`. `bring_back` gives it back whole. `empty` removes all it
      held from a deleted one, and its id is never given again. Each of the
      three gives None when it was already so.
    - An expected failure is returned, never raised.
    """

    async def make(self, new: NewArtifact) -> SavedVersion | Failure:
        """Save a new artifact at version 1."""
        ...

    async def save(self, change: ArtifactChange) -> SavedVersion | Failure:
        """Save the edits as the next version."""
        ...

    async def delete(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        """Take the artifact away, so that it can still be brought back."""
        ...

    async def bring_back(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        """Give a deleted artifact back as it was."""
        ...

    async def empty(self, artifact_id: str, by: ChangedBy) -> None | Failure:
        """Remove for good what a deleted artifact held, from the file too.

        While another process reads the file, the text can stay in the
        file's log until this is called again, or until the next start.
        """
        ...
