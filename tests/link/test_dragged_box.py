"""A box you drag on a whiteboard is saved where you put it, and nothing else is."""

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


def dragged(settings: object, part: str = PACK) -> ArtifactChangeAsked:
    return ArtifactChangeAsked(kind="arrange", part=part, settings=json.dumps(settings))


def test_a_dragged_box_keeps_its_place_and_all_else(world: World) -> None:
    before = world.now().parts
    found = pressed(world, dragged({"at": PLACE}), forms=(FORM,))
    assert isinstance(found, ArtifactChangeReturns) and found.version == 2
    after = world.now().parts
    assert after[1].settings == {**before[1].settings, "at": PLACE}
    assert after[1].body == before[1].body
    assert [after[0], *after[2:]] == [before[0], *before[2:]]


def test_new_words_from_a_chat_meanwhile_are_no_clash(world: World) -> None:
    world.saved(WritePart(PACK, 1, {"text": "Pack it all"}, "Pack it all"))
    found = pressed(world, dragged({"at": PLACE}), forms=(FORM,))
    assert isinstance(found, ArtifactChangeReturns)
    box = world.now().parts[1]
    assert (box.body["text"], box.settings["at"]) == ("Pack it all", PLACE)


@pytest.mark.parametrize(
    "asked",
    [
        dragged({"at": PLACE}, part=ARROW),
        dragged({"at": PLACE}, part=ROOT),
        dragged({"at": PLACE, "key": "b2"}),
        dragged({"key": "b2"}),
        dragged({"at": {**PLACE, "x": 1e9}}),
        dragged({"at": {**PLACE, "x": float("nan")}}),
        dragged({"at": {**PLACE, "x": True}}),
        dragged({"at": {**PLACE, "x": "1"}}),
        dragged({"at": {**PLACE, "way": "up"}}),
        dragged({"at": {**PLACE, "board_way": None}}),
        dragged({"at": {**PLACE, "side_by_side": 1}}),
        dragged({"at": {**PLACE, "more": 1}}),
        dragged(["at"]),
        ArtifactChangeAsked(kind="arrange", part=PACK, settings="{"),
        ArtifactChangeAsked(kind="arrange", part=PACK),
        ArtifactChangeAsked(kind="arrange", settings="{}"),
    ],
)
def test_nothing_but_a_place_of_a_box_is_saved(
    world: World, asked: ArtifactChangeAsked
) -> None:
    found = pressed(world, asked, forms=(FORM,))
    assert isinstance(found, Refusal) and found.reason == "bad_change"
    assert world.now().head.version == 1
