"""Each collection's mark is worked out by the function its capability registered."""

import asyncio
import dataclasses
from collections.abc import Mapping
from pathlib import Path

from lamplighter.app.link import LinkContext
from lamplighter.app.link.context import MarkOf
from lamplighter.app.link.marks import every_mark, marks_of
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import CollectionName
from tests.link.test_settings import settings_bench

FAILED = Failure(kind="unavailable", effect="none", message="made up", source="test")


def _context(tmp_path: Path, marks: Mapping[CollectionName, MarkOf]) -> LinkContext:
    return dataclasses.replace(
        settings_bench(tmp_path / "acts.db").context, marks=marks
    )


async def _jobs(context: LinkContext) -> str:
    del context
    return "jobs-1"


async def _memory(context: LinkContext) -> str:
    del context
    return "memory-1"


async def _broken(context: LinkContext) -> Failure:
    del context
    return FAILED


def test_only_collections_with_a_mark_are_given_in_the_order_asked(
    tmp_path: Path,
) -> None:
    context = _context(tmp_path, {"jobs": _jobs, "memory": _memory})
    found = asyncio.run(marks_of(context, ["memory", "skills", "jobs"]))
    assert not isinstance(found, Failure), found
    assert list(found.items()) == [("memory", "memory-1"), ("jobs", "jobs-1")]
    assert asyncio.run(every_mark(context)) == {"jobs": "jobs-1", "memory": "memory-1"}


def test_a_mark_whose_store_failed_gives_the_failure(tmp_path: Path) -> None:
    context = _context(tmp_path, {"jobs": _jobs, "memory": _broken})
    assert asyncio.run(every_mark(context)) == FAILED


def test_with_no_mark_registered_none_is_given(tmp_path: Path) -> None:
    assert asyncio.run(every_mark(_context(tmp_path, {}))) == {}
