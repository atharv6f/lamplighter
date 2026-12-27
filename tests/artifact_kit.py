"""Made-up artifacts, and short ways to make and change them in a test."""

import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters.redacting import (
    RedactingArtifactComments,
    RedactingArtifactStore,
    Redaction,
)
from lamplighter.adapters.sqlite import (
    SqliteArtifactComments,
    SqliteArtifactLibrary,
    SqliteArtifactStore,
)
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactChange,
    ArtifactComments,
    ArtifactEdit,
    ArtifactLibrary,
    ArtifactStore,
    ByRun,
    ByYou,
    Failure,
    Look,
    NewArtifact,
    SavedVersion,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import failure_of, opened, run

ARTIFACT = "a-00000000000a"
YOU = ByYou("mac")
RUN = ByRun("s-lunch", "r-1")
PLAIN = Look(
    name="Plain",
    page="#ffffff",
    text="#111111",
    quiet="#777777",
    accent="#3355cc",
    heading_font="Avenir Next",
    text_font="Georgia",
    heading_size=22,
    text_size=12,
    spacing="normal",
    corners=6,
)
WARM = replace(PLAIN, name="Warm", page="#fff4e5")


def part_id(number: int) -> str:
    """Give the id of a made-up part."""
    return f"p-{number:012x}"


def ids(*numbers: int) -> tuple[str, ...]:
    """Give the ids of several made-up parts."""
    return tuple(map(part_id, numbers))


def refusal(result: object) -> tuple[str, str | None, tuple[str, ...]]:
    """Give a failure's kind, which check it was, and the parts it names."""
    failure = failure_of(result)
    assert failure.effect == "none"
    detail = failure.detail or {}
    parts = detail.get("parts", ())
    assert isinstance(parts, list | tuple)
    check = detail.get("check")
    return failure.kind, None if check is None else str(check), tuple(map(str, parts))


def text(number: int, words: str, parent: str | None = None) -> AddPart:
    """Give a paragraph to add last."""
    return AddPart(part_id(number), "text", parent, "last", {"md": words}, words)


@dataclass
class World:
    """The three artifact stores over one database."""

    store: ArtifactStore
    library: ArtifactLibrary
    comments: ArtifactComments
    connection: sqlite3.Connection
    clock: FakeClock
    changes: int = 0

    def make(self, *parts: AddPart, artifact_id: str = ARTIFACT) -> SavedVersion:
        """Make an artifact of yours with these parts."""
        return done(run(self.store.make(new(*parts, artifact_id=artifact_id))))

    def change(self, *edits: ArtifactEdit) -> SavedVersion | Failure:
        """Save edits of yours under a new change id."""
        self.changes += 1
        return run(self.store.save(change(*edits, change_id=f"change-{self.changes}")))

    def saved(self, *edits: ArtifactEdit) -> SavedVersion:
        """Save edits of yours, which must be taken."""
        return done(self.change(*edits))

    def now(self, artifact_id: str = ARTIFACT) -> ArtifactAt:
        """Give the artifact as it is."""
        return there(run(self.library.get(artifact_id)))

    def at(self, version: int) -> ArtifactAt:
        """Give the artifact as it was."""
        return there(run(self.library.get_at(ARTIFACT, version)))


def open_world(folder: Path) -> World:
    """Open the stores on a new database in `folder`."""
    connection = opened(folder / "state.db")
    clock = FakeClock()
    return World(
        SqliteArtifactStore(connection, clock, 20_000),
        SqliteArtifactLibrary(connection),
        SqliteArtifactComments(connection, clock, 20_000),
        connection,
        clock,
    )


def scrubbing(world: World, redaction: Redaction) -> World:
    """Give the same world behind the stores that scrub secrets."""
    return replace(
        world,
        store=RedactingArtifactStore(world.store, redaction),
        comments=RedactingArtifactComments(world.comments, redaction),
    )


def new(*parts: AddPart, artifact_id: str = ARTIFACT) -> NewArtifact:
    """Give an artifact of yours to make."""
    return NewArtifact(
        artifact_id=artifact_id,
        type="document",
        title="Picnic plan",
        look=PLAIN,
        parts=parts,
        by=YOU,
        asker="you",
        outside=False,
    )


def change(*edits: ArtifactEdit, change_id: str = "change") -> ArtifactChange:
    """Give a change of yours to save."""
    return ArtifactChange(
        artifact_id=ARTIFACT,
        change_id=change_id,
        edits=edits,
        by=YOU,
        asker="you",
        outside=False,
    )


def done(result: SavedVersion | Failure) -> SavedVersion:
    """Give the version of a save that must be taken."""
    assert isinstance(result, SavedVersion), result
    return result


def there(result: ArtifactAt | None | Failure) -> ArtifactAt:
    """Give an artifact that must be there."""
    assert isinstance(result, ArtifactAt), result
    return result


def eating_list(rows: int = 2) -> tuple[AddPart, ...]:
    """Give a list, part 1, with a Place and a Stage, parts 2 and 3, and its rows.

    The rows are parts 10, 11 and so on.
    """
    place, stage = ids(2, 3)
    return (
        AddPart(part_id(1), "list", None, "last", name="Places to eat"),
        AddPart(place, "column", part_id(1), "last", name="Place"),
        AddPart(stage, "column", part_id(1), "last", name="Stage"),
        *(
            AddPart(
                part_id(10 + n),
                "row",
                part_id(1),
                "last",
                {place: f"Cafe {n}", stage: "new"},
            )
            for n in range(rows)
        ),
    )


CONFLICT = ("conflict", "part_changed")
