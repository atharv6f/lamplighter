"""The link's attention list, with the jobs it reads from the store."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryRolloutLedger
from lamplighter.app.link import Feed, JobsParts, LinkContext, OwnParts, SignalHub
from lamplighter.app.link.run_attention import runs_to_look_at
from lamplighter.core.link import Outside
from lamplighter.ports import Event, Failure, Until
from lamplighter.ports.owner_records import JobName, Status
from tests.job_life_kit import VENUE, JobLife, asks, ends, says
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.no_changes import NoChanges
from tests.schedule_kit import NO_REPOS
from tests.watch_kit import NoFindings

UNTIL = "The venue is booked."


async def _no_status() -> Status | Failure:
    raise AssertionError("the attention list reads no status")


async def _of_the_job(session_id: str, own: Sequence[Event]) -> Outside:
    del session_id, own
    return Outside(job=JobName(job="venue", kept_here=False, rehearsal=False))


def link_context(life: JobLife, folder: Path) -> LinkContext:
    log, hub = life.loop.log, SignalHub()
    feed = Feed(dataclasses.replace(quiet_feed(log).parts, outside=_of_the_job), 0)
    jobs = JobsParts(
        life.loop.jobs,
        life.saved,
        folder,
        NO_REPOS,
        InMemoryRolloutLedger(),
        NoChanges(),
        NoFindings(),
    )
    return LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(200_000),
        feed=feed,
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log)),
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([jobs]),
    )


def _kinds(life: JobLife, folder: Path) -> list[str]:
    found = asyncio.run(runs_to_look_at(link_context(life, folder)))
    assert not isinstance(found, Failure), found
    return sorted(entry.kind for entry in found)


def test_what_a_job_asks_and_says_is_over_is_listed_for_a_job_you_have(
    tmp_path: Path,
) -> None:
    life = JobLife(dataclasses.replace(VENUE, until=Until(words=UNTIL)))
    asked = asks("Is the 9th fine?", "Yes", "No")
    life.run(ends("One", question=asked, over=True), says("I wrote to a venue."))
    assert _kinds(life, tmp_path) == ["choice", "job_over"]
    life.change(kept_on=UNTIL)
    assert _kinds(life, tmp_path) == ["choice"]


def test_a_job_s_question_hides_what_is_yours_to_do_only_while_it_is_open(
    tmp_path: Path,
) -> None:
    life = JobLife()
    asked = asks("Is the 9th fine?", "Yes", "No")
    yours = {"user_must": "Pay the deposit", "otherwise": "The room goes"}
    life.run(ends("One", question=asked, **yours), says("I wrote to a venue."))
    assert _kinds(life, tmp_path) == ["choice"]
    # The next run asks something else, so the first one's question is gone.
    other = asks("Is the 16th fine?", "Yes", "No")
    life.run(ends("Two", question=other), says("I wrote to another."))
    assert _kinds(life, tmp_path) == ["choice", "yours_to_do"]
