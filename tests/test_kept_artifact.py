"""Which artifact a job can keep up to date, and when a run may choose it."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.core.kept_artifact import (
    NO_ROWS,
    NO_SUCH,
    NOT_THAT_TYPE,
    Kept,
    keep_from_now,
    kept_artifact,
    page_to_keep,
)
from lamplighter.ports import ArtifactHead, ScheduledJob
from tests.artifact_kit import ARTIFACT, YOU, World, done, new, open_world, text
from tests.job_life_kit import VENUE
from tests.page_kit import SHEET_ID, add_a_tab, make_page, make_sheet
from tests.saved_jobs_kit import store_of
from tests.sqlite.helpers import run

NOW = "2026-12-01T09:00:00.000Z"


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def problem(
    world: World, artifact_id: str = ARTIFACT, kept_here: bool = False
) -> object:
    """Say why a job can't keep the artifact, or None when it can."""
    found = run(page_to_keep(world.library, artifact_id, kept_here))
    return None if isinstance(found, ArtifactHead) else found


def test_a_page_is_kept_with_its_sheet_and_a_sheet_by_itself(world: World) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library)
    page = run(kept_artifact(world.library, ARTIFACT, kept_here=False))
    assert isinstance(page, Kept)
    assert (page.artifact.artifact_id, page.sheet.artifact_id) == (ARTIFACT, SHEET_ID)
    assert page.holds(ARTIFACT) and page.holds(SHEET_ID)
    assert not page.holds("a-0000000000ff")
    sheet = run(kept_artifact(world.library, SHEET_ID, kept_here=False))
    assert isinstance(sheet, Kept) and sheet.artifact == sheet.sheet


def test_a_page_without_rows_and_other_types_are_not_kept(world: World) -> None:
    make_page(world.store, world.library, "<h1>This week</h1>")
    assert problem(world) == NO_ROWS.format(id=ARTIFACT)
    other = "a-0000000000cc"
    done(run(world.store.make(new(text(1, "Hm."), artifact_id=other))))
    assert problem(world, other) == NOT_THAT_TYPE.format(id=other, type="document")


def test_a_sheet_in_a_tab_is_kept_with_what_it_is_in(world: World) -> None:
    done(run(world.store.make(new(text(1, "My plan")))))
    add_a_tab(world, ARTIFACT, "sheet")
    kept = run(kept_artifact(world.library, ARTIFACT, kept_here=False))
    assert isinstance(kept, Kept) and kept.sheet.artifact_id == ARTIFACT


def test_a_page_goes_on_with_the_sheet_it_names_beside_a_tab_of_its_own(
    world: World,
) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library)
    add_a_tab(world, ARTIFACT, "sheet")
    kept = run(kept_artifact(world.library, ARTIFACT, kept_here=False))
    assert isinstance(kept, Kept) and kept.sheet.artifact_id == SHEET_ID


def test_a_page_whose_sheet_is_gone_is_not_kept(world: World) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library)
    assert problem(world) is None
    assert run(world.store.delete(SHEET_ID, YOU, "you")) is None
    assert problem(world) == NO_ROWS.format(id=ARTIFACT)


def test_what_a_job_may_not_know_of_is_as_if_it_never_was(world: World) -> None:
    make_sheet(world.store, asker="kept_run")
    assert problem(world, SHEET_ID) == NO_SUCH.format(id=SHEET_ID)
    assert problem(world, SHEET_ID, kept_here=True) is None
    assert run(world.store.delete(SHEET_ID, YOU, "you")) is None
    for artifact_id in (SHEET_ID, "a-0000000000ff"):
        assert problem(world, artifact_id, kept_here=True) == NO_SUCH.format(
            id=artifact_id
        )


def kept_by(*jobs: ScheduledJob) -> tuple[object, list[str | None]]:
    """Let a run that started on the made-up job keep a page, with these saved."""
    saved = store_of(*jobs)
    kept = run(keep_from_now(saved, VENUE, ARTIFACT, NOW))
    every = run(saved.all())
    assert isinstance(every, tuple | list)
    return kept, [each.job.keeps for each in every]


def test_a_run_s_page_is_saved_on_the_job_as_it_started() -> None:
    assert kept_by(VENUE) == (True, [ARTIFACT])


def test_a_job_you_changed_meanwhile_stays_as_you_set_it() -> None:
    changed = replace(VENUE, name="Another venue")
    assert kept_by(changed) == (False, [None])
    assert kept_by() == (False, [])
