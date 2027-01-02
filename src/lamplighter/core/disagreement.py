"""What a job's run found that isn't what you wrote by hand.

What you wrote stays. But you may have written it before the newest email came, so
what a run finds that is new is put to you once. What stood there before you wrote is
no news: that is what you corrected.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.left_as_yours import KeptYours
from lamplighter.core.row_keys import named_by
from lamplighter.core.sheet import read_sheet
from lamplighter.ports import ArtifactAt, AskedAbout, JsonValue

# A longer cell is prose, such as notes. A run words that anew each time, and none of
# it says that you were wrong.
_MOST_CHARS = 60

# The field of a tool result that holds them, as `FoundAgainstYours` reads it back.
DISAGREES = "disagrees"


@dataclass(frozen=True, slots=True)
class Disagreement:
    """One cell you wrote that a run found another value for.

    `about` says which cell and what was found. `row` and `column` are what
    you know the two by, and `yours` is what you wrote, or None for a cell you
    emptied.
    """

    about: AskedAbout
    row: str
    column: str
    yours: str | None


@dataclass(frozen=True, slots=True)
class FoundAgainstYours:
    """What a saved tool result holds of them."""

    disagrees: tuple[Disagreement, ...]


def disagreements_in(
    kept: Sequence[KeptYours], at: ArtifactAt
) -> tuple[Disagreement, ...]:
    """Give those of what was left as yours that the run found news about.

    `at` is the sheet as it was. A row you took out is settled, and so is a cell
    that the run would only have emptied: finding nothing says nothing.
    """
    found = (_disagreement(each, at) for each in kept)
    return tuple(each for each in found if each is not None)


def _disagreement(kept: KeptYours, at: ArtifactAt) -> Disagreement | None:
    row = next((part for part in at.parts if part.part_id == kept.row), None)
    found, yours = _words(kept.found), _words(kept.yours)
    if row is None or found is None or _same(kept.found, kept.stood):
        return None
    if _same(kept.found, kept.yours) or max(len(found), len(yours or "")) > _MOST_CHARS:
        return None
    tables = read_sheet(at.parts)
    columns = next((t.columns for t in tables if t.part_id == row.parent), ())
    column = next((each for each in columns if each.part_id == kept.column), None)
    name = named_by(row.body, columns)
    if column is None or name is None:
        return None
    about = AskedAbout(at.head.artifact_id, row.part_id, column.part_id, found)
    return Disagreement(about, _short(name), _short(column.name), yours)


def _same(one: JsonValue, other: JsonValue) -> bool:
    return (_words(one) or "").casefold() == (_words(other) or "").casefold()


def _words(value: JsonValue) -> str | None:
    """Give a cell as you read it, or None for an empty one."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str):
        line = " ".join(value.split())
        return f"“{line}”" if line else None
    return None if value is None else str(value)


def _short(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= _MOST_CHARS else f"{line[:_MOST_CHARS].rstrip()}…"
