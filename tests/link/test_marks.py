"""Each collection's mark is worked out by the function its capability registered."""

import asyncio
import dataclasses
import functools
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from lamplighter.app import config_record
from lamplighter.app.config_record import Draft
from lamplighter.app.link import LinkContext, models, settings, skills
from lamplighter.app.link.context import MarkOf
from lamplighter.app.link.marks import every_mark, marks_of
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import CollectionName
from tests.link.test_settings import settings_bench
from tests.link.version_kit import version_link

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


SETTINGS = Path("made-up/lamplighter.toml")


@pytest.fixture
def drafts_read(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Path]]:
    """Count each reading of a draft from its files, which gives a made-up problem."""
    read: list[Path] = []

    def counted(settings: Path) -> Draft | str:
        read.append(settings)
        return f"made-up problem {len(read)}"

    monkeypatch.setattr(config_record, "read_draft", counted)
    yield read


async def _draft_twice(context: LinkContext) -> str:
    first = await context.draft(SETTINGS)
    second = await context.draft(SETTINGS)
    return f"{first}; {second}"


def test_the_marks_of_one_pass_share_one_reading_of_the_draft(
    tmp_path: Path, drafts_read: list[Path]
) -> None:
    context = _context(tmp_path, {"settings": _draft_twice, "skills": _draft_twice})
    found = asyncio.run(every_mark(context))
    assert drafts_read == [SETTINGS]
    both = "made-up problem 1; made-up problem 1"
    assert found == {"settings": both, "skills": both}


def test_each_pass_reads_the_draft_again(
    tmp_path: Path, drafts_read: list[Path]
) -> None:
    # A file changed between two ticks shows in the second's marks.
    context = _context(tmp_path, {"settings": _draft_twice})
    asyncio.run(every_mark(context))
    found = asyncio.run(marks_of(context, ["settings"]))
    assert drafts_read == [SETTINGS, SETTINGS]
    assert found == {"settings": "made-up problem 2; made-up problem 2"}


def test_outside_a_pass_the_draft_is_read_at_each_call(
    tmp_path: Path, drafts_read: list[Path]
) -> None:
    # A read or an act that is not a mark sees the files as they are now.
    context = _context(tmp_path, {})
    found = asyncio.run(_draft_twice(context))
    assert found == "made-up problem 1; made-up problem 2"
    assert drafts_read == [SETTINGS, SETTINGS]


def _alone(mark: MarkOf, context: LinkContext) -> str:
    # The mark worked out outside a pass, which reads the files itself.
    async def worked_out() -> str:
        rev = await mark(context)
        assert not isinstance(rev, Failure), rev
        return rev

    return asyncio.run(worked_out())


def test_the_settings_skills_and_models_read_your_draft_once_in_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each read of the draft parses the settings file and checks your own
    # folder, so three of them made a status several times slower.
    link = version_link(tmp_path)
    stores = link.stores
    versions = functools.partial(versions_shown, stores.settings, stores.rollout)
    context = dataclasses.replace(
        link.context,
        settings=dataclasses.replace(link.context.settings, versions=versions),
        marks={**settings.MARKS, **skills.MARKS, **models.MARKS},
    )
    each_alone = {name: _alone(mark, context) for name, mark in context.marks.items()}
    read: list[Path] = []
    real_read = config_record.read_draft

    def counted(path: Path) -> Draft | str:
        read.append(path)
        return real_read(path)

    monkeypatch.setattr(config_record, "read_draft", counted)
    assert asyncio.run(every_mark(context)) == each_alone
    assert read == [stores.settings]
