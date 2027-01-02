"""Nothing of a check's look reaches you but what it found. Each way out is here."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteSessionSearch
from lamplighter.app.link.by_hand_rows import run_by_hand
from lamplighter.app.link.folding import built_fold, fold_batch
from lamplighter.app.link.job_day import activity_board, job_day
from lamplighter.app.link.job_runs import job_runs
from lamplighter.app.link.saved_job import A_CHECK
from lamplighter.app.link.search_kinds import Words, found_jobs
from lamplighter.app.service_status import working_in
from lamplighter.core import refusal_notice
from lamplighter.core.harness_texts import look_never_asks
from lamplighter.core.job_runs import NO_CONFIG_REASON, NO_CONFIG_WHY, job_inbound
from lamplighter.core.link import Outside, is_waiting, outside_of, run_entries
from lamplighter.core.policy import LOOK_NEVER_ASKS
from lamplighter.ports import Event, Failure, InboxEntry, JobPut, OccurrenceRow
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from tests.check_chat_kit import CheckChat, run, says
from tests.check_life_kit import DONE, READ, CheckLife, ends_look, looks
from tests.link.jobs_bench import NOTES, JobsBench, claimed
from tests.memory_kit import YOU
from tests.owner_link.samples import sample_record
from tests.sqlite.helpers import AT
from tests.watch_kit import PAGE, check_job

DAY = "2026-11-26"
CHECK = check_job(PAGE)


@pytest.fixture
def life(tmp_path: Path) -> CheckLife:
    return CheckLife(tmp_path)


def failed_look(life: CheckLife) -> OccurrenceRow:
    life.mail_came("m1")
    return life.look(says("The word is marmalade."), says("I looked."))


async def outside(session_id: str, own: Sequence[Event]) -> Outside:
    del session_id
    return outside_of(own, "terminal")


def test_its_session_is_on_no_list_and_no_page(life: CheckLife) -> None:
    row = failed_look(life)
    fold = run(built_fold(life.log, outside, row.session_id or "", 10_000))
    assert not isinstance(fold, Failure)
    assert fold.session is None and fold.run is None
    assert run_entries((fold,), life.clock.now(), (life.check,)) == ()


def test_the_app_is_sent_nothing_of_it(life: CheckLife) -> None:
    row = failed_look(life)
    batch = run(fold_batch(life.of_look(row), {}, life.log, outside))
    assert not isinstance(batch, Failure)
    assert (batch.messages, batch.unplaced) == ([], [])


def test_no_search_finds_its_words(life: CheckLife) -> None:
    life.mail_came("m1")
    life.look(ends_look(), says("Only an ad for marmalade."))
    search = SqliteSessionSearch(life.connection)
    for found in (search.texts, search.chats, search.runs):
        assert run(found(("marmalade",), 10)) == ()


def test_a_search_leaves_the_check_out_of_your_jobs(life: CheckLife) -> None:
    words = Words("lease", ("lease",))
    sessions = SqliteSessionSearch(life.connection)
    assert run(found_jobs(life.jobs, sessions, words, 10)) == []


def test_it_does_not_count_as_work_going_on(life: CheckLife) -> None:
    row = failed_look(life)
    begun = life.of_look(row)[:3]
    assert working_in(row.session_id or "", begun) is None
    assert working_in("other", life.events[:3]) is not None


def test_its_brief_is_no_message_that_waits(life: CheckLife) -> None:
    life.mail_came("m1")
    brief = InboxEntry(1, job_inbound(life.rows[0], None))
    assert not is_waiting(brief)
    seen = dataclasses.replace(brief.inbound, look=False)
    assert is_waiting(dataclasses.replace(brief, inbound=seen))


def test_a_look_that_found_no_config_in_use_is_told_to_nobody(life: CheckLife) -> None:
    life.mail_came("m1")
    row = life.rows[0]
    notice = refusal_notice(row, NO_CONFIG_REASON, NO_CONFIG_WHY)
    assert run(life.outbox.enqueue(notice)) is None
    life.tick()
    assert (life.rows[0].state, life.rows[0].reason) == ("refused", NO_CONFIG_REASON)
    # The notice goes to the look's own place, which is this Mac, and is shown there
    # in its session alone.
    assert life.rows[0].deliver_to == "terminal"
    assert life.replies == ["I will."]


def _reads_once(life: CheckLife) -> tuple[list[str], OccurrenceRow]:
    # What each call of a look that reads the mail once was told.
    life.mail_came("m1")
    row = life.look(looks((READ, {})), looks((READ, {})), ends_look(), DONE)
    events = life.of_look(row)
    assert "approval_asked" not in {event.type for event in events}
    told = [str(e.payload["text"]) for e in events if e.type == "tool_result"]
    return told, row


def test_your_yes_to_the_check_covers_a_read_your_rules_ask_about(
    life: CheckLife,
) -> None:
    life.reads_ask = True
    told, row = _reads_once(life)
    assert life.called[0] == READ and row.state == "ok"
    assert told[0] == "Rosa: the lease is attached."


def test_it_covers_a_read_the_account_s_app_asks_about(life: CheckLife) -> None:
    life.mail_and_web.server_asks = True
    told, row = _reads_once(life)
    assert life.called == [READ] and row.state == "ok"
    assert told[1] == "Rosa: the lease is attached."


def test_a_read_that_would_still_need_you_is_refused_and_not_asked(
    life: CheckLife,
) -> None:
    life.mail_and_web.server_asks = life.mail_and_web.others_see = True
    # One that mail started is refused such a read before its server is reached.
    life.started_by_mail = False
    told, row = _reads_once(life)
    assert told[1] == look_never_asks(READ, LOOK_NEVER_ASKS)
    assert life.called == [] and row.state == "ok"


def bench(folder: Path) -> JobsBench:
    # A check is there only as long as its chat, so the chat's own store is used.
    jobs = CheckChat(folder, PAGE).jobs
    assert run(jobs.put(JobPut(NOTES, None, YOU), AT)) is None
    made = JobsBench(saved=jobs, status=sample_record(records.Status))
    look, own = claimed(CHECK, f"{DAY} 08:00"), claimed(NOTES, f"{DAY} 08:00")
    made.write(look, own)
    made.ran(look, "job")
    made.ran(own, "job")
    return made


def test_a_day_and_the_board_leave_its_looks_out(tmp_path: Path) -> None:
    context = bench(tmp_path).context()
    day = asyncio.run(job_day(context, records.JobDayParams(day=DAY)))
    assert isinstance(day, records.JobDayReturns)
    board = asyncio.run(activity_board(context, records.ActivityBoardParams(day=DAY)))
    assert isinstance(board, records.ActivityBoardReturns)
    assert {one.job.job for one in day.occurrences} == {"notes"}
    assert {one.job.job for one in (*day.upcoming, *board.up_next)} == {"notes"}


def test_the_list_of_runs_leaves_its_looks_out(tmp_path: Path) -> None:
    context = bench(tmp_path).context()
    found = asyncio.run(job_runs(context, records.JobRunsParams(limit=1)))
    assert isinstance(found, records.JobRunsReturns)
    assert [one.job.job for one in found.occurrences] == ["notes"]
    assert found.next is None


def test_no_look_is_started_by_hand(tmp_path: Path) -> None:
    made = bench(tmp_path)
    context = made.context()
    refused = run(run_by_hand(context, CHECK.id, context.clock.now()))
    assert isinstance(refused, Refusal) and refused == refusal("no_such", A_CHECK)
