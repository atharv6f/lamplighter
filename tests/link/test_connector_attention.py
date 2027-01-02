"""The connectors' attention entries: a server held back, a sign-in ending."""

import os
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.link.connector_attention import (
    connectors_held_back,
    sign_ins_needed,
)
from lamplighter.app.link.context import OwnParts
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core.event_types import SIGN_IN_AWAITED
from lamplighter.ports import JsonObject, utc_text
from lamplighter.ports.owner_records import AttentionEntry, HeldUp, JobName
from tests.fake_clock import START
from tests.job_tools_kit import JobsBench
from tests.link.act_kit import run
from tests.link.feeds import quiet_feed, save_made
from tests.link.made_events import Log
from tests.link.test_connectors import Bench, made_bench, restarted
from tests.no_changes import NoChanges
from tests.saved_jobs_kit import NoJobs
from tests.schedule_kit import NO_REPOS
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE
from tests.watch_kit import NoFindings


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    found = made_bench(tmp_path)
    found.approve()
    return found


def _held(bench: Bench) -> list[AttentionEntry]:
    found = run(connectors_held_back(bench.link.context))
    assert isinstance(found, tuple)
    return list(found)


def _ending(bench: Bench) -> list[AttentionEntry]:
    found = run(sign_ins_needed(bench.link.context))
    assert isinstance(found, tuple)
    return list(found)


def _touched(path: Path, days: int) -> None:
    moment = (START - timedelta(days=days)).timestamp()
    os.utime(path, (moment, moment))


def test_a_server_held_back_needs_you_since_its_newest_file(bench: Bench) -> None:
    # Ready, and then needing a sign-in, is not held back.
    assert _held(bench) == []
    bench.broker.ends["notes"] = START
    bench.parts.sign_ins.forget("notes")
    assert [each.state for each in bench.listed()] == ["sign_in_needed"]
    assert _held(bench) == []
    bench.review.write(HTTP_FILE + "\n# A line added.\n")
    own = mapping_path(str(bench.review.own), "notes")
    _touched(own, 2)
    _touched(copy_path(str(bench.review.store), "notes"), 5)
    [entry] = _held(bench)
    assert (entry.id, entry.kind, entry.connector) == (
        "connector_held_back:notes",
        "connector_held_back",
        "notes",
    )
    assert entry.since == utc_text(START - timedelta(days=2))
    assert entry.line.text.startswith("Notes is held back")
    assert entry.account == "Notes"


def test_a_server_that_changed_a_tool_needs_you_since_it_was_read(
    bench: Bench,
) -> None:
    _touched(copy_path(str(bench.review.store), "notes"), 5)
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    # Nothing has read the server yet, so nothing is known to have changed.
    assert _held(bench) == []
    bench.got()
    [entry] = _held(bench)
    assert entry.since == utc_text(START)
    # A restart neither forgets it nor makes it newer.
    assert _held(restarted(bench)) == [entry]


@pytest.mark.parametrize(
    ("days", "said"),
    [(3, "ends at 2026-11-29T07:35:12.345Z"), (-1, "has ended")],
    ids=["within a week", "ended"],
)
def test_a_sign_in_ending_within_a_week_needs_you(
    bench: Bench, days: int, said: str
) -> None:
    end = START + timedelta(days=days)
    bench.broker.ends["notes"] = end
    [entry] = _ending(bench)
    assert (entry.id, entry.kind, entry.connector) == (
        "sign_in_ending:notes",
        "sign_in_ending",
        "notes",
    )
    assert entry.since == utc_text(end - timedelta(days=7))
    assert entry.due == utc_text(end)
    assert entry.line.text == f"The sign-in of Notes {said}. Sign in again at the Mac."


def test_a_sign_in_ending_later_than_a_week_needs_nothing(bench: Bench) -> None:
    bench.broker.ends["notes"] = START + timedelta(days=7, seconds=1)
    assert _ending(bench) == []


def _chat_waits(bench: Bench, session: str, *accounts: str) -> str:
    """Save a chat whose run waits for the accounts' sign-ins, and give since when."""
    log = bench.link.context.log
    before = run(log.head())
    assert isinstance(before, int)
    made = Log(pos=before, session=session)
    wait: JsonObject = {"servers": list(accounts)}
    events = (made.started(), made.run(), made.in_run(SIGN_IN_AWAITED, wait))
    run(save_made(log, *events))
    # The feed as it is once it has read them.
    feed = quiet_feed(log, before + len(events))
    bench.link = replace(bench.link, context=replace(bench.link.context, feed=feed))
    return events[-1].at


def test_all_that_waits_for_one_sign_in_is_one_entry_since_the_first(
    bench: Bench, tmp_path: Path
) -> None:
    # The sign-in's own end is not near: the server refused it before.
    assert _ending(bench) == []
    first = _chat_waits(bench, "sess-1", "notes")
    # An account that is not one of yours any more has no entry.
    second = _chat_waits(bench, "sess-2", "mail", "notes")
    (tmp_path / "jobs").mkdir()
    jobs = JobsBench(tmp_path / "jobs")
    due = jobs.row("morning-mail", 23)
    jobs.ended(due, "waiting", "sign_in_needed:notes")
    jobs.row("tide-watch", 23)
    parts = JobsParts(
        jobs.ledger,
        NoJobs(),
        tmp_path,
        NO_REPOS,
        InMemoryRolloutLedger(),
        NoChanges(),
        NoFindings(),
    )
    own = OwnParts([bench.parts, parts])
    bench.link = replace(bench.link, context=replace(bench.link.context, own=own))
    [entry] = _ending(bench)
    job = JobName(job="morning-mail", kept_here=False, rehearsal=False)
    assert entry.holds_up == (
        HeldUp(job=job, since=due.due_at),
        HeldUp(session="sess-1", since=first),
        HeldUp(session="sess-2", since=second),
    )
    assert (entry.id, entry.connector) == ("sign_in_ending:notes", "notes")
    assert (entry.since, entry.due) == (due.due_at, None)
    assert entry.line.text == (
        "The sign-in of Notes has ended, and work waits for a new one."
    )


def test_a_sign_in_that_holds_work_up_has_one_entry_when_it_has_ended_too(
    bench: Bench,
) -> None:
    bench.broker.ends["notes"] = START - timedelta(days=1)
    [before] = _ending(bench)
    assert before.holds_up is None
    since = _chat_waits(bench, "sess-1", "notes")
    [entry] = _ending(bench)
    # Its id is the same, but it is since the wait, so one put off is back.
    assert (entry.id, entry.since) == (before.id, since)
    assert entry.holds_up == (HeldUp(session="sess-1", since=since),)
