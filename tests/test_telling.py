"""A job that tells only news or a problem: a quiet pass stays on the Mac."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTools
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.core import TurnEnd, job_run_spec, run_turn
from lamplighter.core.job_ending import END_JOB, JobEnding, JobQuestion
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.second_look import EarlierRun, JobFacts
from lamplighter.core.telling import stays_on_the_mac
from lamplighter.ports import Failure, JsonObject, OccurrenceRow, TextPart, ToolCallPart
from lamplighter.ports.owner_records import Place
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import PORTABLE, SESSION, SPEC, History
from tests.test_job_check_step import job_brief
from tests.test_job_runs import row_of
from tests.test_run_rules import DONE
from tests.waiting_clock import JumpingClock

QUIET = 'telling = "news_or_problem"'
OLD_SESSION = "o" * 64


def facts(*fields: str) -> JobFacts:
    row = row_of(*fields, mode="on_time")
    same = EarlierRun(row.job_hash, row.check_hash, row.wake_hash, PORTABLE)
    return JobFacts(row=row, earlier=same)


def passed() -> RunView:
    history = History().start(trigger="job")
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    view = view_of(history.events)
    assert not isinstance(view, Failure), view
    return view


WHICH = JobQuestion("Is the 9th fine?", ("Yes", "No"))
LOOKED: list[JsonObject] = [{"reason": "ran_late"}]
NOTHING = JobEnding("nothing_new", "No mail from the school")


@pytest.mark.parametrize("first_look", [(), ('wake_test = "anything-new"',)])
def test_nothing_new_from_a_job_set_to_tell_news_stays_on_the_mac(
    first_look: tuple[str, ...],
) -> None:
    assert stays_on_the_mac(passed(), facts(QUIET, *first_look), [], NOTHING)


@pytest.mark.parametrize(
    "said",
    [
        JobEnding("done", "Two mails need a reply"),
        JobEnding("could_not_finish", "No Gmail account"),
        JobEnding("nothing_new", "No mail from the school", question=WHICH),
        # Nothing new came, and something still waits for you.
        JobEnding("nothing_new", "No reply yet", "Pick a day", "The table goes"),
        # It never said, so what it holds isn't known.
        None,
    ],
)
def test_news_a_problem_and_a_run_that_never_said_are_told(
    said: JobEnding | None,
) -> None:
    assert not stays_on_the_mac(passed(), facts(QUIET), [], said)


@pytest.mark.parametrize(
    ("fields", "looks"),
    [
        # A job that always tells, the default.
        ((), []),
        ((QUIET,), LOOKED),
    ],
)
def test_otherwise_the_reply_is_told(
    fields: tuple[str, ...], looks: list[JsonObject]
) -> None:
    assert not stays_on_the_mac(passed(), facts(*fields), looks, NOTHING)


def test_a_run_that_did_not_pass_or_is_no_job_s_is_told() -> None:
    view = passed()
    assert not stays_on_the_mac(
        dataclasses.replace(view, verdict=None), facts(QUIET), [], NOTHING
    )
    assert not stays_on_the_mac(view, None, [], NOTHING)


def place_of_reply(
    *fields: str, mode: str, ending: str = "nothing_new"
) -> Place | None:
    """Run a job's brief to its end, and give the place its reply's row names."""
    clock = JumpingClock()
    says = ScriptedReply(
        (
            ToolCallPart(
                "c1",
                END_JOB,
                {
                    "ending": ending,
                    "headline": "Made up",
                    "user_must": "",
                    "otherwise": "",
                },
            ),
        ),
        "tool_calls",
    )
    model = ModelByRequest(in_order(says, DONE), clock)
    loop = in_memory(model, clock, ScriptedTools([]))
    brief = job_brief()
    asyncio.run(loop.inbox.accept(brief))
    jobs = InMemoryJobLedger()
    claimed = row_of(*fields, mode=mode)
    row = dataclasses.replace(
        claimed,
        key=brief.native_id,
        job_id="notes",
        due_at="2026-11-30T07:40:00.000Z",
        session_id=SESSION,
    )
    earlier: OccurrenceRow = dataclasses.replace(
        row,
        key="notes@2026-11-30T07:35:00Z",
        due_at="2026-11-30T07:35:00.000Z",
        session_id=OLD_SESSION,
    )
    assert asyncio.run(jobs.record_tick([earlier, row], {}, [])) is None
    old = Log(session=OLD_SESSION)
    began = old.started()
    started = old.run(trigger="job", portable_config_id=PORTABLE)
    asyncio.run(save_made(loop.log, began, started))
    deps = dataclasses.replace(loop.deps, jobs=jobs)
    assert isinstance(asyncio.run(run_turn(SESSION, job_run_spec(SPEC), deps)), TurnEnd)
    rows = asyncio.run(loop.outbox.rows_of(SESSION))
    assert not isinstance(rows, Failure)
    (reply,) = rows
    return reply.place


def test_the_reply_of_a_quiet_run_names_the_mac_and_others_name_no_place() -> None:
    assert place_of_reply(QUIET, mode="on_time") == "mac"
    # What it couldn't do is told whatever the job is set to.
    assert place_of_reply(QUIET, mode="on_time", ending="could_not_finish") is None
    # Late, the run is worth a second look, so it is told.
    assert place_of_reply(QUIET, mode="catch_up") is None
    assert place_of_reply(mode="on_time") is None


def test_nothing_new_is_told_when_something_waits_for_your_yes() -> None:
    waits = dataclasses.replace(passed(), put_aside=(4,))
    assert not stays_on_the_mac(waits, facts(QUIET), [], NOTHING)
