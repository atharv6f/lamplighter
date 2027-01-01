"""A change of a row of cells is compared cell by cell, not as a whole."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    COLUMN,
    ROW,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    GoBack,
    JsonObject,
    MovePart,
    NewPartId,
    SavedVersion,
    WriteCells,
)
from tests.artifact_forms import ids_from
from tests.artifact_kit import open_world, part_id, refusal, text

ROW_ID, NAME, PRICE = part_id(1), part_id(2), part_id(3)


class Cells(MarkdownDocuments):
    """A made-up form whose rows are written as `column=text`."""

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...]:
        column, _, words = text.partition("=")
        return (WriteCells(scope[0], at.version, {column: words}),)


class SaysOne(MarkdownDocuments):
    """A made-up form whose every part is written as `One`."""

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        return "One"


@pytest.mark.parametrize(("column", "taken"), [(NAME, True), (PRICE, False)])
def test_two_people_can_write_in_two_cells_of_a_row(
    tmp_path: Path, column: str, taken: bool
) -> None:
    world = open_world(tmp_path)
    cells = {NAME: "Soup", PRICE: "3"}
    world.make(
        AddPart(NAME, COLUMN, None, "last", name="Name"),
        AddPart(PRICE, COLUMN, None, "last", name="Price"),
        AddPart(ROW_ID, ROW, None, "last", cells),
    )
    read = world.now()
    world.saved(WriteCells(ROW_ID, 1, {PRICE: "4"}))
    now = world.now()
    write = {"do": "write", "part": ROW_ID, "text": f"{column}=New"}
    done = asyncio.run(
        edits_for({now.head.type: Cells()}, now, since(read, now), [write], ids_from(9))
    )
    assert isinstance(done, Edited)
    saved = world.change(*done.edits)
    if taken:
        assert isinstance(saved, SavedVersion)
        assert world.now().parts[-1].body == {NAME: "New", PRICE: "4"}
    else:
        assert refusal(saved)[:2] == ("conflict", "part_changed")


@pytest.mark.parametrize("other", [True, False])
def test_the_last_part_is_taken_out_only_for_another(
    tmp_path: Path, other: bool
) -> None:
    world = open_world(tmp_path)
    world.make(text(1, "One"))
    now = world.now()
    changes: list[JsonObject] = [{"do": "remove", "part": part_id(1)}]
    if other:
        changes.append({"do": "add", "after": "first", "text": "Two"})
    form = MarkdownDocuments()
    done = asyncio.run(
        edits_for({now.head.type: form}, now, since(now, now), changes, ids_from(9))
    )
    assert isinstance(done, Edited if other else Refused)


def test_for_a_change_of_yours_one_that_does_not_fit_refuses_them_all(
    tmp_path: Path,
) -> None:
    world = open_world(tmp_path)
    world.make(text(1, "One"))
    now = world.now()
    changes: list[JsonObject] = [
        {"do": "add", "after": "last", "text": "Two"},
        {"do": "replace", "part": part_id(1), "old": "Three", "new": "Four"},
    ]
    form = SaysOne()
    done = asyncio.run(
        edits_for({now.head.type: form}, now, since(now, now), changes, ids_from(9))
    )
    assert isinstance(done, Refused) and "Three" in done.why


def test_edits_worked_out_give_what_the_store_gives(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    one, two, three = part_id(1), part_id(2), part_id(3)
    world.make(text(1, "One"), text(2, "Two"), text(3, "Three", parent=one))
    edits = (
        MovePart(one, 1, None, two),
        MovePart(three, 1, two, "first"),
        MovePart(one, 1, None, "first"),
        text(4, "Four", parent=two),
        AddPart(part_id(5), "text", None, "first", {"md": "Five"}, "Five"),
    )
    expected = with_edits(world.now(), edits)
    world.saved(*edits)

    def bare(at: ArtifactAt) -> list[object]:
        return [replace(p, layout_since=0, contents_since=0) for p in at.parts]

    assert bare(world.now()) == bare(expected)


def test_going_back_is_left_to_the_store(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    world.make(text(1, "One"))
    with pytest.raises(ValueError, match="earlier version"):
        with_edits(world.now(), [GoBack(1, 1)])
