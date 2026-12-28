"""What you change on a whiteboard by hand is saved, and nothing else is: where
you put a box, and the words you type."""

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core.artifact_changes import part_ids
from lamplighter.ports import Failure, WritePart
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ArtifactChangeAsked, ArtifactChangeReturns
from tests.artifact_kit import World, new, open_world, part_id
from tests.link.test_artifact_change import pressed
from tests.sqlite.helpers import run

FORM = WhiteboardForm()
BOARD = """{"boxes": [{"id": "b1", "text": "Pack"}, {"id": "b2", "text": "Move"}],
 "arrows": [{"from": "b1", "to": "b2"}]}"""
ROOT, PACK, ARROW = part_id(1), part_id(2), part_id(4)
PLACE = {
    "x": 140,
    "y": -20.5,
    "way": "down",
    "side_by_side": False,
    "board_way": "down",
}


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    parts = FORM.read(BOARD, part_ids(part_id))
    assert isinstance(parts, tuple)
    made = dataclasses.replace(new(*parts), type="whiteboard")
    assert not isinstance(run(opened.store.make(made)), Failure)
    yield opened
    opened.connection.close()


def by_hand(settings: object, part: str = PACK) -> ArtifactChangeAsked:
    return ArtifactChangeAsked(kind="arrange", part=part, settings=json.dumps(settings))


def test_a_dragged_box_keeps_its_place_and_all_else(world: World) -> None:
    before = world.now().parts
    found = pressed(world, by_hand({"at": PLACE}), forms=(FORM,))
    assert isinstance(found, ArtifactChangeReturns) and found.version == 2
    after = world.now().parts
    assert after[1].settings == {**before[1].settings, "at": PLACE}
    assert after[1].body == before[1].body
    assert [after[0], *after[2:]] == [before[0], *before[2:]]


def test_new_words_from_a_chat_meanwhile_are_no_clash(world: World) -> None:
    world.saved(WritePart(PACK, 1, {"text": "Pack it all"}, "Pack it all"))
    found = pressed(world, by_hand({"at": PLACE}), forms=(FORM,))
    assert isinstance(found, ArtifactChangeReturns)
    box = world.now().parts[1]
    assert (box.body["text"], box.settings["at"]) == ("Pack it all", PLACE)


def test_typed_words_take_the_place_of_the_old_ones(world: World) -> None:
    for version, (part, typed) in enumerate(((PACK, "Wrap"), (ARROW, "next")), 1):
        found = pressed(
            world,
            by_hand({"text": typed}, part=part),
            version=version,
            request=f"r-{version}",
            forms=(FORM,),
        )
        assert isinstance(found, ArtifactChangeReturns), found
        body = next(p.body for p in world.now().parts if p.part_id == part)
        assert body["text"] == typed


def test_typed_words_are_not_put_over_those_a_chat_wrote_meanwhile(
    world: World,
) -> None:
    world.saved(WritePart(PACK, 1, {"text": "Pack it all"}, "Pack it all"))
    found = pressed(world, by_hand({"text": "Wrap"}), forms=(FORM,))
    assert isinstance(found, Refusal) and found.reason == "changed_since_shown"
    assert world.now().parts[1].body["text"] == "Pack it all"


def test_words_there_is_no_room_for_are_refused_with_the_reason(world: World) -> None:
    found = pressed(world, by_hand({"text": "a" * 201}), forms=(FORM,))
    assert isinstance(found, Refusal) and found.reason == "bad_change"
    assert "There is room for 200 characters here." in found.message.text
    assert world.now().head.version == 1


@pytest.mark.parametrize(
    "asked",
    [
        by_hand({"text": "Up"}, part=ROOT),
        by_hand({"text": 7}),
        by_hand({"text": "Wrap", "at": PLACE}),
        by_hand({"at": PLACE}, part=ARROW),
        by_hand({"at": PLACE}, part=ROOT),
        by_hand({"at": PLACE, "key": "b2"}),
        by_hand({"key": "b2"}),
        by_hand({"at": {**PLACE, "x": 1e9}}),
        by_hand({"at": {**PLACE, "x": float("nan")}}),
        by_hand({"at": {**PLACE, "x": True}}),
        by_hand({"at": {**PLACE, "x": "1"}}),
        by_hand({"at": {**PLACE, "way": "up"}}),
        by_hand({"at": {**PLACE, "board_way": None}}),
        by_hand({"at": {**PLACE, "side_by_side": 1}}),
        by_hand({"at": {**PLACE, "more": 1}}),
        by_hand(["at"]),
        ArtifactChangeAsked(kind="arrange", part=PACK, settings="{"),
        ArtifactChangeAsked(kind="arrange", part=PACK),
        ArtifactChangeAsked(kind="arrange", settings="{}"),
    ],
)
def test_nothing_but_a_place_or_words_is_saved(
    world: World, asked: ArtifactChangeAsked
) -> None:
    found = pressed(world, asked, forms=(FORM,))
    assert isinstance(found, Refusal) and found.reason == "bad_change"
    assert world.now().head.version == 1
