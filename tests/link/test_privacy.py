"""Keeping all work on this Mac through the link: the switch and the work it holds."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.link import OwnParts
from lamplighter.app.link.held_work import held_hash
from lamplighter.app.link.privacy import privacy_keep_here
from lamplighter.app.link.wire_privacy import PrivacyParts
from lamplighter.app.owner import Owner
from lamplighter.core.link import marked
from lamplighter.core.link.confirm_level import Difference
from lamplighter.core.link.levels_privacy import KEEP_HERE, keep_here_level
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import (
    HeldWork,
    JobName,
    PrivacyKeepHereParams,
    PrivacyKeepHereReturns,
)
from tests.link.settings_kit import KeptSettings, settings_parts
from tests.link.version_kit import VersionLink, asked, refused, version_link
from tests.run_history import AT, History, call
from tests.test_job_runs import SESSION as JOB_SESSION
from tests.test_job_runs import row_of as job_row

SINCE = "2026-11-25T18:00:00.000Z"
KEPT = Owner(keep_here=True, keep_here_since=SINCE)
WANTS = marked("wait 1 seconds", "model")


def link_on(
    tmp_path: Path, owner: Owner = KEPT, kept: KeptSettings | None = None
) -> VersionLink:
    settings = settings_parts(kept, owner)
    return version_link(tmp_path, settings=settings)


def read(link: VersionLink) -> PrivacyKeepHereReturns:
    found = asyncio.run(privacy_keep_here(link.context, PrivacyKeepHereParams()))
    assert isinstance(found, PrivacyKeepHereReturns), found
    return found


def held_session(session: str, parent: str | None = None) -> History:
    """A session whose one call to `wait` is held, as a run saves it."""
    history = History(session)
    if parent is not None:
        started = {
            "channel": "terminal",
            "conversation": "s",
            "parent": {"session_id": parent, "run_id": "run-0", "call_id": "c0"},
        }
        history.add("session_started", started)
    history.start()
    reply = history.step_with(call("call_a"))
    history.add(
        "outward_held",
        {
            "reply_seq": reply.seq,
            "call_index": 0,
            "call_id": "call_a",
            "tool": "wait",
            "target": "1 seconds",
        },
    )
    return history


def set_keep_here(link: VersionLink, on: bool, **given: object) -> object:
    return link.act("privacy.set_keep_here", on=on, **given)


# The page.


def test_the_switch_and_since_are_read_from_your_settings(tmp_path: Path) -> None:
    found = read(link_on(tmp_path))
    assert (found.on, found.since, found.held) == (True, SINCE, ())
    assert found.held_hash == held_hash(())
    off = read(link_on(tmp_path, Owner()))
    assert (off.on, off.since) == (False, None)


def test_a_held_call_is_listed_with_what_it_wants_and_since_when(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path)
    link.saved(held_session("sess-held").events)
    found = read(link)
    assert found.held == (HeldWork(session="sess-held", wants=WANTS, since=AT),)
    assert found.held_hash == held_hash(found.held)
    assert found.held_hash != held_hash(())


def test_a_session_that_holds_nothing_is_not_listed(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    history = History("sess-calling").start()
    history.step_with(call("call_a"))
    link.saved(history.events)
    assert read(link).held == ()


def test_a_child_s_hold_is_listed_as_its_parent_s(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    link.saved(held_session("sess-child", parent="sess-parent").events)
    assert [work.session for work in read(link).held] == ["sess-parent"]


def test_a_job_s_hold_names_the_job_and_when_it_is_given_up(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    jobs = InMemoryJobLedger()
    assert asyncio.run(jobs.record_tick((job_row(),), {}, ())) is None
    link.context = dataclasses.replace(
        link.context, own=OwnParts([PrivacyParts(jobs=jobs, alive_now=lambda: None)])
    )
    link.saved(held_session(JOB_SESSION).events)
    (work,) = read(link).held
    assert work.job == JobName(job="morning-notes", private=False, rehearsal=False)
    # Due at 07:30, given up when its 12 hours to catch up end.
    assert work.lapses_at == "2026-11-26T19:30:00.000Z"


def test_while_the_switch_is_off_nothing_is_held(tmp_path: Path) -> None:
    # A hold saved before is let go at the run's next pass.
    link = link_on(tmp_path, Owner())
    link.saved(held_session("sess-held").events)
    assert read(link).held == ()


def test_a_failed_read_of_the_jobs_is_given_back(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    jobs = InMemoryJobLedger()
    jobs.fail_next = Failure(
        kind="unavailable", effect="none", message="made-up", source="test"
    )
    link.context = dataclasses.replace(
        link.context, own=OwnParts([PrivacyParts(jobs=jobs, alive_now=lambda: None)])
    )
    link.saved(held_session("sess-held").events)
    found = asyncio.run(privacy_keep_here(link.context, PrivacyKeepHereParams()))
    assert isinstance(found, Failure)


# The switch.


def test_switching_on_is_a_press_written_and_held_at_once(tmp_path: Path) -> None:
    kept = KeptSettings()
    link = link_on(tmp_path, Owner(), kept)
    confirm, lines = asked(set_keep_here(link, True), "press")
    assert lines[0].startswith("All work stays on this Mac")
    assert set_keep_here(link, True, confirm=confirm) == {"at_pos": 0}
    (written,) = kept.written
    assert written.keep_here
    # Since the link's clock read when the act ran.
    assert written.keep_here_since == "2026-11-26T07:35:12.345Z"
    assert link.context.settings.held.get() == written
    assert read(link).on


def test_switching_off_is_strong_and_names_each_held_piece_of_work(
    tmp_path: Path,
) -> None:
    kept = KeptSettings()
    link = link_on(tmp_path, kept=kept)
    link.saved(held_session("sess-held").events)
    shown = read(link).held_hash
    confirm, lines = asked(set_keep_here(link, False, held_hash=shown), "strong")
    assert lines == [
        "Work may leave this Mac again, and what is held goes on at once: 1 piece"
        " of work. Each still meets its own rules and questions.",
        "wait 1 seconds",
    ]
    found = set_keep_here(link, False, held_hash=shown, confirm=confirm)
    assert found == {"at_pos": 0}
    assert kept.written == [Owner()]
    assert not link.context.settings.held.get().keep_here


def test_work_held_after_you_looked_refuses_switching_off(tmp_path: Path) -> None:
    kept = KeptSettings()
    link = link_on(tmp_path, kept=kept)
    shown = read(link).held_hash
    link.saved(held_session("sess-held").events)
    refused(set_keep_here(link, False, held_hash=shown), "changed_since_shown")
    assert kept.written == []


def test_switching_off_without_the_list_you_saw_is_refused(tmp_path: Path) -> None:
    kept = KeptSettings()
    link = link_on(tmp_path, kept=kept)
    refused(set_keep_here(link, False), "bad_request")
    assert kept.written == []


def test_asked_for_as_it_is_already_it_changes_nothing(tmp_path: Path) -> None:
    kept = KeptSettings()
    link = link_on(tmp_path, kept=kept)
    assert set_keep_here(link, True) == {"at_pos": 0}
    off = link_on(tmp_path / "off", Owner(), kept)
    assert set_keep_here(off, False) == {"at_pos": 0}
    assert kept.written == []


def test_a_file_that_is_not_written_leaves_the_switch_as_it_was(
    tmp_path: Path,
) -> None:
    kept = KeptSettings()
    link = link_on(tmp_path, Owner(), kept)
    confirm, _ = asked(set_keep_here(link, True), "press")
    kept.refuse = Failure(
        kind="unavailable", effect="none", message="made-up", source="test"
    )
    assert isinstance(set_keep_here(link, True, confirm=confirm), Failure)
    assert not link.context.settings.held.get().keep_here


# The levels.


def test_switching_on_is_a_press_and_off_strong() -> None:
    assert keep_here_level(Difference(KEEP_HERE, False, True), {}) == "press"
    assert keep_here_level(Difference(KEEP_HERE, True, False), {}) == "strong"
