"""The promises about the look-ups kept with a sheet: with the save, and the newest."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.ports import (
    Failure,
    FilledColumn,
    JsonObject,
    JsonValue,
    SavedLookUp,
    SavedVersion,
)
from tests.artifact_kit import (
    ARTIFACT,
    YOU,
    World,
    change,
    done,
    new,
    open_world,
    part_id,
    refusal,
    text,
)
from tests.sqlite.helpers import run

WEEK_ONE = SavedLookUp(
    table=part_id(1),
    tool="gym__list_sessions",
    arguments={"week": 1, "who": ["Sam", None]},
    rows_at="sessions",
    columns=(FilledColumn(part_id(2), "start.dateTime"),),
    takes_out_rest=True,
    session_id="s-monday",
    looked_at="2026-01-05T07:00:00Z",
)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    done(run(opened.store.make(new(text(1, "Rows.")))))
    yield opened
    opened.connection.close()


def keep(
    world: World, *look_ups: SavedLookUp, change_id: str = ""
) -> SavedVersion | Failure:
    """Save a change with no edits and these look-ups."""
    world.changes += 1
    made = change(change_id=change_id or f"look-up-{world.changes}")
    return run(world.store.save(dataclasses.replace(made, look_ups=look_ups)))


def kept(world: World, artifact_id: str = ARTIFACT) -> tuple[SavedLookUp, ...]:
    found = run(world.library.look_ups(artifact_id))
    assert isinstance(found, tuple), found
    return found


def asking(**arguments: JsonValue) -> SavedLookUp:
    return dataclasses.replace(WEEK_ONE, arguments=arguments)


def test_a_look_up_is_given_back_as_it_was(world: World) -> None:
    assert kept(world) == () == kept(world, "a-00000000000f")
    saved = done(keep(world, WEEK_ONE))
    assert saved.version == 1, "a look-up alone makes no version"
    assert kept(world) == (WEEK_ONE,)


def test_the_same_call_for_the_same_table_takes_the_place_of_the_last(
    world: World,
) -> None:
    two = asking(week=2)
    done(keep(world, WEEK_ONE))
    done(keep(world, two))
    later = dataclasses.replace(WEEK_ONE, looked_at="2026-01-05T07:05:00Z")
    done(keep(world, later))
    assert kept(world) == (two, later)
    other_table = dataclasses.replace(later, table=part_id(9))
    done(keep(world, other_table))
    assert kept(world) == (two, later, other_table)


def test_another_runs_take_the_place_of_all(world: World) -> None:
    done(keep(world, WEEK_ONE, asking(week=2)))
    tuesday = dataclasses.replace(asking(week=3), session_id="s-tuesday")
    done(keep(world, tuesday))
    assert kept(world) == (tuesday,)


def test_a_change_with_none_leaves_them(world: World) -> None:
    done(keep(world, WEEK_ONE))
    done(run(world.store.save(change(text(2, "More.")))))
    assert kept(world) == (WEEK_ONE,)


def test_a_save_that_is_refused_keeps_none(world: World) -> None:
    done(keep(world, WEEK_ONE))
    wrong = dataclasses.replace(change(text(1, "Again.")), look_ups=(asking(week=2),))
    assert refusal(run(world.store.save(wrong)))[1] == "part_id_used"
    assert kept(world) == (WEEK_ONE,)


def test_the_same_change_with_another_look_up_is_another_change(world: World) -> None:
    done(keep(world, WEEK_ONE, change_id="once"))
    done(keep(world, WEEK_ONE, change_id="once"))
    again = keep(world, asking(week=2), change_id="once")
    assert refusal(again)[1] == "same_change"
    assert kept(world) == (WEEK_ONE,)


def test_they_go_when_the_artifact_is_emptied(world: World) -> None:
    done(keep(world, WEEK_ONE))
    assert run(world.store.delete(ARTIFACT, YOU, "you")) is None
    assert kept(world) == (WEEK_ONE,)
    assert run(world.store.empty(ARTIFACT, YOU)) is None
    assert kept(world) == ()


def test_too_many_or_too_deep_is_refused(world: World) -> None:
    deep: JsonObject = {}
    for _ in range(40):
        deep = {"in": deep}
    assert refusal(keep(world, asking(**deep)))[0] == "invalid_input"
    many = [asking(week=week) for week in range(21)]
    assert refusal(keep(world, *many))[0] == "invalid_input"
    assert refusal(keep(world, asking(text="a" * 300_000)))[0] == "too_large"
    assert kept(world) == ()
