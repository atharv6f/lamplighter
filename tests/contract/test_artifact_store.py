"""The promises of ArtifactStore on making, changing and deleting artifacts."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.ports import (
    COLUMN,
    FIRST,
    LAST,
    ROW,
    TAB,
    AddPart,
    ArtifactEdit,
    ArtifactHead,
    ArtifactType,
    ByYou,
    GoBack,
    GoBackLayout,
    JsonValue,
    MovePart,
    SavedVersion,
    SetLook,
    SetTitle,
    ShapePart,
    TakeOutPart,
    ThingName,
    WriteCells,
    WritePart,
)
from tests.artifact_kit import (
    ARTIFACT,
    CONFLICT,
    PLAIN,
    RUN,
    WARM,
    YOU,
    World,
    change,
    done,
    eating_list,
    ids,
    new,
    open_world,
    part_id,
    refusal,
    scrubbing,
    text,
)
from tests.redaction_kit import NO_SECRETS
from tests.sqlite.helpers import failure_of, run

ONE, TWO, THREE = ids(1, 2, 3)
TEXTS = (text(1, "Bread"), text(2, "Cheese"), text(3, "Lemonade"))


@pytest.fixture(params=["sqlite", "scrubbing"])
def world(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened if request.param == "sqlite" else scrubbing(opened, NO_SECRETS)
    opened.connection.close()


def order(world: World) -> list[str]:
    return [part.part_id for part in world.now().parts]


def body(world: World, part: str) -> object:
    return next(p.body for p in world.now().parts if p.part_id == part)


def test_a_new_artifact_is_version_one_with_its_parts_in_order(world: World) -> None:
    saved = world.make(*TEXTS)
    assert saved == SavedVersion(1, ids(1, 2, 3), title=True, look=True)
    now = world.now()
    assert (now.version, now.head.title, now.look) == (1, "Picnic plan", PLAIN)
    assert [p.body for p in now.parts] == [
        {"md": "Bread"},
        {"md": "Cheese"},
        {"md": "Lemonade"},
    ]


def test_making_the_same_artifact_again_gives_the_first_answer(world: World) -> None:
    first = world.make(*TEXTS)
    world.saved(SetTitle("Picnic plan", "Lunch plan"))
    assert world.make(*TEXTS) == first
    assert world.now().head.title == "Lunch plan"
    other = run(world.store.make(new(text(1, "Soup"))))
    assert refusal(other)[:2] == ("conflict", "same_change")


def test_an_artifact_that_does_not_fit_is_not_made(world: World) -> None:
    good = new(*TEXTS)
    for wrong in (
        replace(good, artifact_id="a-1"),
        replace(good, title=""),
        replace(good, line="x" * 257),
        replace(good, by=ByYou("")),
        replace(good, look=replace(PLAIN, page="red; background: url(x)")),
        replace(good, look=replace(PLAIN, text_font="Georgia; color: red")),
        replace(good, look=replace(PLAIN, text_size=0)),
        replace(good, parts=(replace(TEXTS[0], part_id="1"),)),
        replace(good, parts=(replace(TEXTS[0], kind="Text!"),)),
        replace(good, parts=(replace(TEXTS[0], parent=TWO),)),
        replace(good, parts=(replace(TEXTS[0], after=TWO),)),
    ):
        assert refusal(run(world.store.make(wrong)))[0] == "invalid_input"
    huge = replace(good, parts=(text(1, "x" * 30_000),))
    assert refusal(run(world.store.make(huge)))[0] == "too_large"
    assert run(world.library.get(ARTIFACT)) is None


@pytest.mark.parametrize(
    ("edit", "parts"),
    [
        (WritePart(TWO, 1, {"md": "Jam"}, "Jam"), (TWO,)),
        (ShapePart(TWO, 1, "Food", {"wide": True}), (TWO,)),
        (MovePart(THREE, 1, None, FIRST), (THREE,)),
        (TakeOutPart(TWO, 1), (TWO,)),
        (text(4, "Apples"), (part_id(4),)),
    ],
)
def test_a_save_changes_only_the_part_it_names(
    world: World, edit: ArtifactEdit, parts: tuple[str, ...]
) -> None:
    world.make(*TEXTS)
    before = {p.part_id: p for p in world.now().parts}
    assert world.saved(edit) == SavedVersion(2, parts, title=False, look=False)
    after = {p.part_id: p for p in world.now().parts}
    changed = {p for p in {*before, *after} if before.get(p) != after.get(p)}
    assert changed == set(parts)


def test_a_new_title_and_a_new_look_each_make_a_version(world: World) -> None:
    world.make()
    saved = world.saved(SetTitle("Picnic plan", "Lunch plan"))
    assert saved == SavedVersion(2, (), title=True, look=False)
    saved = world.saved(SetLook(2, WARM))
    assert saved == SavedVersion(3, (), title=False, look=True)
    assert (world.now().head.title, world.now().look) == ("Lunch plan", WARM)
    assert world.at(2).look == PLAIN


def test_parts_go_where_they_are_put(world: World) -> None:
    world.make(*TEXTS)
    world.saved(replace(text(4, "Plates"), after=FIRST))
    world.saved(replace(text(5, "Cups"), after=ONE))
    world.saved(MovePart(TWO, 3, None, LAST))
    assert order(world) == list(ids(4, 1, 5, 3, 2))
    # A part pasted between two others many times still finds room.
    for number in range(100, 160):
        world.saved(replace(text(number, "Napkins"), after=ONE))
    assert order(world)[:3] == list(ids(4, 1, 159))
    assert order(world)[-3:] == list(ids(5, 3, 2))


def test_edits_of_one_save_see_each_other(world: World) -> None:
    world.make(*eating_list(rows=1))
    price = part_id(4)
    saved = world.saved(
        AddPart(price, COLUMN, ONE, LAST, name="Price"),
        WriteCells(part_id(10), 1, {price: 12}),
        AddPart(part_id(11), ROW, ONE, LAST, {price: 9}),
        MovePart(part_id(11), 1, ONE, FIRST),
    )
    assert saved.parts == ids(4, 10, 11)
    assert order(world) == list(ids(1, 11, 2, 3, 10, 4))


def test_a_save_is_all_or_nothing(world: World) -> None:
    world.make(*TEXTS)
    before = world.now()
    result = world.change(
        WritePart(ONE, 1, {"md": "Rolls"}), TakeOutPart(part_id(9), 1)
    )
    assert refusal(result) == ("invalid_input", None, ())
    assert world.now() == before


def test_the_same_change_again_gives_the_first_answer(world: World) -> None:
    world.make(*TEXTS)
    edit = change(WritePart(ONE, 1, {"md": "Rolls"}, "Rolls"))
    first = done(run(world.store.save(edit)))
    world.saved(WritePart(ONE, 2, {"md": "Buns"}, "Buns"))
    assert run(world.store.save(edit)) == first
    assert body(world, ONE) == {"md": "Buns"}
    other = replace(edit, edits=(WritePart(ONE, 3, {"md": "Cake"}),))
    assert refusal(run(world.store.save(other)))[:2] == ("conflict", "same_change")


def test_two_edits_with_the_same_fields_are_not_the_same_change(world: World) -> None:
    world.make(*TEXTS)
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    done(run(world.store.save(change(GoBackLayout(1, 2)))))
    result = run(world.store.save(change(GoBack(1, 2))))
    assert refusal(result)[:2] == ("conflict", "same_change")


def test_a_save_that_changes_nothing_makes_no_version(world: World) -> None:
    world.make(*TEXTS)
    before = world.now()
    nothing = SavedVersion(1, (), title=False, look=False)
    same = change(
        WritePart(ONE, 1, {"md": "Bread"}, "Bread"),
        MovePart(THREE, 1, None, LAST),
        MovePart(TWO, 1, None, ONE),
        ShapePart(TWO, 1, "", {}),
        SetLook(1, PLAIN),
        SetTitle("Picnic plan", "Picnic plan"),
    )
    assert run(world.store.save(same)) == nothing
    # A change taken back in the same save is no change either.
    there_and_back = (
        WritePart(TWO, 1, {"md": "Jam"}),
        WritePart(TWO, 1, {"md": "Cheese"}, "Cheese"),
        ShapePart(TWO, 1, "Food", {}),
        ShapePart(TWO, 1, "", {}),
    )
    assert world.saved(*there_and_back) == nothing
    assert world.now() == before
    # Later saves don't change the answer to the first one.
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    assert run(world.store.save(same)) == nothing


@pytest.mark.parametrize(
    ("first", "late"),
    [
        (WritePart(TWO, 1, {"md": "Jam"}), WritePart(TWO, 1, {"md": "Ham"})),
        (WritePart(TWO, 1, {"md": "Jam"}), TakeOutPart(TWO, 1)),
        (ShapePart(TWO, 1, "Food", {}), ShapePart(TWO, 1, "Meal", {})),
        (MovePart(TWO, 1, None, FIRST), MovePart(TWO, 1, None, LAST)),
        (MovePart(TWO, 1, None, FIRST), ShapePart(TWO, 1, "Meal", {})),
        (TakeOutPart(TWO, 1), WritePart(TWO, 1, {"md": "Ham"})),
        (TakeOutPart(TWO, 1), MovePart(TWO, 1, None, LAST)),
        (TakeOutPart(TWO, 1), TakeOutPart(TWO, 1)),
    ],
)
def test_a_part_changed_since_it_was_read_is_a_conflict(
    world: World, first: ArtifactEdit, late: ArtifactEdit
) -> None:
    world.make(*TEXTS)
    world.saved(first)
    before = world.now()
    assert refusal(world.change(late)) == (*CONFLICT, (TWO,))
    assert world.now() == before


def test_edits_of_other_parts_and_of_layout_and_contents_do_not_clash(
    world: World,
) -> None:
    world.make(*TEXTS)
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    world.saved(WritePart(TWO, 1, {"md": "Jam"}))
    world.saved(MovePart(TWO, 1, None, LAST))
    world.saved(replace(text(4, "Plates"), after=TWO))
    assert order(world) == list(ids(1, 3, 2, 4))


def test_a_title_or_look_changed_since_it_was_read_is_a_conflict(world: World) -> None:
    world.make()
    world.saved(SetTitle("Picnic plan", "Lunch plan"), SetLook(1, WARM))
    late = SetTitle("Picnic plan", "Dinner plan")
    assert refusal(world.change(late)) == (*CONFLICT, ())
    look = SetLook(1, replace(PLAIN, name="Cold"))
    assert refusal(world.change(look)) == (*CONFLICT, ())
    # Asking for the look it has by now is no clash.
    assert world.saved(SetLook(1, WARM)).version == 2


def test_taking_out_a_part_counts_what_changed_under_it(world: World) -> None:
    world.make(*eating_list())
    row = part_id(12)
    world.saved(AddPart(row, ROW, ONE, LAST, {TWO: "Cafe 9"}))
    assert refusal(world.change(TakeOutPart(ONE, 1))) == (*CONFLICT, (row,))
    saved = world.saved(TakeOutPart(ONE, 2))
    assert saved.parts == ids(1, 2, 3, 10, 11, 12)
    assert world.now().parts == ()


def test_a_part_goes_nowhere_that_is_gone(world: World) -> None:
    world.make(*TEXTS)
    world.saved(TakeOutPart(TWO, 1))
    after_gone = replace(text(4, "Plates"), after=TWO)
    assert refusal(world.change(after_gone)) == (*CONFLICT, (TWO,))
    under_gone = MovePart(ONE, 2, TWO, LAST)
    assert refusal(world.change(under_gone)) == (*CONFLICT, (TWO,))
    # The writer that takes a part out itself knows that it is gone.
    own = world.change(TakeOutPart(ONE, 1), replace(text(4, "Plates"), after=ONE))
    assert refusal(own) == ("invalid_input", None, ())


def test_cells_of_a_row_are_compared_one_by_one(world: World) -> None:
    world.make(*eating_list())
    row = part_id(10)
    world.saved(WriteCells(row, 1, {THREE: "tried"}))
    world.saved(WriteCells(row, 1, {TWO: "Cafe Zero"}))
    assert body(world, row) == {TWO: "Cafe Zero", THREE: "tried"}
    late = WriteCells(row, 1, {TWO: "Cafe Nil"})
    assert refusal(world.change(late)) == (*CONFLICT, (row,))
    # An emptied cell is no longer there, and 1 is not the same as true.
    world.saved(WriteCells(row, 3, {TWO: None, THREE: 1}))
    assert body(world, row) == {THREE: 1}
    assert world.saved(WriteCells(row, 4, {THREE: True})).parts == (row,)
    late = WriteCells(row, 4, {THREE: "tried"})
    assert refusal(world.change(late)) == (*CONFLICT, (row,))


@pytest.mark.parametrize(
    "edit",
    [
        WritePart(part_id(99), 1, {}),
        WriteCells(ONE, 1, {}),
        WritePart(part_id(10), 1, {}),
        WriteCells(part_id(10), 1, {part_id(99): "x"}),
        AddPart(part_id(20), ROW, ONE, LAST, {part_id(99): "x"}),
        AddPart(part_id(20), ROW, None, LAST, {TWO: "x"}),
        AddPart(part_id(20), "text", part_id(99), LAST),
        AddPart(part_id(20), "text", None, TWO),
        MovePart(ONE, 1, TWO, LAST),
        MovePart(ONE, 1, ONE, LAST),
        MovePart(ONE, 1, None, part_id(10)),
        WriteCells(part_id(10), 0, {TWO: "x"}),
        WriteCells(part_id(10), 2, {TWO: "x"}),
        SetTitle("Picnic plan", ""),
        ShapePart(ONE, 1, "x" * 257, {}),
    ],
)
def test_an_edit_that_does_not_fit_is_invalid(world: World, edit: ArtifactEdit) -> None:
    world.make(*eating_list())
    before = world.now()
    assert refusal(world.change(edit)) == ("invalid_input", None, ())
    assert world.now() == before


def test_a_part_s_id_is_never_used_twice(world: World) -> None:
    world.make(*TEXTS)
    used = ("conflict", "part_id_used", ())
    assert refusal(world.change(text(1, "Bread"))) == used
    world.saved(TakeOutPart(ONE, 1))
    assert refusal(world.change(text(1, "Bread"))) == used


def test_private_is_never_lost_and_hides_the_artifact_from_other_runs(
    world: World,
) -> None:
    world.make(*TEXTS)
    # Writing it is enough, even when nothing else changes.
    same = WritePart(ONE, 1, {"md": "Bread"}, "Bread")
    private = replace(change(same, change_id="1"), asker="private_run", by=RUN)
    assert done(run(world.store.save(private))).version == 1
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    assert world.now().head.private
    ordinary = replace(change(same, change_id="2"), asker="run", by=RUN)
    never_made = replace(ordinary, artifact_id="a-0000000000ff")
    hidden = refusal(run(world.store.save(ordinary)))
    assert hidden == refusal(run(world.store.save(never_made)))
    assert hidden == ("invalid_input", None, ())
    assert refusal(run(world.store.delete(ARTIFACT, RUN, "run"))) == hidden
    done_by_you = run(world.store.delete(ARTIFACT, YOU, "you"))
    assert done_by_you is None
    assert refusal(run(world.store.save(ordinary))) == hidden
    assert refusal(run(world.store.bring_back(ARTIFACT, RUN, "run"))) == hidden


def test_a_new_artifact_is_marked_as_its_writer_is(world: World) -> None:
    made = replace(new(*TEXTS), asker="private_run", by=RUN, outside=True)
    done(run(world.store.make(made)))
    assert (world.now().head.private, world.now().head.outside) == (True, True)


def test_outside_text_marks_the_artifact_for_good(world: World) -> None:
    world.make(*TEXTS)
    assert not world.now().head.outside
    read_outside = replace(change(WritePart(ONE, 1, {"md": "Rolls"})), outside=True)
    done(run(world.store.save(read_outside)))
    world.saved(WritePart(ONE, 2, {"md": "Bread"}))
    assert world.now().head.outside
    head = run(world.library.head(ARTIFACT))
    assert head == world.now().head


def test_a_deleted_artifact_takes_no_change_and_comes_back_whole(world: World) -> None:
    world.make(*TEXTS)
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}, "Rolls"))
    before = world.now()
    for _ in range(2):
        assert run(world.store.delete(ARTIFACT, YOU, "you")) is None
    assert world.now().head.deleted_at is not None
    late = world.change(WritePart(ONE, 2, {"md": "Buns"}))
    assert refusal(late) == ("conflict", "deleted", ())
    assert run(world.library.find("rolls", 5, True)) == ()
    for _ in range(2):
        assert run(world.store.bring_back(ARTIFACT, YOU, "you")) is None
    assert world.now() == before
    found = run(world.library.find("rolls", 5, True))
    assert isinstance(found, tuple) and len(found) == 1
    found = run(world.library.find("picnic", 5, True))
    assert isinstance(found, tuple) and len(found) == 1
    assert world.at(1).parts[0].body == {"md": "Bread"}


def test_an_emptied_artifact_is_gone_and_its_id_is_not_given_again(
    world: World,
) -> None:
    world.make(*TEXTS)
    kept = run(world.store.empty(ARTIFACT, YOU))
    assert refusal(kept) == ("invalid_input", None, ())
    run(world.store.delete(ARTIFACT, YOU, "you"))
    for _ in range(2):
        assert run(world.store.empty(ARTIFACT, YOU)) is None
    head = run(world.library.head(ARTIFACT))
    assert isinstance(head, ArtifactHead)
    assert (head.title, head.deleted_at is None) == ("", False)
    assert run(world.library.get(ARTIFACT)) is None
    assert run(world.library.get_at(ARTIFACT, 1)) is None
    assert run(world.library.versions(ARTIFACT)) == ()
    assert refusal(run(world.store.bring_back(ARTIFACT, YOU, "you")))[0] == (
        "invalid_input"
    )
    again = run(world.store.make(new(*TEXTS)))
    assert refusal(again)[:2] == ("conflict", "same_change")
    late = world.change(WritePart(ONE, 1, {"md": "Buns"}))
    assert refusal(late) == ("conflict", "deleted", ())


def test_an_id_that_was_never_made_is_invalid(world: World) -> None:
    for call in (
        world.store.save(change(SetTitle("a", "b"))),
        world.store.delete(ARTIFACT, YOU, "you"),
        world.store.delete("not an id", YOU, "you"),
        world.store.bring_back(ARTIFACT, YOU, "you"),
        world.store.empty(ARTIFACT, YOU),
        world.store.empty(ARTIFACT, ByYou("")),
    ):
        assert refusal(run(call)) == ("invalid_input", None, ())


def test_an_artifact_can_say_what_it_was_made_from(world: World) -> None:
    run(world.store.make(new(artifact_id="a-0000000000bb")))
    made_from = (ThingName("artifact", "a-0000000000bb", at=3), ThingName("job", "j"))
    made = run(world.store.make(replace(new(*TEXTS), by=RUN, made_from=made_from)))
    assert done(made).version == 1


SOURCE = "a-0000000000bb"


@pytest.mark.parametrize("private", [True, False])
@pytest.mark.parametrize("outside", [True, False])
def test_what_is_made_from_an_artifact_has_its_marks(
    world: World, private: bool, outside: bool
) -> None:
    source = replace(new(artifact_id=SOURCE), outside=outside)
    done(
        run(
            world.store.make(replace(source, asker="private_run" if private else "you"))
        )
    )
    done(
        run(
            world.store.make(replace(new(), made_from=(ThingName("artifact", SOURCE),)))
        )
    )
    head = world.now().head
    assert (head.private, head.outside) == (private, outside)


def test_nothing_is_left_beside_a_tab(world: World) -> None:
    world.make(text(1, "Bread"))
    into_a_tab = (AddPart(THREE, TAB, None, FIRST), MovePart(ONE, 1, THREE, LAST))
    # Added while the writer of the tab still had the first version before it.
    world.saved(text(2, "Cheese"))
    assert refusal(world.change(*into_a_tab)) == (*CONFLICT, (TWO,))
    world.saved(TakeOutPart(TWO, 2))
    world.saved(*into_a_tab)
    late = part_id(4)
    assert refusal(world.change(text(4, "Jam"))) == (*CONFLICT, (late,))
    world.saved(AddPart(late, "text", THREE, LAST))


def test_a_run_makes_nothing_from_an_artifact_it_can_t_know_of(world: World) -> None:
    done(run(world.store.make(replace(new(artifact_id=SOURCE), asker="private_run"))))
    for source in (SOURCE, "a-0000000000ff"):
        copy = replace(new(), asker="run", made_from=(ThingName("artifact", source),))
        failure = failure_of(run(world.store.make(copy)))
        assert failure.kind == "invalid_input"
        assert failure.message == f"There is no artifact {source}."
    assert run(world.library.head(ARTIFACT)) is None


def test_a_used_id_says_the_same_whatever_it_was_used_for(world: World) -> None:
    mine = replace(new(*TEXTS), asker="run", by=RUN)
    done(run(world.store.make(mine)))
    world.saved(SetTitle("Picnic plan", "Lunch plan"))
    other = failure_of(run(world.store.make(replace(mine, title="Other"))))
    private = replace(change(change_id="mark"), asker="private_run")
    done(run(world.store.save(private)))
    # The run made it, but by now it is private: the answer is no longer given.
    assert failure_of(run(world.store.make(mine))) == other
    run(world.store.delete(ARTIFACT, YOU, "you"))
    run(world.store.empty(ARTIFACT, YOU))
    assert failure_of(run(world.store.make(replace(mine, asker="you")))) == other


def test_a_row_with_all_its_cells_has_a_size_limit(world: World) -> None:
    world.make(*eating_list(1))
    world.saved(WriteCells(part_id(10), 1, {TWO: "x" * 12_000}))
    before = world.now()
    over = world.change(WriteCells(part_id(10), 2, {THREE: "y" * 12_000}))
    assert refusal(over)[0] == "too_large"
    assert world.now() == before


def test_a_cell_of_a_column_that_went_since_is_a_conflict(world: World) -> None:
    world.make(*eating_list(1))
    world.saved(TakeOutPart(THREE, 1))
    late = world.change(WriteCells(part_id(10), 1, {THREE: "visited"}))
    assert refusal(late) == (*CONFLICT, (THREE,))
    again = world.change(WriteCells(part_id(10), 2, {THREE: "visited"}))
    assert refusal(again)[0] == "invalid_input"


def _nested(levels: int) -> dict[str, JsonValue]:
    value: JsonValue = "x"
    for _ in range(levels - 1):
        value = [value]
    return {"a": value}


@pytest.mark.parametrize("levels", [33, 5_000])
def test_a_part_s_json_goes_only_so_deep(world: World, levels: int) -> None:
    world.make(*eating_list(1), text(5, "Bread"))
    deep = _nested(levels)
    for edit in (
        WritePart(part_id(5), 1, deep),
        WriteCells(part_id(10), 1, {TWO: deep}),
        ShapePart(part_id(5), 1, "", deep),
        AddPart(part_id(6), "text", None, LAST, deep),
        AddPart(part_id(6), "text", None, LAST, settings=deep),
    ):
        assert refusal(world.change(edit))[0] == "invalid_input"
    other = new(AddPart(part_id(6), "text", None, LAST, deep), artifact_id=SOURCE)
    assert refusal(run(world.store.make(other)))[0] == "invalid_input"
    world.saved(WritePart(part_id(5), 1, _nested(32)))
    assert body(world, part_id(5)) == _nested(32)


@pytest.mark.parametrize("odd", ["a\nb", "a\x00b", "a\u202eb", "a\u2028b", "a\ud800b"])
def test_a_name_that_is_not_one_line_is_invalid(world: World, odd: str) -> None:
    world.make(text(1, "Bread"))
    for edit in (
        SetTitle("Picnic plan", odd),
        ShapePart(ONE, 1, odd, {}),
        AddPart(TWO, "text", None, LAST, name=odd),
        SetLook(1, replace(PLAIN, name=odd)),
    ):
        assert refusal(world.change(edit))[0] == "invalid_input"
    for wrong in (
        change(change_id=odd),
        replace(change(), line=odd),
        replace(change(), by=ByYou(odd)),
    ):
        assert refusal(run(world.store.save(wrong)))[0] == "invalid_input"
    assert refusal(run(world.store.delete(ARTIFACT, ByYou(odd), "you")))[0] == (
        "invalid_input"
    )
    made = replace(new(artifact_id=SOURCE), title=odd)
    assert refusal(run(world.store.make(made)))[0] == "invalid_input"
    # A joined emoji and a mark that a script needs are no such thing.
    family = "\U0001f468\u200d\U0001f469 \u200fשלום"
    assert world.saved(SetTitle("Picnic plan", family)).title


def test_a_value_of_the_wrong_kind_is_invalid(world: World) -> None:
    world.make(text(1, "Bread"))
    for size in (1.5, True):
        look = replace(PLAIN, heading_size=cast(int, size))
        assert refusal(world.change(SetLook(1, look)))[0] == "invalid_input"
    odd = replace(new(artifact_id=SOURCE), type=cast(ArtifactType, "poem"))
    assert refusal(run(world.store.make(odd)))[0] == "invalid_input"
