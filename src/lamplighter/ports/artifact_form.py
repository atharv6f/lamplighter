"""The port that turns an artifact's parts into text a model writes, and back.

There is one form for each type of artifact. The store keeps the parts of
all types alike and reads none of them, so what a part of a document or of a
sheet means is known here alone.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from lamplighter.ports.artifact_library import ArtifactAt, ArtifactPart
from lamplighter.ports.artifact_store import AddPart, ArtifactEdit, ArtifactType
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue

# Gives the id of one more part. The caller works the ids out from the call
# they are for, so the same call made again gives its parts the same ones.
type NewPartId = Callable[[], str]


@dataclass(frozen=True, slots=True)
class PartDraft:
    """A part with no id yet, and the parts under it. The fields are `AddPart`'s.

    It is for a form whose parts never name each other: `added` gives them ids.
    """

    kind: str
    body: JsonObject = field(default_factory=dict[str, JsonValue])
    words: str = ""
    name: str = ""
    settings: JsonObject = field(default_factory=dict[str, JsonValue])
    under: tuple["PartDraft", ...] = ()


@dataclass(frozen=True, slots=True)
class Unreadable:
    """Text that makes no parts of this type.

    `problems` are whole sentences for the model that wrote it, each saying
    what is wrong and what would be right.
    """

    problems: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Place:
    """Where new parts go: under `parent`, or at the top, after a part or first.

    These two fields are `AddPart`'s. `beside` is the part the place was named
    by, which can be another than `after`: after a list item is after what
    stands under it. It is None at the very start and end.
    """

    parent: str | None
    after: str
    beside: str | None = None


class ArtifactForm(Protocol):
    """What one type of artifact is written as.

    Callers can rely on this:
    - `read` of the same text and ids gives the same parts, and what `written`
      gives for a whole artifact can be read again: it makes the same parts,
      but for their ids.
    - `blank` gives what you begin on when you make one by hand in the app: a
      place to type in at once.
    - `scope` is what a change on one part may touch, in reading order: a
      heading's is its section, and a paragraph's is the paragraph alone.
      With no part it is everything, and for a part that is not there it is
      empty.
    - `carried` is what goes with a part when it is taken out or put elsewhere,
      in reading order: a heading's is its section. It holds the part itself,
      or nothing when the part can't go.
    - `written` holds no ids. `shown` does: it is what a model reads before
      it changes something, and each part it may name has its id beside it.
      A long artifact is shown as a list of what is in it, whose lines can be
      asked for by their ids.
    - `rewrite` gives the edits that make the parts of a scope say `text`. A
      part that says the same as before gets no edit and keeps its id. Every
      `read_at` is the version `at` was read at. The same text again gives no
      edits. It saves nothing.
    - `insert` gives the edits that put what `text` says at a place that is
      there. What already is there gets no edit. Text that says nothing is
      `Unreadable`, and never no edits. A type that is always one part, such as
      a page, takes only a piece to put at its end.
    - `called` gives every part a model may mean by a name that is no part's id,
      such as a box's own id on a whiteboard. Two parts mean that it isn't clear.
    - `faults` says what is wrong with the artifact as it is, in sentences for
      the model, each with the id of its part. It looks only for what code can
      tell for sure.
    - `results` gives what the artifact works out from itself, such as the total
      of a sheet, each on one line with its name. A model is told them after
      it saved something, so that it never works them out in its head. Most
      types have none.
    - `shown`, `rewrite`, `faults` and `results` may ask another program, such
      as one that works out a sheet's formulas. When it can't answer they give its
      `Failure`. For `faults` that means "not checked", and never "nothing
      wrong". The run waits for them, a stop of yours too, so each ends within
      seconds whatever the other program does.
    - No method raises for what a model wrote.
    """

    @property
    def type(self) -> ArtifactType:
        """The type this form is of."""
        ...

    @property
    def how_to(self) -> str:
        """What a model is told of how to write one, with a small example."""
        ...

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the first parts of an artifact that says `text`.

        `others` are the parts of the tabs beside it, which a formula may use.
        """
        ...

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give the first parts of an artifact with nothing in it yet."""
        ...

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give the ids of the parts a change on this part may touch."""
        ...

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give the ids of the parts with this name."""
        ...

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give the ids of the parts that go or move with this one."""
        ...

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the parts of a scope as a model writes them."""
        ...

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        """Give the artifact, or one part of it, as a model reads it."""
        ...

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts of a scope say `text`."""
        ...

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that put what `text` says at a place."""
        ...

    def arranged(
        self,
        at: ArtifactAt,
        part: ArtifactPart,
        asked: JsonObject,
        new_id: NewPartId,
    ) -> tuple[ArtifactEdit, ...] | Unreadable | None:
        """Give the edits for what you changed on a part by hand in the app.

        `Unreadable` says to you what is wrong with what you typed. None when the
        type has no such thing to change, or a value isn't right.
        """
        ...

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        """Give the plain word for what a part is, such as `paragraph`."""
        ...

    def words(self, part: ArtifactPart) -> str:
        """Give the plain text of a part, which the store keeps for the search."""
        ...

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give the few words that name a part to you, such as its heading."""
        ...

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what is wrong with the artifact as it is."""
        ...

    async def results(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what the artifact works out from itself, by name."""
        ...


def added(
    drafts: Sequence[PartDraft], parent: str | None, after: str, new_id: NewPartId
) -> tuple[AddPart, ...]:
    """Give the edits that add drafts in order, each before what is under it."""
    edits: list[AddPart] = []
    for draft in drafts:
        part_id = new_id()
        edits.append(
            AddPart(
                part_id=part_id,
                kind=draft.kind,
                parent=parent,
                after=after,
                body=draft.body,
                words=draft.words,
                name=draft.name,
                settings=draft.settings,
            )
        )
        edits += added(draft.under, part_id, "last", new_id)
        after = part_id
    return tuple(edits)
