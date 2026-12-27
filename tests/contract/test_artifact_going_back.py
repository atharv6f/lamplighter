"""The promises of ArtifactStore on going back and taking a version back."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.ports import (
    COLUMN,
    LAST,
    ROW,
    AddPart,
    ArtifactEdit,
    GoBack,
    GoBackLayout,
    MovePart,
    SetLook,
    SetTitle,
    ShapePart,
    TakeBack,
    TakeOutPart,
    WriteCells,
    WritePart,
)
from tests.artifact_kit import (
    CONFLICT,
    WARM,
    World,
    eating_list,
    ids,
    open_world,
    part_id,
    refusal,
    text,
)

ONE, TWO, THREE = ids(1, 2, 3)
ROW_TEN, ROW_ELEVEN, ROW_TWELVE = ids(10, 11, 12)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def said(world: World) -> object:
    now = world.now()
    return now.look, [
        (p.part_id, p.parent, p.name, p.settings, p.body) for p in now.parts
    ]


def bodies(world: World) -> dict[str, object]:
    return {part.part_id: part.body for part in world.now().parts}


def parents(world: World) -> dict[str, str | None]:
    return {part.part_id: part.parent for part in world.now().parts}


def test_going_back_gives_the_parts_and_the_look_as_they_were(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"), *eating_list_at_ten())
    first = said(world)
    world.saved(
        WritePart(ONE, 1, {"md": "Rolls"}),
        TakeOutPart(TWO, 1),
        text(3, "Jam"),
        SetLook(1, WARM),
        SetTitle("Picnic plan", "Lunch plan"),
        MovePart(ONE, 1, None, LAST),
    )
    second = said(world)
    saved = world.saved(GoBack(1, 2))
    assert (saved.version, saved.look, saved.title) == (3, True, False)
    assert said(world) == first
    # The title is a name, so it stays.
    assert world.now().head.title == "Lunch plan"
    world.saved(GoBack(2, 3))
    assert said(world) == second


def eating_list_at_ten() -> tuple[AddPart, ...]:
    return (
        AddPart(part_id(20), "list", None, LAST),
        AddPart(part_id(21), COLUMN, part_id(20), LAST),
        AddPart(part_id(22), ROW, part_id(20), LAST, {part_id(21): "Cafe"}),
    )


@pytest.mark.parametrize("back", [GoBack(1, 2), GoBackLayout(1, 2)])
def test_going_back_never_takes_away_what_was_written_since(
    world: World, back: ArtifactEdit
) -> None:
    world.make(text(1, "Bread"))
    world.saved(text(2, "Cheese"))
    world.saved(WritePart(TWO, 2, {"md": "What you just typed"}))
    before = said(world)
    assert refusal(world.change(back)) == (*CONFLICT, (TWO,))
    assert said(world) == before


@pytest.mark.parametrize(
    "back",
    [
        GoBack(9, 1),
        GoBackLayout(9, 1),
        GoBack(0, 1),
        TakeBack(9, 9),
        TakeBack(1, 1),
        TakeBack(2, 1),
    ],
)
def test_there_is_no_going_back_to_a_version_never_made(
    world: World, back: ArtifactEdit
) -> None:
    world.make(text(1, "Bread"))
    assert refusal(world.change(back)) == ("invalid_input", None, ())


def test_a_layout_changed_since_it_was_read_is_not_put_back(world: World) -> None:
    world.make(text(1, "Bread"))
    world.saved(ShapePart(ONE, 1, "Food", {}))
    world.saved(ShapePart(ONE, 2, "Meal", {}))
    assert refusal(world.change(GoBackLayout(1, 2))) == (*CONFLICT, (ONE,))


def test_going_back_in_the_layout_keeps_every_row_and_its_cells(world: World) -> None:
    world.make(*eating_list())
    world.saved(
        SetLook(1, WARM),
        MovePart(THREE, 1, ONE, "first"),
        ShapePart(ONE, 1, "Cafes", {"sorted": True}),
    )
    world.saved(WriteCells(ROW_TEN, 1, {THREE: "tried"}))
    world.saved(
        AddPart(ROW_TWELVE, ROW, ONE, LAST, {TWO: "Cafe 2"}),
        TakeOutPart(ROW_ELEVEN, 1),
    )
    world.saved(GoBackLayout(1, 4))
    now = world.now()
    assert now.look == world.at(1).look
    assert [p.part_id for p in now.parts] == [ONE, TWO, THREE, ROW_TEN, ROW_TWELVE]
    assert now.parts[0].name == "Places to eat"
    assert bodies(world)[ROW_TEN] == {TWO: "Cafe 0", THREE: "tried"}


def test_a_list_that_goes_and_comes_back_brings_its_rows(world: World) -> None:
    world.make(text(5, "Notes"))
    world.saved(*eating_list())
    world.saved(TakeOutPart(ROW_ELEVEN, 2))
    # The list was not there at version 1, so its rows go with it.
    world.saved(GoBackLayout(1, 3))
    assert list(bodies(world)) == [part_id(5)]
    world.saved(GoBackLayout(2, 4))
    # The row taken out by itself does not come back with the list.
    assert list(bodies(world)) == [part_id(5), ONE, TWO, THREE, ROW_TEN]
    assert bodies(world)[ROW_TEN] == {TWO: "Cafe 0", THREE: "new"}


@pytest.mark.parametrize("gone", [TakeOutPart(ONE, 2), GoBack(1, 2)])
def test_however_a_list_went_its_rows_come_back_with_it(
    world: World, gone: ArtifactEdit
) -> None:
    world.make(text(5, "Notes"))
    world.saved(*eating_list())
    world.saved(gone)
    world.saved(GoBackLayout(2, 3))
    assert list(bodies(world)) == [part_id(5), ONE, TWO, THREE, ROW_TEN, ROW_ELEVEN]


def test_a_row_taken_out_beside_its_list_stays_out(world: World) -> None:
    world.make(*eating_list())
    world.saved(TakeOutPart(ROW_TEN, 1), TakeOutPart(ONE, 1))
    world.saved(GoBackLayout(1, 2))
    assert list(bodies(world)) == [ONE, TWO, THREE, ROW_ELEVEN]


def test_a_row_that_found_another_list_stays_there(world: World) -> None:
    other = part_id(30)
    world.make(AddPart(other, "list", None, LAST), *eating_list())
    world.saved(MovePart(ROW_TEN, 1, other, LAST))
    world.saved(TakeOutPart(other, 2))
    # The row went with the other list, and is now back in its first one.
    world.saved(TakeBack(2, 3))
    world.saved(GoBackLayout(2, 4))
    assert parents(world)[ROW_TEN] == ONE
    assert other in parents(world)


def test_a_row_taken_out_after_its_list_was_does_not_come_back(world: World) -> None:
    other = part_id(30)
    world.make(AddPart(other, "list", None, LAST), *eating_list())
    world.saved(MovePart(ROW_TEN, 1, other, LAST))
    world.saved(TakeOutPart(other, 2))
    world.saved(TakeBack(2, 3))
    world.saved(TakeOutPart(ROW_TEN, 4))
    world.saved(GoBackLayout(2, 5))
    assert other in parents(world)
    assert ROW_TEN not in parents(world)


def test_a_row_of_a_list_that_goes_returns_to_the_list_it_was_in(world: World) -> None:
    world.make(*eating_list())
    other = part_id(30)
    world.saved(
        AddPart(other, "list", None, LAST),
        MovePart(ROW_TEN, 1, other, LAST),
    )
    world.saved(GoBackLayout(1, 2))
    assert parents(world)[ROW_TEN] == ONE
    assert other not in parents(world)


def test_taking_back_a_version_leaves_the_later_ones(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}), SetLook(1, WARM), text(3, "Jam"))
    world.saved(WritePart(TWO, 1, {"md": "Brie"}))
    saved = world.saved(TakeBack(2, 2))
    assert (saved.parts, saved.look) == ((ONE, THREE), True)
    assert bodies(world) == {ONE: {"md": "Bread"}, TWO: {"md": "Brie"}}
    assert world.now().look == world.at(1).look


def test_a_later_change_in_the_same_place_is_asked_about(world: World) -> None:
    world.make(text(1, "Bread"))
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    world.saved(WritePart(ONE, 2, {"md": "Buns"}))
    assert refusal(world.change(TakeBack(2, 2))) == (*CONFLICT, (ONE,))
    # Reading version 3 and saying yes to losing it is `read_at` 3.
    world.saved(TakeBack(2, 3))
    assert bodies(world) == {ONE: {"md": "Bread"}}


def test_a_later_change_in_another_place_of_the_part_is_kept(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    world.saved(MovePart(ONE, 2, None, LAST), SetLook(2, WARM))
    world.saved(TakeBack(2, 3))
    assert list(bodies(world).items()) == [
        (TWO, {"md": "Cheese"}),
        (ONE, {"md": "Bread"}),
    ]
    assert world.now().look == WARM


def test_what_was_changed_and_put_back_since_is_no_clash(world: World) -> None:
    world.make(text(1, "Bread"))
    first = said(world)
    made = (WritePart(ONE, 1, {"md": "Rolls"}), ShapePart(ONE, 1, "Food", {}))
    world.saved(*made)
    world.saved(WritePart(ONE, 2, {"md": "Buns"}), ShapePart(ONE, 2, "Meal", {}))
    world.saved(WritePart(ONE, 3, {"md": "Rolls"}), ShapePart(ONE, 3, "Food", {}))
    world.saved(TakeBack(2, 2))
    assert said(world) == first


def test_a_later_look_is_asked_about(world: World) -> None:
    world.make()
    world.saved(SetLook(1, WARM))
    world.saved(SetLook(2, world.at(1).look))
    world.saved(SetLook(3, WARM))
    # Version 3 put the first look back. Taking 2 back would lose 3 and 4.
    assert refusal(world.change(TakeBack(2, 2)))[:2] == CONFLICT
    world.saved(TakeBack(2, 4))
    assert world.now().look == world.at(1).look


def test_only_the_cells_a_version_changed_are_taken_back(world: World) -> None:
    world.make(*eating_list())
    world.saved(WriteCells(ROW_TEN, 1, {THREE: "tried"}))
    world.saved(WriteCells(ROW_TEN, 2, {TWO: "Cafe Zero"}))
    world.saved(TakeBack(2, 2))
    assert bodies(world)[ROW_TEN] == {TWO: "Cafe Zero", THREE: "new"}
    world.saved(WriteCells(ROW_TEN, 4, {TWO: "Cafe Nil"}))
    assert refusal(world.change(TakeBack(3, 3))) == (*CONFLICT, (ROW_TEN,))


def test_what_was_put_under_an_added_part_since_is_asked_about(world: World) -> None:
    world.make(text(1, "Bread"), text(4, "Jam"))
    world.saved(AddPart(TWO, "section", None, LAST), WritePart(ONE, 1, {"md": "Rolls"}))
    world.saved(AddPart(THREE, "text", TWO, LAST), MovePart(part_id(4), 2, TWO, LAST))
    world.saved(MovePart(ONE, 2, TWO, LAST))
    refused = refusal(world.change(TakeBack(2, 2)))
    assert refused == (*CONFLICT, ids(1, 3, 4))
    # With a yes, what was there before the version goes back to its place,
    # and only what was made inside the added part goes with it.
    world.saved(TakeBack(2, 4))
    assert parents(world) == {ONE: None, part_id(4): None}
    assert bodies(world)[ONE] == {"md": "Bread"}


def test_a_part_taken_out_since_comes_back_with_a_yes(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    world.saved(TakeOutPart(ONE, 2))
    assert refusal(world.change(TakeBack(2, 2))) == (*CONFLICT, (ONE,))
    world.saved(TakeBack(2, 3))
    assert bodies(world) == {ONE: {"md": "Bread"}, TWO: {"md": "Cheese"}}


def test_no_part_is_left_under_one_that_is_gone(world: World) -> None:
    world.make(AddPart(ONE, "section", None, LAST), text(2, "Bread", ONE))
    world.saved(MovePart(TWO, 1, None, LAST))
    world.saved(TakeOutPart(ONE, 2))
    assert refusal(world.change(TakeBack(2, 3))) == (*CONFLICT, (TWO,))


def test_a_part_that_comes_back_to_a_taken_place_goes_right_after(
    world: World,
) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(TakeOutPart(TWO, 1))
    world.saved(text(3, "Jam"))
    world.saved(TakeBack(2, 2))
    assert list(bodies(world)) == [ONE, THREE, TWO]


@pytest.mark.parametrize(
    "edit", [TakeOutPart(THREE, 2), GoBackLayout(1, 2), TakeBack(2, 2), GoBack(1, 2)]
)
def test_a_cell_written_since_is_not_hidden_with_its_column(
    world: World, edit: ArtifactEdit
) -> None:
    rows = [AddPart(row, ROW, ONE, LAST) for row in (ROW_TEN, ROW_ELEVEN, ROW_TWELVE)]
    world.make(AddPart(ONE, "list", None, LAST), AddPart(TWO, COLUMN, ONE, LAST), *rows)
    world.saved(AddPart(THREE, COLUMN, ONE, LAST, name="Pay"))
    world.saved(WriteCells(ROW_TEN, 2, {THREE: "typed by you"}))
    world.saved(WriteCells(ROW_ELEVEN, 2, {TWO: "another column"}))
    failure = refusal(world.change(edit))
    assert failure[:2] == CONFLICT
    assert ROW_TEN in failure[2]
    if isinstance(edit, TakeOutPart):
        assert failure[2] == (ROW_TEN,)
        # With what was typed read, the column may go.
        world.saved(TakeOutPart(THREE, 4))


@pytest.mark.parametrize(
    "edit",
    [
        MovePart(TWO, 2, part_id(4), LAST),
        TakeBack(2, 2),
        GoBackLayout(1, 2),
        GoBack(1, 2),
    ],
)
def test_a_cell_written_since_keeps_its_column_in_the_list(
    world: World, edit: ArtifactEdit
) -> None:
    other = part_id(4)
    world.make(
        AddPart(ONE, "list", None, LAST),
        AddPart(other, "list", None, LAST),
        AddPart(TWO, COLUMN, other, LAST),
        AddPart(ROW_TEN, ROW, ONE, LAST),
    )
    world.saved(MovePart(TWO, 1, ONE, LAST))
    world.saved(WriteCells(ROW_TEN, 2, {TWO: "typed by you"}))
    assert refusal(world.change(edit)) == (*CONFLICT, (ROW_TEN,))


def test_no_part_comes_back_under_one_that_is_under_it_now(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(MovePart(ONE, 1, TWO, LAST))
    world.saved(MovePart(ONE, 2, None, LAST))
    world.saved(MovePart(TWO, 1, ONE, LAST))
    before = world.now()
    assert refusal(world.change(TakeBack(3, 4)))[:2] == CONFLICT
    assert world.now() == before


def test_a_title_stays_when_its_version_is_taken_back(world: World) -> None:
    world.make(text(1, "Bread"))
    world.saved(SetTitle("Picnic plan", "Lunch"))
    saved = world.saved(TakeBack(2, 2))
    assert (saved.version, saved.title) == (2, False)
    assert world.now().head.title == "Lunch"
