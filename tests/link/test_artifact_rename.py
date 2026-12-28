"""You give an artifact another title in the app."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import get_args

import pytest

from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_rename import artifact_rename
from lamplighter.ports import ArtifactType, ByYou, Failure
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ArtifactRenameParams, ArtifactRenameReturns
from tests.artifact_kit import ARTIFACT, YOU, World, done, new, open_world, text
from tests.link.test_artifact_change import context
from tests.sqlite.helpers import run

OLD = "Picnic plan"


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def renamed(
    world: World,
    title: str,
    before: str = OLD,
    request: str = "request-1",
    artifact: str = ARTIFACT,
) -> object:
    """Give what one press answers, its change made as the act runner makes it."""
    params = ArtifactRenameParams(
        artifact=artifact, before=before, title=title, request_id=request
    )
    plan = run(artifact_rename(context(world), params, "Lamplighter"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal) and found.reason == reason, found


@pytest.mark.parametrize("kind", get_args(ArtifactType.__value__))
def test_every_kind_takes_a_new_title_and_keeps_what_it_says(
    world: World, kind: ArtifactType
) -> None:
    made = dataclasses.replace(new(text(1, "Bread")), type=kind)
    done(run(world.store.make(made)))
    before = world.now()
    # A pasted title may hold a line break.
    assert isinstance(renamed(world, " Lunch\n plan "), ArtifactRenameReturns)
    now = world.now()
    assert now.head.title == "Lunch plan"
    assert (now.parts, now.look, now.version) == (before.parts, before.look, 2)
    versions = run(world.library.versions(ARTIFACT))
    assert not isinstance(versions, Failure)
    newest = versions[0]
    assert newest.titled and isinstance(newest.by, ByYou)


def test_the_new_title_is_found_and_the_old_one_is_not(world: World) -> None:
    world.make(text(1, "Bread"))
    renamed(world, "Lunch outside")

    def found(words: str) -> list[str]:
        hits = run(world.library.find(words, 10, False))
        assert not isinstance(hits, Failure)
        return [hit.head.artifact_id for hit in hits]

    assert found("lunch") == [ARTIFACT]
    assert found("picnic") == []


def test_a_title_changed_meanwhile_is_not_lost(world: World) -> None:
    world.make(text(1, "Bread"))
    renamed(world, "Lunch plan")
    refused(renamed(world, "Trip", request="request-2"), "changed_since_shown")
    assert world.now().head.title == "Lunch plan"
    # The first press again, as after a kill, gets its first answer.
    assert isinstance(renamed(world, "Lunch plan"), ArtifactRenameReturns)
    assert world.now().version == 2
    # A new press that gives the same title once more is not that one.
    renamed(world, OLD, before="Lunch plan", request="request-3")
    renamed(world, "Lunch plan", request="request-4")
    assert (world.now().version, world.now().head.title) == (4, "Lunch plan")


def test_no_title_is_no_name_and_what_is_not_there_has_none(world: World) -> None:
    world.make(text(1, "Bread"))
    for title in ("", "  ", "x" * 257):
        refused(renamed(world, title), "bad_change")
    refused(renamed(world, "Lunch", artifact="a-0000000000ff"), "no_such")
    assert run(world.store.delete(ARTIFACT, YOU, "you")) is None
    refused(renamed(world, "Lunch"), "no_such")
