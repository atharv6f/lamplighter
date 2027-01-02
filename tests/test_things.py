"""Tests of the gate every read of a saved thing by its name passes."""

import asyncio

import pytest

from lamplighter.core import Deleted, Reader, Thing, Things
from lamplighter.core.things import UNREADABLE
from lamplighter.ports import Asker, Failure, ThingName, may_know, run_asker
from tests.things_kit import things_with

NAME = ThingName("job", "morning-bills")
SHARED = Thing(NAME, "morning-bills", kept_here=False, outside=True, version="1")
PRIVATE = Thing(NAME, "morning-bills", kept_here=True, outside=False, version="1")
BROKEN = Failure("fatal", "none", "morning-bills can't be read.", "JobStore")

type Found = Thing | Deleted | None | Failure


def looked(found: Found, asker: Asker) -> Found:
    async def read(name: ThingName) -> Found:
        assert name == NAME
        return found

    return asyncio.run(things_with({"job": read}).look(NAME, asker))


@pytest.mark.parametrize("asker", ["you", "kept_run", "run"])
def test_what_is_not_kept_is_told_to_all(asker: Asker) -> None:
    gone = Deleted(NAME, kept_here=False)
    assert [looked(found, asker) for found in (SHARED, gone, None)] == [
        SHARED,
        gone,
        None,
    ]


@pytest.mark.parametrize("found", [PRIVATE, Deleted(NAME, kept_here=True)])
def test_a_kept_thing_reads_to_an_ordinary_run_as_never_there(found: Found) -> None:
    assert looked(found, "run") is None
    assert looked(found, "kept_run") == found
    assert looked(found, "you") == found


def test_a_run_is_not_told_why_a_thing_cannot_be_read() -> None:
    assert looked(BROKEN, "you") == BROKEN
    assert looked(BROKEN, "run") == UNREADABLE
    assert looked(BROKEN, "kept_run") == UNREADABLE


def test_only_a_run_that_is_not_kept_is_kept_from_a_kept_thing() -> None:
    askers: tuple[Asker, ...] = ("you", run_asker(True), run_asker(False))
    assert [may_know(asker, True) for asker in askers] == [True, True, False]
    assert all(may_know(asker, False) for asker in askers)


def test_a_look_up_with_a_kind_left_out_is_never_made() -> None:
    readers: dict[str, Reader] = {}
    with pytest.raises(
        ValueError, match="account, artifact, chat, comment, fact, folder, job, skill"
    ):
        Things(readers)  # type: ignore[arg-type]
