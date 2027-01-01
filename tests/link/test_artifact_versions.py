"""An artifact's earlier versions in the app: the list, and putting one back."""

import dataclasses
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import get_args

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryRolloutLedger
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifact_versions import artifact_go_back, artifact_versions
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import artifact_parts
from lamplighter.ports import (
    ArtifactEdit,
    ArtifactType,
    ByYou,
    GoBack,
    ScheduledJob,
    SetLook,
    SetTitle,
    TakeBack,
    TakeOutPart,
    WritePart,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactGoBackParams,
    ArtifactGoBackReturns,
    ArtifactVersion,
    ArtifactVersionsParams,
    ArtifactVersionsReturns,
)
from tests.artifact_kit import (
    ARTIFACT,
    RUN,
    WARM,
    YOU,
    World,
    change,
    done,
    new,
    open_world,
    part_id,
    text,
)
from tests.link.test_notices import context_of
from tests.no_changes import NoChanges
from tests.saved_jobs_kit import store_of
from tests.sheet_kit import NO_EXCEL
from tests.sqlite.helpers import run
from tests.things_kit import things_with
from tests.watch_kit import NoFindings

ONE = part_id(1)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def context(world: World, *jobs: ScheduledJob) -> LinkContext:
    """Give a link on the made-up artifacts, with these jobs."""
    changes = artifact_parts.ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {},
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    things = things_with({"artifact": ArtifactReader(world.library)})
    saved = JobsParts(
        InMemoryJobLedger(),
        store_of(*jobs),
        Path("made-up"),
        None,
        InMemoryRolloutLedger(),
        NoChanges(),
        NoFindings(),
    )
    own = OwnParts([things, ArtifactParts(world.library), ChangeParts(changes), saved])
    log = SqliteEventLog(world.connection, {}, 200_000)
    return dataclasses.replace(context_of(log), own=own)


def write(world: World, words: str) -> WritePart:
    """Give the edit that writes the first part again, as it is now."""
    return WritePart(ONE, world.now().version, {"md": words}, words)


def model_saves(
    world: World, *edits: ArtifactEdit, line: str = "", outside: bool = False
) -> None:
    world.changes += 1
    asked = change(*edits, change_id=f"model-{world.changes}")
    asked = dataclasses.replace(
        asked, by=RUN, asker="lamplighter", line=line, outside=outside
    )
    done(run(world.store.save(asked)))


def listed(world: World, artifact: str = ARTIFACT) -> tuple[ArtifactVersion, ...]:
    params = ArtifactVersionsParams(artifact=artifact)
    found = run(artifact_versions(context(world), params))
    assert isinstance(found, ArtifactVersionsReturns), found
    return found.versions


def go_back(world: World, to: int, version: int, request: str = "request-1") -> object:
    """Give what one press answers, its change made as the act runner makes it."""
    params = ArtifactGoBackParams(
        artifact=ARTIFACT, to=to, version=version, request_id=request
    )
    plan = run(artifact_go_back(context(world), params, "Lamplighter"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


# --- the list


def test_the_list_says_who_did_what_and_when(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    first = world.now().head.changed_at
    model_saves(world, write(world, "Rolls"), line="Rolls")
    model_saves(world, SetLook(2, WARM))
    model_saves(world, SetTitle("Picnic plan", "Lunch plan"))
    model_saves(world, TakeOutPart(part_id(2), 4))
    world.saved(GoBack(1, 5))
    world.saved(TakeBack(6, 6))
    assert [(v.version, v.by, v.work) for v in listed(world)] == [
        (7, "you", "undid"),
        (6, "you", "went_back"),
        (5, "lamplighter", "changed"),
        (4, "lamplighter", "title"),
        (3, "lamplighter", "look"),
        (2, "lamplighter", "changed"),
        (1, "you", "made"),
    ]
    went_back, changed = listed(world)[1], listed(world)[5]
    assert went_back.went_back_to == first
    assert changed.line is not None
    assert (changed.line.text, changed.line.source) == ("Rolls", "model")
    assert [v.version for v in listed(world) if v.line is None] == [7, 6, 5, 4, 3, 1]


def test_what_is_taken_out_is_told_before_a_new_title_or_look(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"), text(3, "Wine"))
    title = SetTitle("Picnic plan", "Lunch plan")
    model_saves(world, TakeOutPart(part_id(2), 1), title)
    model_saves(world, TakeOutPart(part_id(3), 2), SetLook(1, WARM))
    assert [v.work for v in listed(world)] == ["changed", "changed", "made"]


def test_going_back_to_one_the_list_leaves_out_still_tells_its_time(
    world: World,
) -> None:
    world.make(text(1, "Bread"))
    for words in ("Rolls", "Buns", "Cake"):
        world.clock.wall += timedelta(minutes=1)
        world.saved(write(world, words))
    world.saved(GoBack(2, 4))
    assert [v.version for v in listed(world)] == [5, 4, 1]
    assert listed(world)[0].went_back_to == "2026-11-26T07:36:12.345Z"


def test_a_line_is_marked_as_from_outside_when_the_artifact_holds_some(
    world: World,
) -> None:
    world.make(text(1, "Bread"))
    model_saves(world, write(world, "Rolls"), line="Ro\u200blls", outside=True)
    line = listed(world)[0].line
    assert line is not None and line.source == "outside" and len(line.unseen) == 1


def test_one_that_is_deleted_or_never_was_has_no_list(world: World) -> None:
    world.make(text(1, "Bread"))
    assert run(world.store.delete(ARTIFACT, YOU, "you")) is None
    for artifact in (ARTIFACT, "a-0000000000ff", "nothing"):
        found = run(
            artifact_versions(context(world), ArtifactVersionsParams(artifact=artifact))
        )
        assert isinstance(found, Refusal) and found.reason == "no_such"
    back = go_back(world, 1, 1)
    assert isinstance(back, Refusal) and back.reason == "no_such"


# --- going back


@pytest.mark.parametrize("kind", get_args(ArtifactType.__value__))
def test_going_back_puts_that_version_back_exactly_as_a_new_one(
    world: World, kind: ArtifactType
) -> None:
    made = dataclasses.replace(new(text(1, "Bread"), text(2, "Cheese")), type=kind)
    done(run(world.store.make(made)))
    first = world.now()
    model_saves(world, write(world, "Rolls"), SetLook(1, WARM))
    model_saves(world, TakeOutPart(part_id(2), 2), SetTitle("Picnic plan", "Lunch"))
    before = [world.at(number) for number in (1, 2, 3)]
    found = go_back(world, 1, 3)
    assert isinstance(found, ArtifactGoBackReturns) and found.version == 4
    now = world.now()
    assert now.look == first.look
    assert [(p.part_id, p.body) for p in now.parts] == [
        (p.part_id, p.body) for p in first.parts
    ]
    # The title is no part of a version, and every version is still there.
    assert now.head.title == "Lunch"
    assert [world.at(number).parts for number in (1, 2, 3)] == [
        each.parts for each in before
    ]
    versions = run(world.library.versions(ARTIFACT))
    assert isinstance(versions, tuple) and versions[0].by == ByYou("Lamplighter")


def test_a_press_sent_twice_goes_back_once(world: World) -> None:
    # The second comes after a kill between the save and the act's own note.
    world.make(text(1, "Bread"))
    world.saved(write(world, "Rolls"))
    first = go_back(world, 1, 2)
    assert isinstance(first, ArtifactGoBackReturns) and first.version == 3
    world.saved(write(world, "Buns"))
    assert go_back(world, 1, 2) == first
    assert world.now().version == 4


def test_what_changed_since_the_list_was_shown_is_not_lost(world: World) -> None:
    world.make(text(1, "Bread"))
    world.saved(write(world, "Rolls"))
    model_saves(world, write(world, "Buns"))
    clash = go_back(world, 1, 2)
    assert isinstance(clash, Refusal) and clash.reason == "changed_since_shown"
    assert world.now().version == 3


def test_going_back_to_what_it_already_is_adds_no_version(world: World) -> None:
    world.make(text(1, "Bread"))
    found = go_back(world, 1, 1)
    assert isinstance(found, ArtifactGoBackReturns) and found.version == 1
    assert len(listed(world)) == 1


@pytest.mark.parametrize("never", [0, -1, 3])
def test_a_version_never_made_is_refused(world: World, never: int) -> None:
    world.make(text(1, "Bread"))
    found = go_back(world, never, 1)
    assert isinstance(found, Refusal) and found.reason == "no_such"
