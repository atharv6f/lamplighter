"""What you change on a slide by hand is saved through the link, beside what a
chat does to the same slide meanwhile."""

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters.slides import SlidesForm
from lamplighter.core.artifact_changes import part_ids
from lamplighter.ports import Failure, WritePart
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ArtifactChangeAsked, ArtifactChangeReturns
from tests.artifact_kit import World, new, open_world, part_id
from tests.link.test_artifact_change import pressed
from tests.slides.kit import DECK, MadeUpLayout
from tests.sqlite.helpers import run

FORM = SlidesForm(MadeUpLayout())
SLIDE, HEADING, UNDER, BIG = (part_id(number) for number in (2, 3, 4, 5))
MOVED = {"translate": "40px -20px"}


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    parts = FORM.read(DECK, part_ids(part_id))
    assert isinstance(parts, tuple)
    made = dataclasses.replace(new(*parts), type="slides")
    assert not isinstance(run(opened.store.make(made)), Failure)
    yield opened
    opened.connection.close()


def arranged(part: str, settings: object) -> ArtifactChangeAsked:
    return ArtifactChangeAsked(kind="arrange", part=part, settings=json.dumps(settings))


def html(world: World, part: str) -> object:
    return next(p.body["html"] for p in world.now().parts if p.part_id == part)


def test_a_box_put_where_it_is_already_is_no_failure(world: World) -> None:
    asked = arranged(HEADING, {"style": MOVED})
    for version in (1, 2):
        found = pressed(
            world, asked, version=version, request=f"r-{version}", forms=(FORM,)
        )
        assert isinstance(found, ArtifactChangeReturns), found
    assert "translate:40px -20px" in str(html(world, HEADING))


def test_a_card_moves_though_a_chat_changed_its_words(world: World) -> None:
    world.saved(WritePart(BIG, 1, {"html": "<p>8/10</p>"}, "8/10"))
    asked = arranged(BIG, {"style": MOVED, "up": 1, "holds": [BIG]})
    found = pressed(world, asked, forms=(FORM,))
    assert isinstance(found, ArtifactChangeReturns), found
    assert html(world, BIG) == "<p>8/10</p>"


def test_a_box_a_chat_changed_is_not_put_back_as_it_was(world: World) -> None:
    world.saved(WritePart(HEADING, 1, {"html": "<h1>Sold out</h1>"}, "Sold out"))
    found = pressed(world, arranged(HEADING, {"style": MOVED}), forms=(FORM,))
    assert isinstance(found, Refusal) and found.reason == "changed_since_shown"
    assert html(world, HEADING) == "<h1>Sold out</h1>"
