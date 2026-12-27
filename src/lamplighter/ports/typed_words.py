"""The port that saves what you type into a text in the app.

A model writes a part anew as text. On the page you type into the words
themselves, with their marks on them, so no Markdown lies in between.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.artifact_form import NewPartId, Unreadable
from lamplighter.ports.artifact_library import ArtifactAt
from lamplighter.ports.artifact_store import ArtifactEdit
from lamplighter.ports.json_value import JsonObject


@dataclass(frozen=True, slots=True)
class TypedWords:
    """The words a part has now, or one cell of a table.

    A run is a piece of the text with its marks, as a part's body holds it.
    A cell is its row and its column, counted from 0, where the names of the
    columns are row 0.
    """

    part_id: str
    runs: tuple[JsonObject, ...]
    cell: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class TypedTick:
    """A box that was ticked, or whose tick was taken away."""

    part_id: str
    done: bool


@dataclass(frozen=True, slots=True)
class TypedPart:
    """A new part right after another, or first when `after` is None.

    It is of the same kind as the part `like`, and a paragraph without one.
    Two that go after the same part stand in the order they come in.
    """

    after: str | None
    runs: tuple[JsonObject, ...]
    like: str | None = None


@dataclass(frozen=True, slots=True)
class TypedAway:
    """A part that was deleted. A heading goes alone, and its section stays."""

    part_id: str


type Typed = TypedWords | TypedTick | TypedPart | TypedAway


class TypedText(Protocol):
    """What turns the typing into edits.

    Callers can rely on this:
    - `edits` of the same typing on the same version gives the same edits.
      A part that says what it said gets none.
    - What the edits save is what reading a text would have made, so a model
      can read and write the part afterwards. A link that leads neither to a
      web page nor to a mail address keeps only its words.
    - Typing that fits no part there gives `Unreadable`, with sentences for you.
      It never raises.
    """

    def edits(
        self, at: ArtifactAt, typed: Sequence[Typed], new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable:
        """Give the edits that save the typing."""
        ...
