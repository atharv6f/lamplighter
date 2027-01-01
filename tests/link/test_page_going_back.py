"""Going back in a page, or in a sheet a job keeps: the layout goes, the rows stay."""

import dataclasses
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_versions import artifact_go_back, artifact_versions
from lamplighter.ports import (
    ArtifactEdit,
    JsonObject,
    JsonValue,
    ScheduledJob,
    ShapePart,
    TakeOutPart,
    WriteCells,
    WritePart,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactGoBackParams,
    ArtifactGoBackReturns,
    ArtifactVersionsParams,
    ArtifactVersionsReturns,
)
from tests.artifact_kit import ARTIFACT, YOU, World, change, done, open_world
from tests.job_life_kit import VENUE
from tests.link.test_artifact_versions import context
from tests.page_kit import LOG, PAGE_PART, SHEET_ID, make_page, make_sheet
from tests.sqlite.helpers import run

KEEPS_PAGE = dataclasses.replace(VENUE, keeps=ARTIFACT)
KEEPS_SHEET = dataclasses.replace(VENUE, keeps=SHEET_ID)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    make_sheet(opened.store)
    make_page(opened.store, opened.library)
    yield opened
    opened.connection.close()


def save(world: World, artifact_id: str, *edits: ArtifactEdit) -> None:
    """Save edits of an artifact a minute after the last ones."""
    world.clock.wall += timedelta(minutes=20)
    world.changes += 1
    made = change(*edits, change_id=f"change-{world.changes}")
    done(run(world.store.save(dataclasses.replace(made, artifact_id=artifact_id))))


def the_part(world: World, kind: str, name: str | None = None) -> str:
    """Give the id of the sheet's first part of a kind, with this name if given."""
    parts = world.now(SHEET_ID).parts
    return next(p.part_id for p in parts if p.kind == kind and name in (None, p.name))


def lift(world: World, weight: float) -> None:
    """Write a weight into the first row."""
    cells: dict[str, JsonValue] = {the_part(world, "column", "Weight"): weight}
    row = WriteCells(the_part(world, "row"), world.now(SHEET_ID).version, cells)
    save(world, SHEET_ID, row)


def rename_column(world: World, old: str, new: str) -> None:
    now = world.now(SHEET_ID)
    column = next(p for p in now.parts if p.kind == "column" and p.name == old)
    save(world, SHEET_ID, ShapePart(column.part_id, now.version, new, column.settings))


def write_page(world: World, html: str) -> None:
    page = world.now()
    save(world, ARTIFACT, WritePart(PAGE_PART, page.version, {"html": html}, "Log"))


def columns(world: World) -> list[str]:
    return [p.name for p in world.now(SHEET_ID).parts if p.kind == "column"]


def weight(world: World) -> object:
    now = world.now(SHEET_ID)
    row: JsonObject = next(p.body for p in now.parts if p.kind == "row")
    column = next(p for p in now.parts if p.kind == "column" and "eight" in p.name)
    return row[column.part_id]


def back(
    world: World, artifact: str, to: int, version: int, *jobs: ScheduledJob
) -> object:
    """Give what one press answers, its change made as the act runner makes it."""
    params = ArtifactGoBackParams(
        artifact=artifact, to=to, version=version, request_id="request-1"
    )
    plan = run(artifact_go_back(context(world, *jobs), params, "Lamplighter"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def listed(world: World, artifact: str, *jobs: ScheduledJob) -> tuple[bool, list[int]]:
    """Give whether the rows stay, and the versions that are told."""
    params = ArtifactVersionsParams(artifact=artifact)
    found = run(artifact_versions(context(world, *jobs), params))
    assert isinstance(found, ArtifactVersionsReturns), found
    return found.rows_stay, [each.version for each in found.versions]


def test_a_page_goes_back_and_its_rows_stay(world: World) -> None:
    write_page(world, LOG.replace("teal", "navy"))
    lift(world, 70)
    assert listed(world, ARTIFACT) == (True, [2, 1])
    assert isinstance(back(world, ARTIFACT, 1, 2), ArtifactGoBackReturns)
    assert world.now().parts[0].body == {"html": LOG}
    assert (weight(world), world.now(SHEET_ID).version) == (70, 2)


def test_a_column_that_version_asks_for_comes_back_under_its_name(
    world: World,
) -> None:
    rename_column(world, "Weight", "Weight in kilos")
    write_page(world, LOG.replace("teal", "navy"))
    lift_to = {the_part(world, "column", "Weight in kilos"): 72}
    row = the_part(world, "row")
    save(world, SHEET_ID, WriteCells(row, world.now(SHEET_ID).version, lift_to))
    found = back(world, ARTIFACT, 1, 2)
    assert isinstance(found, ArtifactGoBackReturns) and found.version == 3
    assert "Weight" in columns(world) and "Weight in kilos" not in columns(world)
    assert weight(world) == 72
    # The same press again, after a kill before its note, does nothing more.
    assert back(world, ARTIFACT, 1, 2) == found
    assert world.now(SHEET_ID).version == 4


def test_a_page_changed_since_leaves_its_sheet_alone(world: World) -> None:
    rename_column(world, "Weight", "Weight in kilos")
    write_page(world, LOG.replace("teal", "navy"))
    write_page(world, LOG.replace("teal", "black"))
    found = back(world, ARTIFACT, 1, 2)
    assert isinstance(found, Refusal) and found.reason == "changed_since_shown"
    assert world.now(SHEET_ID).version == 2


@pytest.mark.parametrize("job", [KEEPS_PAGE, KEEPS_SHEET])
def test_a_sheet_a_job_keeps_goes_back_in_its_layout_only(
    world: World, job: ScheduledJob
) -> None:
    rename_column(world, "Weight", "Weight in kilos")
    cells: dict[str, JsonValue] = {the_part(world, "column", "Weight in kilos"): 70}
    row = the_part(world, "row")
    save(world, SHEET_ID, WriteCells(row, 2, cells))
    save(
        world,
        SHEET_ID,
        WriteCells(row, 3, {**cells, the_part(world, "column"): "2026-01-11"}),
    )
    version = world.now(SHEET_ID).version
    # The versions that changed only rows are left out, but for the newest.
    assert listed(world, SHEET_ID, job) == (True, [version, 2, 1])
    found = back(world, SHEET_ID, 1, version, job)
    assert isinstance(found, ArtifactGoBackReturns)
    assert "Weight" in columns(world)
    assert weight(world) == 70


def test_a_sheet_no_job_keeps_goes_back_whole(world: World) -> None:
    lift(world, 70)
    stays, _ = listed(world, SHEET_ID, VENUE)
    assert stays is False
    back(world, SHEET_ID, 1, 2, VENUE)
    assert weight(world) == 60


def test_a_page_whose_sheet_is_deleted_still_goes_back(world: World) -> None:
    write_page(world, LOG.replace("teal", "navy"))
    assert run(world.store.delete(SHEET_ID, YOU, "you")) is None
    assert isinstance(back(world, ARTIFACT, 1, 2), ArtifactGoBackReturns)


def test_a_column_taken_out_comes_back_for_the_page(world: World) -> None:
    column = the_part(world, "column", "Weight")
    save(world, SHEET_ID, TakeOutPart(column, 1))
    write_page(world, LOG.replace("teal", "navy"))
    assert isinstance(back(world, ARTIFACT, 1, 2), ArtifactGoBackReturns)
    assert "Weight" in columns(world)
