"""The promises of ArtifactLibrary: what is there, what it was, and the search."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

import pytest

from lamplighter.ports import (
    COLUMN,
    LAST,
    ROW,
    AddPart,
    ArtifactEdit,
    ArtifactHead,
    ArtifactVersion,
    FoundArtifact,
    GoBack,
    GoBackLayout,
    JsonObject,
    MovePart,
    SetLook,
    SetTitle,
    ShapePart,
    TakeBack,
    TakenOutRow,
    TakeOutPart,
    WriteCells,
    WritePart,
    YourHand,
)
from tests.artifact_forms import CASES, ids_from
from tests.artifact_kit import (
    ARTIFACT,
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
    text,
)
from tests.sqlite.helpers import run

ONE, TWO, THREE = ids(1, 2, 3)
SETTING: JsonObject = {"rows_in": "a-b"}
OTHER, THIRD = "a-00000000000b", "a-00000000000c"


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def make(world: World, artifact_id: str, title: str, *said: str) -> None:
    """Make an artifact a second after the last one."""
    world.clock.wall += timedelta(seconds=1)
    number = int(artifact_id[-1], 16) * 100
    parts = [text(number + n, words) for n, words in enumerate(said)]
    made = replace(new(*parts, artifact_id=artifact_id), title=title)
    done(run(world.store.make(made)))


def find(
    world: World, typed: str, limit: int = 10, private: bool = True
) -> tuple[FoundArtifact, ...]:
    found = run(world.library.find(typed, limit, private))
    assert isinstance(found, tuple), found
    return found


def found_ids(world: World, typed: str, limit: int = 10) -> list[str]:
    return [each.head.artifact_id for each in find(world, typed, limit)]


def every(world: World, private: bool) -> tuple[ArtifactHead, ...]:
    heads = run(world.library.all(private))
    assert isinstance(heads, tuple), heads
    return heads


def make_private(world: World, artifact_id: str) -> None:
    mark = replace(change(change_id="private"), artifact_id=artifact_id)
    done(run(world.store.save(replace(mark, asker="private_run", by=RUN))))


def test_an_id_that_was_never_made_gives_nothing(world: World) -> None:
    for artifact_id in (ARTIFACT, "", "a-1"):
        assert run(world.library.head(artifact_id)) is None
        assert run(world.library.get(artifact_id)) is None
        assert run(world.library.get_at(artifact_id, 1)) is None
        assert run(world.library.versions(artifact_id)) == ()


def test_an_earlier_version_is_what_it_was(world: World) -> None:
    world.make(*eating_list())
    first = world.now()
    world.saved(WriteCells(part_id(10), 1, {TWO: "Cafe Zero"}), SetLook(1, WARM))
    second = world.now()
    world.saved(TakeOutPart(ONE, 2))
    for version, was in ((1, first), (2, second)):
        at = world.at(version)
        assert (at.version, at.look, at.parts) == (version, was.look, was.parts)
    for never in (0, 4, -1):
        assert run(world.library.get_at(ARTIFACT, never)) is None


def test_parts_come_in_reading_order(world: World) -> None:
    world.make(
        AddPart(ONE, "section", None, LAST),
        AddPart(TWO, "section", None, LAST),
        text(3, "In two", TWO),
        text(4, "In one", ONE),
        AddPart(part_id(5), "section", ONE, "first"),
        text(6, "Deep in one", part_id(5)),
    )
    parts = world.now().parts
    assert [p.part_id for p in parts] == list(ids(1, 5, 6, 4, 2, 3))


def test_each_version_says_who_made_it_and_whether_the_layout_changed(
    world: World,
) -> None:
    world.make(*eating_list())
    world.clock.wall += timedelta(seconds=1)
    cells = change(WriteCells(part_id(10), 1, {TWO: "Cafe Zero"}))
    done(run(world.store.save(replace(cells, by=RUN, line="Fixed a name"))))
    world.saved(AddPart(part_id(12), ROW, ONE, LAST))
    world.saved(MovePart(THREE, 1, ONE, "first"))
    world.saved(SetLook(1, WARM))
    world.saved(SetTitle("Picnic plan", "Lunch plan"))
    world.saved(TakeOutPart(part_id(12), 3))
    world.saved(TakeOutPart(TWO, 7))
    versions = run(world.library.versions(ARTIFACT))
    assert isinstance(versions, tuple)
    assert [v.version for v in versions] == [8, 7, 6, 5, 4, 3, 2, 1]
    layouts = [v.version for v in versions if v.layout]
    assert layouts == [8, 5, 4, 1]
    assert [v.version for v in versions if v.titled] == [6, 1]
    assert [v.version for v in versions if v.parts] == [8, 7, 4, 3, 2, 1]
    assert versions[6] == ArtifactVersion(
        2,
        "2026-11-26T07:35:13.345Z",
        RUN,
        "Fixed a name",
        layout=False,
        parts=True,
        titled=False,
    )
    assert (versions[7].by, versions[7].at) == (YOU, "2026-11-26T07:35:12.345Z")


def test_a_version_that_put_another_back_says_which(world: World) -> None:
    world.make(*eating_list())
    world.saved(WriteCells(part_id(10), 1, {TWO: "Cafe Zero"}))
    world.saved(GoBack(1, 2))
    world.saved(TakeBack(3, 3))
    world.saved(GoBackLayout(1, 4), SetTitle("Picnic plan", "Lunch plan"))
    versions = run(world.library.versions(ARTIFACT))
    assert isinstance(versions, tuple)
    told = [(v.version, v.back_to, v.undid) for v in versions]
    assert told[-4:] == [
        (4, None, True),
        (3, 1, False),
        (2, None, False),
        (1, None, False),
    ]
    # The new title is a version. Going back with nothing to put back is told too.
    assert told[:-4] == [(5, 1, False)]


def test_a_later_mark_does_not_add_a_version_or_change_its_maker(world: World) -> None:
    world.make(text(1, "Bread"))
    make_private(world, ARTIFACT)
    versions = run(world.library.versions(ARTIFACT))
    assert isinstance(versions, tuple)
    assert [(v.version, v.by) for v in versions] == [(1, YOU)]


def test_the_list_gives_the_newest_change_first(world: World) -> None:
    make(world, ARTIFACT, "Picnic plan", "Bread")
    make(world, OTHER, "Shopping")
    make(world, THIRD, "Budget")
    assert [h.artifact_id for h in every(world, True)] == [THIRD, OTHER, ARTIFACT]
    world.clock.wall += timedelta(seconds=1)
    world.saved(WritePart(part_id(1000), 1, {"md": "Rolls"}))
    run(world.store.delete(THIRD, YOU, "you"))
    assert [h.artifact_id for h in every(world, True)] == [ARTIFACT, OTHER]


def test_private_ones_are_as_if_never_made_to_who_may_not_know(world: World) -> None:
    make(world, ARTIFACT, "Lemon cake", "Lemon")
    make(world, OTHER, "Lemon tart", "Lemon")
    make(world, THIRD, "Drinks", "Lemonade with lemon")
    make_private(world, OTHER)
    make_private(world, THIRD)
    assert [h.artifact_id for h in every(world, False)] == [ARTIFACT]
    # The limit counts only what may be known, in titles and in parts.
    found = find(world, "lemon", limit=1, private=False)
    assert [each.head.artifact_id for each in found] == [ARTIFACT]
    assert find(world, "drinks", private=False) == ()
    assert find(world, "lemonade", private=False) == ()
    assert len(find(world, "lemon", private=True)) == 3


def test_the_ones_with_a_setting_have_it_now(world: World) -> None:
    def named(private: bool = True, value: str = "a-b") -> list[str]:
        found = run(world.library.with_setting("rows_in", value, private))
        assert isinstance(found, tuple), found
        return [head.artifact_id for head in found]

    for artifact_id, asker in ((OTHER, "you"), (THIRD, "private_run")):
        world.clock.wall += timedelta(seconds=1)
        # Two parts with it are one artifact.
        parts = [
            replace(text(int(artifact_id[-1], 16) * 100 + n, "Hm."), settings=SETTING)
            for n in (1, 2)
        ]
        made = replace(new(*parts, artifact_id=artifact_id), asker=asker)
        done(run(world.store.make(made)))
    assert named() == [THIRD, OTHER] and named(private=False) == [OTHER]
    assert named(value="a-") == [] == named(value="a-c")
    first, second = ids(1101, 1102)
    let_go = change(TakeOutPart(first, 1), TakeOutPart(second, 1))
    done(run(world.store.save(replace(let_go, artifact_id=OTHER))))
    assert named() == [THIRD]


def test_a_search_gives_titles_first_then_parts_and_each_artifact_once(
    world: World,
) -> None:
    make(world, ARTIFACT, "Shopping", "Take the lemon juice", "Another lemon")
    make(world, OTHER, "Lemonade stand", "Lemon and sugar")
    make(world, THIRD, "A lemon cake", "Flour")
    make(world, "a-00000000000d", "Drinks", "Lemonade")
    found = find(world, "Lemon")
    assert [each.head.artifact_id for each in found] == [
        THIRD,
        OTHER,
        ARTIFACT,
        "a-00000000000d",
    ]
    assert [each.part_id for each in found][:2] == [None, None]
    assert found[0].line == "A lemon cake"
    assert (found[2].part_id, found[2].line) == (
        part_id(1000),
        "Take the lemon juice",
    )
    assert find(world, "lemon", limit=-1) == ()
    for limit in range(5):
        assert found_ids(world, "lemon", limit) == [
            each.head.artifact_id for each in found[:limit]
        ]


def test_the_newest_change_comes_first(world: World) -> None:
    make(world, ARTIFACT, "One", "river walk")
    make(world, OTHER, "Two", "river bank")
    assert found_ids(world, "river") == [OTHER, ARTIFACT]
    world.clock.wall += timedelta(seconds=1)
    world.saved(SetTitle("One", "First"))
    assert found_ids(world, "river") == [ARTIFACT, OTHER]


def test_every_word_must_be_there_and_the_last_may_be_half_typed(world: World) -> None:
    make(world, ARTIFACT, "Trip", "A walk by the river", "Étienne brings 7 plates")
    assert found_ids(world, "river walk") == [ARTIFACT]
    assert found_ids(world, "walk riv") == [ARTIFACT]
    assert found_ids(world, "riv walk") == []
    assert found_ids(world, "river spoons") == []
    assert found_ids(world, "etienne") == [ARTIFACT]


def test_words_in_different_places_of_an_artifact_are_found(world: World) -> None:
    make(world, ARTIFACT, "Trip", "A walk by the river", "Bring 7 plates")
    make(world, OTHER, "Party", "Bring 9 plates")
    for typed in ("river plates", "plates riv", "trip plates", "river river tri"):
        assert found_ids(world, typed) == [ARTIFACT], typed
    # Only the last word may be half typed, and no word may be missing.
    for typed in ("riv plates", "river plates party"):
        assert found_ids(world, typed) == [], typed
    (found,) = find(world, "trip plates")
    assert (found.part_id, found.line) == (part_id(1001), "Bring 7 plates")
    world.saved(TakeOutPart(part_id(1001), 1))
    assert found_ids(world, "river plates") == []


def test_as_many_words_as_a_search_may_have_can_stand_apart(world: World) -> None:
    letters = [chr(0x4E00 + n) for n in range(128)]
    make(world, ARTIFACT, "Trip", " ".join(letters[:60]), " ".join(letters[60:]))
    assert found_ids(world, " ".join(letters)) == [ARTIFACT]


def test_words_together_come_before_words_apart(world: World) -> None:
    make(world, OTHER, "Two", "river plates")
    world.clock.wall += timedelta(seconds=1)
    make(world, ARTIFACT, "One", "river", "plates")
    assert found_ids(world, "river plates") == [OTHER, ARTIFACT]
    assert found_ids(world, "river plates", 1) == [OTHER]


def test_words_apart_in_a_private_or_deleted_artifact_are_not_given(
    world: World,
) -> None:
    make(world, ARTIFACT, "Trip", "river", "plates")
    make_private(world, ARTIFACT)
    assert find(world, "river plates", private=False) == ()
    assert found_ids(world, "river plates") == [ARTIFACT]
    run(world.store.delete(ARTIFACT, YOU, "you"))
    assert found_ids(world, "river plates") == []


def test_a_part_that_holds_nothing_is_found_by_its_name_now(world: World) -> None:
    world.make(
        AddPart(ONE, "table", None, LAST, words="Not used", name="Food bills"),
        AddPart(TWO, COLUMN, ONE, LAST, name="Restaurant"),
        AddPart(THREE, "style", None, LAST, {"css": "a"}, name="Style"),
    )
    assert [each.part_id for each in find(world, "food bills")] == [ONE]
    assert [each.part_id for each in find(world, "restaurant")] == [TWO]
    assert find(world, "used") == ()
    # The name of a part that holds something is not what it says.
    assert find(world, "style") == ()
    world.saved(ShapePart(TWO, 1, "Cafe", {}))
    assert find(world, "restaurant") == ()
    assert [each.part_id for each in find(world, "cafe")] == [TWO]
    world.saved(TakeOutPart(TWO, 2))
    assert find(world, "cafe") == ()
    world.saved(GoBackLayout(1, 3))
    assert [each.part_id for each in find(world, "restaurant")] == [TWO]


def test_a_name_is_found_after_a_write_that_leaves_the_part_empty(
    world: World,
) -> None:
    world.make(AddPart(ONE, "table", None, LAST, name="Food bills"))
    world.saved(WritePart(ONE, 1, {}))
    assert found_ids(world, "food bills") == [ARTIFACT]


def test_going_back_leaves_a_part_found_by_the_name_it_has(world: World) -> None:
    world.make(AddPart(ONE, "table", None, LAST, name="Bills"))
    world.saved(ShapePart(ONE, 1, "Costs", {}))
    world.saved(TakeOutPart(ONE, 2))
    for read_at in (3, 4):
        world.saved(GoBack(1, read_at))
        assert found_ids(world, "bills") == [ARTIFACT], read_at
        assert found_ids(world, "costs") == [], read_at


@pytest.mark.parametrize(
    "typed", ["", "  ", '"', "*", "river*", 'NOT "', "river OR x", "words:river", "-"]
)
def test_nothing_typed_is_read_as_an_order(world: World, typed: str) -> None:
    make(world, ARTIFACT, "Trip", "A walk by the river")
    assert found_ids(world, typed) == ([ARTIFACT] if typed == "river*" else [])


def test_a_search_looks_only_at_what_is_there_now(world: World) -> None:
    make(world, ARTIFACT, "Trip", "A walk by the river", "Bring bread")
    world.saved(WritePart(part_id(1000), 1, {"md": "A swim"}, "A swim"))
    assert found_ids(world, "river") == []
    assert found_ids(world, "swim") == [ARTIFACT]
    world.saved(TakeOutPart(part_id(1001), 1))
    assert found_ids(world, "bread") == []
    world.saved(SetTitle("Trip", "Holiday"))
    assert (found_ids(world, "trip"), found_ids(world, "holi")) == ([], [ARTIFACT])


def test_a_row_is_found_by_the_cells_whose_column_is_there(world: World) -> None:
    world.make(*eating_list(rows=1))
    row = part_id(10)
    world.saved(WriteCells(row, 1, {TWO: ["Oak", "Elm"], THREE: True}))
    world.saved(WriteCells(row, 2, {THREE: "tried"}))
    assert [each.part_id for each in find(world, "tried")] == [row]
    assert [each.part_id for each in find(world, "elm oak")] == [row]
    world.saved(TakeOutPart(THREE, 3))
    assert find(world, "tried") == ()
    world.saved(GoBackLayout(3, 4))
    assert [each.part_id for each in find(world, "tried")] == [row]


def test_a_row_in_another_list_is_found_by_the_columns_there(world: World) -> None:
    other = part_id(30)
    world.make(*eating_list(rows=1), AddPart(other, "list", None, LAST))
    world.saved(MovePart(part_id(10), 1, other, LAST))
    assert find(world, "cafe") == ()


def test_one_part_is_given_as_it_was_at_a_version(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}), TakeOutPart(TWO, 1))
    for version in (1, 2):
        for part in world.at(version).parts:
            given = run(world.library.part_at(ARTIFACT, version, part.part_id))
            assert given == part
    for artifact, version, part in (
        (ARTIFACT, 2, TWO),
        (ARTIFACT, 1, part_id(9)),
        (ARTIFACT, 0, ONE),
        (ARTIFACT, 3, ONE),
        ("a-0000000000ff", 1, ONE),
    ):
        assert run(world.library.part_at(artifact, version, part)) is None


def test_a_word_is_found_whichever_way_its_accents_are_typed(world: World) -> None:
    make(world, ARTIFACT, "Notes", "My r\u00e9sum\u00e9 for the caf\u00e9")
    for typed in ("r\u00e9sum\u00e9", "re\u0301sume\u0301", "resume"):
        assert found_ids(world, typed) == [ARTIFACT], typed


def test_a_search_that_would_hold_everything_up_is_invalid(world: World) -> None:
    make(world, ARTIFACT, "Bread", "Bread")
    assert found_ids(world, "bread " * 42) == [ARTIFACT]
    for typed, limit in (("a " * 129, 10), ("bread", 1_001), ("bread", 2**70)):
        assert refusal(run(world.library.find(typed, limit, True)))[0] == (
            "invalid_input"
        )


def test_the_mark_differs_after_each_change_and_only_then(world: World) -> None:
    marks = [run(world.library.mark())]
    make(world, ARTIFACT, "Picnic", "Bread")
    marks.append(run(world.library.mark()))
    world.saved(SetTitle("Picnic", "Lunch"))
    marks.append(run(world.library.mark()))
    assert run(world.store.delete(ARTIFACT, YOU, "you")) is None
    marks.append(run(world.library.mark()))
    assert run(world.store.bring_back(ARTIFACT, YOU, "you")) is None
    marks.append(run(world.library.mark()))
    assert all(isinstance(mark, str) for mark in marks), marks
    assert all(one != next_one for one, next_one in pairwise(marks))
    assert run(world.library.mark()) == marks[-1]


def test_the_deleted_ones_are_given_until_each_is_emptied(world: World) -> None:
    make(world, ARTIFACT, "Picnic plan")
    make(world, OTHER, "Gift ideas")
    done(
        run(
            world.store.make(
                replace(new(artifact_id=THIRD), asker="private_run", by=RUN)
            )
        )
    )
    assert run(world.library.deleted()) == ()
    for each in (THIRD, ARTIFACT, OTHER):
        world.clock.wall += timedelta(seconds=1)
        run(world.store.delete(each, YOU, "you"))
    deleted = run(world.library.deleted())
    assert isinstance(deleted, tuple)
    assert [each.artifact_id for each in deleted] == [OTHER, ARTIFACT, THIRD]
    assert deleted[0] == run(world.library.head(OTHER))
    run(world.store.bring_back(OTHER, YOU, "you"))
    run(world.store.empty(ARTIFACT, YOU))
    left = run(world.library.deleted())
    assert isinstance(left, tuple)
    assert [each.artifact_id for each in left] == [THIRD]


@pytest.mark.parametrize(
    ("kind", "typed"),
    [
        ("document", "rye"),
        ("slides", "9 of 10"),
        ("whiteboard", "no parcels"),
        ("sheet", "city taxi"),
        ("sheet", "lunch club"),
        ("sheet", "amount"),
        ("sheet", "food in all"),
        ("page", "bill"),
    ],
)
def test_words_in_an_artifact_of_each_type_are_found(
    world: World, kind: str, typed: str
) -> None:
    case = CASES[kind]()
    parts = case.form.read(case.text, ids_from(1))
    assert isinstance(parts, tuple)
    made = replace(new(*parts), type=case.form.type, title="Untold")
    done(run(world.store.make(made)))
    (found,) = find(world, typed)
    assert found.part_id is not None
    assert typed in found.line.lower()


def hand(world: World, version: int) -> YourHand:
    """Give what you did to the list by hand, as it was at a version."""
    found = run(world.library.your_hand(ARTIFACT, version))
    assert isinstance(found, YourHand), found
    return found


def by_a_run(world: World, *edits: ArtifactEdit) -> None:
    """Save edits of a run."""
    world.changes += 1
    made = change(*edits, change_id=f"change-{world.changes}")
    done(run(world.store.save(replace(made, by=RUN))))


@pytest.fixture
def places(world: World) -> World:
    """Give a list that a run made."""
    done(run(world.store.make(replace(new(*eating_list()), by=RUN))))
    return world


def test_a_cell_you_wrote_is_yours_with_what_stood_there(places: World) -> None:
    row = part_id(10)
    places.saved(WriteCells(row, 1, {TWO: "Cafe Zero"}))
    places.saved(WriteCells(row, 2, {TWO: "Cafe Nil"}))
    assert hand(places, 1) == YourHand()
    # Corrected twice, it still says what the run had written.
    assert hand(places, 3) == YourHand({row: {TWO: "Cafe 0"}})


def test_a_cell_a_run_wrote_after_you_is_yours_no_more(places: World) -> None:
    row = part_id(10)
    places.saved(WriteCells(row, 1, {TWO: "Cafe Zero", THREE: "eaten"}))
    by_a_run(places, WriteCells(row, 2, {TWO: "Cafe One"}))
    assert hand(places, 3) == YourHand({row: {THREE: "new"}})


def test_a_cell_you_emptied_is_yours(places: World) -> None:
    places.saved(WriteCells(part_id(10), 1, {THREE: None}))
    assert hand(places, 2) == YourHand({part_id(10): {THREE: "new"}})


def test_a_row_you_added_is_yours(places: World) -> None:
    row = AddPart(part_id(20), ROW, ONE, LAST, {TWO: "Alma"})
    places.saved(row)
    assert hand(places, 2) == YourHand({part_id(20): {TWO: None}})


def test_a_row_you_took_out_is_told_until_it_is_back(places: World) -> None:
    gone = TakenOutRow(ONE, {TWO: "Cafe 0", THREE: "new"})
    places.saved(TakeOutPart(part_id(10), 1))
    by_a_run(places, TakeOutPart(part_id(11), 2))
    assert hand(places, 3) == YourHand(taken_out=(gone,))
    places.saved(TakeBack(2, 2))
    assert hand(places, 4).taken_out == ()


def test_a_row_you_only_moved_was_not_taken_out(places: World) -> None:
    places.saved(MovePart(part_id(10), 1, ONE, part_id(11)))
    assert hand(places, 2) == YourHand()


def test_going_back_makes_nothing_yours(places: World) -> None:
    by_a_run(places, WriteCells(part_id(10), 1, {TWO: "Cafe One"}))
    places.saved(GoBack(1, 2))
    assert hand(places, 3) == YourHand()
