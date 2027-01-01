"""Tells which parts of a sheet or board a change would lose, by what they say. Pure."""

import json
from collections.abc import Collection, Sequence

from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
    ArtifactPart,
    JsonValue,
    TakeOutPart,
    WriteCells,
    WritePart,
)

_LONGEST_NAME = 60


def taken_out(edits: Sequence[ArtifactEdit]) -> set[str]:
    """Give the parts that the edits take out."""
    return {each.part_id for each in edits if isinstance(each, TakeOutPart)}


def written_over(at: ArtifactAt, edits: Sequence[ArtifactEdit]) -> set[str]:
    """Give the parts whose first words the edits write something else over.

    A text that holds only a new row may have it put in the place of an old one,
    whose words are then as gone as those of a row that is taken out.
    """
    before = {part.part_id: part for part in at.parts}
    found: set[str] = set()
    for edit in edits:
        if not isinstance(edit, WriteCells | WritePart):
            continue
        first = _first_filled(before.get(edit.part_id))
        if first is None:
            continue
        key, was = first
        new = edit.cells if isinstance(edit, WriteCells) else edit.body
        # Cells that aren't named stay as they are.
        kept = isinstance(edit, WriteCells) and key not in new
        if not kept and new.get(key) != was:
            found.add(edit.part_id)
    return found


def never_shown(
    at: ArtifactAt, form: ArtifactForm, part_ids: Collection[str]
) -> set[str]:
    """Give those of the parts that a board doesn't show.

    An arrow to a box that has gone is still saved, and any change of the board
    clears it away. A text can't have left out what was never in it.
    """
    if form.type != "whiteboard":
        return set()
    shown = form.written(at, form.scope(at, None))
    found: set[str] = set()
    for part_id in part_ids:
        without = with_edits(at, (TakeOutPart(part_id, at.version),))
        if form.written(without, form.scope(without, None)) == shown:
            found.add(part_id)
    return found


def says_something(part: ArtifactPart) -> bool:
    """Say whether a part has a name or holds anything, which a zero is too."""
    return bool(part.name) or _first_filled(part) is not None


def names_of(at: ArtifactAt, form: ArtifactForm, part_ids: Collection[str]) -> str:
    """List parts as a helper knows them, one on a line, such as `row "City Taxi"`.

    What a part says stays on its line and in its quotes, so it can't pass for the
    harness's own words. From outside, it is marked as all such text is.
    """
    lines = [
        f"- {form.word(at, part)} {_quoted(form.label(at, part.part_id))}"
        for part in at.parts
        if part.part_id in part_ids
    ]
    listed = "\n".join(lines)
    if at.head.outside:
        return json.dumps({"outside_text": listed}, ensure_ascii=False)
    return listed


def _quoted(label: str) -> str:
    words = " ".join(label.split())
    if len(words) > _LONGEST_NAME:
        words = words[: _LONGEST_NAME - 1].rstrip() + "…"
    return json.dumps(words, ensure_ascii=False)


def _first_filled(part: ArtifactPart | None) -> tuple[str, JsonValue] | None:
    if part is None:
        return None
    return next(
        ((key, held) for key, held in part.body.items() if held not in (None, "")),
        None,
    )
