"""The promises of JobStore, against every job store.

An act saves and removes a job in its own transaction, so the act store's
tests hold the promises about that.
"""

import dataclasses
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteLinkStore,
)
from lamplighter.ports import (
    ByRun,
    Failure,
    JobPut,
    JobStore,
    NextStep,
    SavedJob,
    ScheduledJob,
    Standing,
    ThingChange,
    ThingName,
    job_fields,
    job_hash,
    job_json,
)
from tests.contract.test_job_ledger import row
from tests.memory_kit import YOU
from tests.schedule_kit import job
from tests.sqlite.helpers import AT, failure_of, opened, run

LATER = "2026-11-26T08:00:00.000Z"
STANDS = Standing(
    headline="Two notes are open",
    line="The made-up ferry one is the older.",
    next=(NextStep("Ask about the ferry", "2026-12-01"), NextStep("Tidy up")),
    due_at=AT,
    session_id="sess-a",
    outside=True,
    kept_here=False,
)


@dataclass
class World:
    """A job store on a fresh file, and the ledger that shares it."""

    jobs: JobStore
    ledger: SqliteJobLedger
    connection: sqlite3.Connection
    path: Path


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    path = tmp_path / "state.db"
    connection = opened(path)
    yield World(
        SqliteJobStore(connection), SqliteJobLedger(connection), connection, path
    )
    connection.close()


def all_of(jobs: JobStore) -> tuple[SavedJob, ...]:
    found = run(jobs.all())
    assert not isinstance(found, Failure), found
    return found


def added(world: World, *made: ScheduledJob) -> None:
    for each in made:
        assert run(world.jobs.put(JobPut(each, None, YOU), AT)) is None


def refusal(world: World, put: JobPut) -> object:
    failure = failure_of(run(world.jobs.put(put, LATER)))
    assert (failure.kind, failure.effect) == ("conflict", "none")
    return failure.detail["check"]


def hashed(one: ScheduledJob) -> str:
    return job_hash(job_json(one))


def test_a_new_job_is_read_back_with_when_it_was_made(world: World) -> None:
    assert all_of(world.jobs) == ()
    added(world, job())
    assert all_of(world.jobs) == (SavedJob(job(), AT, None),)


def test_a_saved_job_is_there_after_the_file_is_opened_again(world: World) -> None:
    added(world, job())
    again = opened(world.path)
    assert all_of(SqliteJobStore(again)) == all_of(world.jobs)
    again.close()


def test_the_job_set_up_first_comes_first_whatever_its_id(world: World) -> None:
    assert run(world.jobs.put(JobPut(job("a-second"), None, YOU), LATER)) is None
    added(world, job("z-first"))
    assert [each.job.id for each in all_of(world.jobs)] == ["z-first", "a-second"]


def test_a_change_replaces_the_setup_it_was_made_from_and_no_other(
    world: World,
) -> None:
    added(world, job(), job("other"))
    assert run(world.jobs.stand("morning-notes", STANDS)) is None
    after = dataclasses.replace(job(), name="My notes")
    assert run(world.jobs.put(JobPut(after, hashed(job()), YOU), LATER)) is None
    # When it was made and where it stands stay as they were.
    assert all_of(world.jobs) == (
        SavedJob(after, AT, STANDS),
        SavedJob(job("other"), AT, None),
    )


def test_a_change_of_a_job_that_moved_since_is_refused(world: World) -> None:
    added(world, job())
    first = dataclasses.replace(job(), name="First")
    second = dataclasses.replace(job(), name="Second")
    assert run(world.jobs.put(JobPut(first, hashed(job()), YOU), LATER)) is None
    assert refusal(world, JobPut(second, hashed(job()), YOU)) == "job_unchanged"
    assert (
        refusal(world, JobPut(job("gone"), hashed(job("gone")), YOU)) == "job_unchanged"
    )
    assert [each.job for each in all_of(world.jobs)] == [first]


def changes_of(world: World, job_id: str) -> tuple[ThingChange, ...]:
    found = run(SqliteChangeStore(world.connection).of(ThingName("job", job_id)))
    assert not isinstance(found, Failure), found
    return found


def linked_to(world: World, name: ThingName) -> list[tuple[str, str]]:
    found = run(SqliteLinkStore(world.connection).linked_to(name))
    assert not isinstance(found, Failure), found
    return [(link.source.id, link.how) for link in found]


def test_each_save_of_a_setup_adds_what_changed_and_who_changed_it(
    world: World,
) -> None:
    by_chat = ByRun("sess-a", "run-1")
    assert run(world.jobs.put(JobPut(job(), None, by_chat), AT)) is None
    after = dataclasses.replace(job(), name="My notes", skill="tidy")
    assert run(world.jobs.put(JobPut(after, hashed(job()), YOU), LATER)) is None
    # The same setup saved again is no change.
    assert run(world.jobs.put(JobPut(after, hashed(after), YOU), LATER)) is None
    name = ThingName("job", "morning-notes")
    assert changes_of(world, "morning-notes") == (
        ThingChange(name, "made", AT, by_chat, None, job_fields(job())),
        ThingChange(
            name,
            "changed",
            LATER,
            YOU,
            {"name": "Morning notes"},
            {"name": "My notes", "skill": "tidy"},
        ),
    )


def test_a_setup_that_is_refused_adds_no_change_and_no_link(world: World) -> None:
    added(world, job())
    wrong = dataclasses.replace(job(), skill="tidy")
    assert refusal(world, JobPut(wrong, hashed(wrong), YOU)) == "job_unchanged"
    assert len(changes_of(world, "morning-notes")) == 1
    assert linked_to(world, ThingName("skill", "tidy")) == []


def test_a_job_is_linked_to_its_chat_its_skill_and_its_accounts(world: World) -> None:
    first = dataclasses.replace(
        job(),
        from_chat="sess-a",
        skill="tidy",
        connector_tools=("gmail__open_mail", "gmail__send_mail", "notion__find"),
    )
    added(world, first)
    names = {
        "set_up_in": ThingName("chat", "sess-a"),
        "works_by": ThingName("skill", "tidy"),
        "with": ThingName("account", "gmail"),
    }
    for how, name in names.items():
        assert linked_to(world, name) == [("morning-notes", how)]
    # A change takes off the links the job no longer has.
    after = dataclasses.replace(first, skill=None, connector_tools=("notion__find",))
    assert run(world.jobs.put(JobPut(after, hashed(first), YOU), LATER)) is None
    assert linked_to(world, names["works_by"]) == []
    assert linked_to(world, names["with"]) == []
    assert linked_to(world, ThingName("account", "notion")) == [
        ("morning-notes", "with")
    ]
    assert linked_to(world, names["set_up_in"]) == [("morning-notes", "set_up_in")]


def test_an_id_is_never_used_again(world: World) -> None:
    added(world, job())
    assert refusal(world, JobPut(job(), None, YOU)) == "job_id_unused"
    # A job that is gone and ran keeps its rows, and they are its own.
    assert (
        run(world.ledger.record_tick((row("old@2026-11-30T06:30:00Z"),), {}, ()))
        is None
    )
    assert refusal(world, JobPut(job("old"), None, YOU)) == "job_id_unused"
    assert run(world.jobs.used_ids()) == {"morning-notes", "old"}
    assert [each.job.id for each in all_of(world.jobs)] == ["morning-notes"]


def test_a_setup_that_breaks_a_rule_is_not_saved(world: World) -> None:
    wrong = dataclasses.replace(job(), zone="Mars/Olympus")
    for put, at in (
        (JobPut(wrong, None, YOU), AT),
        (JobPut(job(), "abc", YOU), AT),
        (JobPut(job(), None, YOU), "today"),
    ):
        failure = failure_of(run(world.jobs.put(put, at)))
        assert (failure.kind, failure.effect) == ("invalid_input", "none")
    assert all_of(world.jobs) == ()


def test_where_a_job_stands_is_what_the_run_due_last_wrote(world: World) -> None:
    added(world, job())
    assert run(world.jobs.stand("morning-notes", STANDS)) is None
    newer = dataclasses.replace(STANDS, headline="None is open", due_at=LATER)
    assert run(world.jobs.stand("morning-notes", newer)) is None
    # An older run that ends late does not take its place.
    assert run(world.jobs.stand("morning-notes", STANDS)) is None
    assert all_of(world.jobs)[0].standing == newer
    # The same run may say it again.
    again = dataclasses.replace(newer, headline="One is open")
    assert run(world.jobs.stand("morning-notes", again)) is None
    assert all_of(world.jobs)[0].standing == again


def test_a_job_that_is_gone_stands_nowhere(world: World) -> None:
    assert run(world.jobs.stand("gone", STANDS)) is None
    assert all_of(world.jobs) == ()


@pytest.mark.parametrize(
    "wrong",
    [
        dataclasses.replace(STANDS, headline=""),
        dataclasses.replace(STANDS, headline="h" * 81),
        dataclasses.replace(STANDS, headline="Two\nlines"),
        dataclasses.replace(STANDS, line="x" * 241),
        dataclasses.replace(STANDS, next=(NextStep("Tidy up"),) * 6),
        dataclasses.replace(STANDS, next=(NextStep(""),)),
        dataclasses.replace(STANDS, next=(NextStep("x" * 121),)),
        dataclasses.replace(STANDS, next=(NextStep("Tidy up", "soon"),)),
        dataclasses.replace(STANDS, due_at="today"),
        dataclasses.replace(STANDS, session_id="../a"),
    ],
)
def test_a_standing_that_breaks_a_rule_is_not_saved(
    world: World, wrong: Standing
) -> None:
    added(world, job())
    failure = failure_of(run(world.jobs.stand("morning-notes", wrong)))
    assert (failure.kind, failure.effect) == ("invalid_input", "none")
    assert all_of(world.jobs)[0].standing is None


def test_the_most_a_standing_may_say_is_saved(world: World) -> None:
    added(world, job())
    most = dataclasses.replace(
        STANDS, headline="h" * 80, line="x" * 240, next=(NextStep("n" * 120),) * 5
    )
    assert run(world.jobs.stand("morning-notes", most)) is None
    assert all_of(world.jobs)[0].standing == most


@pytest.mark.parametrize("column", ["setup", "standing"])
def test_a_row_that_does_not_read_is_a_failure_and_no_job_left_out(
    world: World, column: str
) -> None:
    added(world, job(), job("other"))
    world.connection.execute(
        f"UPDATE jobs SET {column} = '{{}}' WHERE job_id = 'other'"
    )
    failure = failure_of(run(world.jobs.all()))
    assert (failure.kind, failure.effect) == ("fatal", "none")
    assert "other" in failure.message


def test_a_store_another_program_writes_to_is_unavailable(world: World) -> None:
    added(world, job())
    other = opened(world.path)
    other.execute("BEGIN IMMEDIATE")
    changed = dataclasses.replace(job(), name="My notes")
    for call in (
        world.jobs.put(JobPut(changed, hashed(job()), YOU), LATER),
        world.jobs.stand("morning-notes", STANDS),
    ):
        failure = failure_of(run(call))
        assert (failure.kind, failure.effect) == ("unavailable", "none")
    other.close()
    assert all_of(world.jobs) == (SavedJob(job(), AT, None),)


def only_job(world: World) -> ScheduledJob:
    """Give the one job saved."""
    (saved,) = all_of(world.jobs)
    return saved.job


def test_a_job_is_kept_here_by_a_run_that_started_here(world: World) -> None:
    added(world, job())
    assert run(world.jobs.keep_here("morning-notes", AT)) is None
    assert only_job(world) == dataclasses.replace(job(), kept_here=True)
    # Again, as after a kill, it changes nothing, nor for a job not there.
    assert run(world.jobs.keep_here("morning-notes", LATER)) is None
    assert run(world.jobs.keep_here("gone", LATER)) is None
    assert only_job(world) == dataclasses.replace(job(), kept_here=True)


def test_a_run_claimed_before_your_yes_does_not_undo_it(world: World) -> None:
    out = dataclasses.replace(job(), sent_out_at=AT)
    added(world, out)
    assert run(world.jobs.keep_here("morning-notes", AT)) is None
    assert only_job(world) == out
    assert run(world.jobs.keep_here("morning-notes", LATER)) is None
    assert only_job(world).kept_here


def test_a_time_that_is_none_keeps_nothing(world: World) -> None:
    added(world, job())
    found = run(world.jobs.keep_here("morning-notes", "now"))
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert not only_job(world).kept_here
