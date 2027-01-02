"""Who may write to an artifact, and the two marks a writer leaves on it."""

import sqlite3
from dataclasses import dataclass

from lamplighter.ports import (
    Asker,
    Failure,
    may_know,
)


@dataclass(frozen=True, slots=True)
class Kept:
    """What the stores need of an artifact before they write to it."""

    artifact_no: int
    title: str
    version: int
    kept_here: bool
    outside: bool


@dataclass(frozen=True, slots=True)
class Marks:
    """The marks an artifact gained: only those it did not have."""

    kept_here: bool
    outside: bool


def kept_artifact(
    c: sqlite3.Connection, artifact_id: str, asker: Asker, source: str
) -> Kept | Failure:
    """Give an artifact that takes a write by `asker`, or say why there is none.

    A kept one is, to an ordinary run, one that was never made, also
    when it is deleted.
    """
    row = c.execute(
        "SELECT artifact_no, title, version, kept_here, outside, deleted_at"
        " FROM artifacts WHERE artifact_id = ?",
        (artifact_id,),
    ).fetchone()
    if row is None or not may_know(asker, bool(row[3])):
        return unknown_artifact(artifact_id, source)
    if row[5] is not None:
        return Failure(
            kind="conflict",
            effect="none",
            message=f"The artifact {artifact_id} is deleted.",
            source=source,
            detail={"check": "deleted"},
        )
    return Kept(row[0], row[1], row[2], bool(row[3]), bool(row[4]))


def unknown_artifact(artifact_id: str, source: str) -> Failure:
    """Give the `invalid_input` for an artifact that was never made."""
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"There is no artifact {artifact_id}.",
        source=source,
    )


def leave_marks(
    c: sqlite3.Connection, kept: Kept, asker: Asker, outside: bool
) -> Marks:
    """Mark the artifact as its writer is. A mark it has is never taken away."""
    gained = Marks(
        kept_here=asker == "kept_run" and not kept.kept_here,
        outside=outside and not kept.outside,
    )
    if gained.kept_here or gained.outside:
        c.execute(
            "UPDATE artifacts SET kept_here = kept_here OR ?, outside = outside OR ?"
            " WHERE artifact_no = ?",
            (gained.kept_here, gained.outside, kept.artifact_no),
        )
    return gained
