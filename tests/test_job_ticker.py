"""The jobs part of a tick: the file in force, the rows, runs started and settled."""

import asyncio
import dataclasses
import logging
from collections.abc import Coroutine, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryOutbox,
)
from lamplighter.app.chat import Connectors, run_spec
from lamplighter.app.config_record import config_record
from lamplighter.app.job_ticker import (
    JOBS_FILE,
    LAST_GOOD_FILE,
    PROBLEM_NOTICE,
    JobParts,
    JobTicker,
    job_settings,
    job_spec,
)
from lamplighter.core import UPCASTERS, GrantedSet
from lamplighter.ports import (
    JOBS_CHANNEL,
    USER_MESSAGE,
    DeliveryReceipt,
    Failure,
    Freshness,
    FreshnessReport,
    HealthCheck,
    Inbound,
    JobLimits,
    NewEvent,
    OccurrenceRow,
    Outbound,
    Secret,
    ToolEntry,
    config_record_id,
    job_notice_out_id,
    out_id_for,
)
from tests.fake_clock import FakeClock
from tests.kill_kit import Killed
from tests.run_history import History
from tests.service_kit import service_config
from tests.stub_tools import StubTools
from tests.test_job_runs import row_of as job_row
from tests.tooling_kit import tooling_for

LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)
MOST = 4_194_304
HEAD = 'v = 1\nzone = "UTC"\n'
# Every five minutes, so a tick a few minutes on has one due.
EVERY = '[[jobs]]\nid = "notes"\nevery_minutes = 5\nbrief = "Read my made-up notes."\n'
# The same job, naming one connector tool its runs may call.
NAMED = EVERY + 'connector_tools = ["notes__find"]\n'
NOTES = GrantedSet("notes", "Made-up notes.", ("notes__add", "notes__find"))
PRIVATE = (
    '[[jobs]]\nid = "diary"\nevery_minutes = 5\nbrief = "Read my made-up diary."\n'
    'private = true\nchannel = "terminal"\n'
)


class Health:
    """A local model's health check that answers or not, as a test sets it."""

    def __init__(self, up: bool) -> None:
        self.up = up
        self.asked = 0

    async def health(self) -> Failure | None:
        self.asked += 1
        if self.up:
            return None
        return Failure(kind="unavailable", effect="none", message="x", source="test")


class Broker:
    """A broker that answers each freshness check as a test sets it.

    Only `ensure_fresh` is asked at a job's start, so the others are bugs.
    """

    def __init__(self, state: Freshness) -> None:
        self.state: Freshness = state
        self.asked: list[tuple[str, datetime]] = []

    async def token(self, server: str) -> Secret | Failure:
        raise AssertionError(server)

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        raise AssertionError(server)

    async def ensure_fresh(
        self, server: str, needed_until: datetime
    ) -> FreshnessReport:
        self.asked.append((server, needed_until))
        return FreshnessReport(self.state, None, "x")


class Jobs:
    """A job ticker on in-memory stores, in a store folder of the test's."""

    def __init__(
        self, folder: Path, up: bool = True, connectors: Connectors | None = None
    ) -> None:
        self.folder = folder
        self.connectors = connectors or Connectors()
        self.clock = FakeClock()
        self.ledger = InMemoryJobLedger()
        self.inbox = InMemoryInbox(MOST)
        self.outbox = InMemoryOutbox(self.clock, MOST)
        self.log = InMemoryEventLog(UPCASTERS, MOST)
        self.health = Health(up)
        # What the config a private job would run on gives, by test.
        self.local: dict[str, HealthCheck] | Failure = {"local": self.health}
        self.told: list[str] = []
        self.woken = 0
        # Each row a start asked to rehearse, and what the asking gives.
        self.rehearsed: list[OccurrenceRow] = []
        self.rehearsal: Failure | None = None
        self.ticker = JobTicker(
            JobParts(
                folder=folder,
                ledger=self.ledger,
                inbox=self.inbox,
                outbox=self.outbox,
                log=self.log,
                clock=self.clock,
                limits=LIMITS,
                local_models=self.local_models,
                tell=self.tell,
                wake=self.wake,
                rehearse=self.rehearse,
                connectors=lambda: self.connectors,
            )
        )

    async def rehearse(self, row: OccurrenceRow) -> Failure | None:
        self.rehearsed.append(row)
        return self.rehearsal

    async def local_models(self) -> Mapping[str, HealthCheck] | Failure:
        return self.local

    async def tell(self, text: str) -> None:
        self.told.append(text)

    def wake(self) -> None:
        self.woken += 1

    def write(self, text: str) -> None:
        (self.folder / JOBS_FILE).write_text(text)

    def at(self, minutes: float) -> None:
        self.clock.wall += timedelta(minutes=minutes)

    def tick(self) -> None:
        assert run(self.ticker.tick()) is None

    def rows(self) -> tuple[OccurrenceRow, ...]:
        found = run(self.ledger.rows("2000-01-01T00:00:00.000Z", 100))
        assert not isinstance(found, Failure)
        return found


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def started(jobs: Jobs) -> Jobs:
    assert run(jobs.ticker.begin()) is None
    # The first tick sets the horizon: a job seen for the first time gets
    # no rows, so nothing missed while it was not there is run.
    jobs.tick()
    assert jobs.rows() == ()
    return jobs


def test_a_due_job_is_claimed_and_its_brief_put_in_the_inbox(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.mode, row.deliver_to) == ("running", "on_time", "telegram")
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    assert (entry.inbound.channel, entry.inbound.native_id) == (JOBS_CHANNEL, row.key)
    assert entry.inbound.text.endswith("\nRead my made-up notes.")
    assert jobs.woken >= 2
    # The last good copy is the file that passed.
    assert (tmp_path / LAST_GOOD_FILE).read_text() == HEAD + EVERY


def test_a_tick_again_puts_no_second_brief_and_starts_no_second_run(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    jobs.at(5)
    jobs.tick()
    # The first run has not started, so the next is skipped as an overlap.
    states = sorted((row.state, row.reason) for row in jobs.rows())
    assert states == [("running", None), ("skipped", "overlap")]
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1


def test_a_kill_between_the_claim_and_the_brief_puts_it_at_the_next_tick(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    # The inbox refuses once, as a kill would leave it: the row is claimed.
    accept = jobs.inbox.accept

    async def refused(inbound: Inbound) -> Failure:
        jobs.inbox.accept = accept  # type: ignore[method-assign]  # once only
        del inbound
        return Failure(kind="unavailable", effect="none", message="x", source="test")

    jobs.inbox.accept = refused  # type: ignore[method-assign]  # see above
    assert isinstance(run(jobs.ticker.tick()), Failure)
    assert [row.state for row in jobs.rows()] == ["running"]
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1


def test_a_starting_run_asks_for_its_rehearsal_before_its_brief(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.rehearsal = Failure(
        kind="unavailable", effect="none", message="x", source="test"
    )
    assert run(jobs.ticker.tick()) == jobs.rehearsal
    (row,) = jobs.rows()
    assert jobs.rehearsed == [row]
    # A rehearsal that could not be put holds the brief back, and the next
    # tick asks for both again.
    assert run(jobs.inbox.pending()) == ()
    jobs.rehearsal = None
    jobs.tick()
    assert jobs.rehearsed == [row, row]
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1
    # A run that has its brief asks for no rehearsal again.
    jobs.tick()
    assert jobs.rehearsed == [row, row]


def test_a_private_job_with_the_local_model_down_is_refused_and_says_so(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path, up=False)
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "local_model_down")
    assert jobs.health.asked == 1
    assert run(jobs.inbox.pending()) == ()
    due = run(jobs.outbox.due())
    assert not isinstance(due, Failure)
    (notice,) = due
    assert notice.out_id == job_notice_out_id(
        row.session_id or "", row.key, "local_model_down"
    )
    assert notice.session_id == row.session_id
    assert notice.text == (
        "Job diary, due 07:40: not run, because the local model is not answering."
    )


def test_a_kill_after_the_not_run_notice_still_refuses_once_the_model_is_up(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path, up=False)
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    move = jobs.ledger.move

    async def killed(*args: Any) -> None | Failure:
        jobs.ledger.move = move  # type: ignore[method-assign]  # one kill only
        raise Killed

    jobs.ledger.move = killed  # type: ignore[method-assign]  # a kill
    jobs.at(5)
    with pytest.raises(Killed):
        run(jobs.ticker.tick())
    # The model came up while the service was down.
    jobs.health.up = True
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "local_model_down")
    assert run(jobs.inbox.pending()) == ()
    due = run(jobs.outbox.due())
    assert not isinstance(due, Failure) and len(due) == 1


def notices(jobs: Jobs) -> list[str]:
    due = run(jobs.outbox.due())
    assert not isinstance(due, Failure)
    return [notice.text for notice in due]


def signed_in(broker: Broker) -> Connectors:
    return Connectors(sets=(NOTES,), broker=broker, signed_in=frozenset({"notes"}))


def test_a_job_naming_a_tool_no_reviewed_server_offers_is_refused(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "connector_missing")
    assert run(jobs.inbox.pending()) == ()
    assert notices(jobs) == [
        "Job notes, due 07:40: not run, because it names notes__find, which no"
        " reviewed server offers now: lamplighter connectors list."
    ]


def test_a_job_whose_server_needs_a_sign_in_is_refused_and_says_how(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "sign_in_needed")
    assert notices(jobs) == [
        "Job notes, due 07:40: not run, because notes needs you to sign in"
        " again: lamplighter connectors sign-in notes."
    ]
    # The sign-in must hold through the run from its start: its seconds,
    # capped by the run settings, and one wait for your yes.
    wait = timedelta(seconds=LIMITS.max_seconds, hours=12)
    assert broker.asked == [("notes", jobs.clock.now() + wait)]
    # A job's own lower budget is the one counted.
    short = Jobs(tmp_path / "short", connectors=signed_in(Broker("needs_user")))
    (tmp_path / "short").mkdir()
    short.write(HEAD + NAMED + "max_seconds = 60\nwait_hours = 1\n")
    started(short)
    short.at(5)
    short.tick()
    asked = short.connectors.broker
    assert isinstance(asked, Broker)
    shorter = timedelta(seconds=60, hours=1)
    assert asked.asked == [("notes", short.clock.now() + shorter)]


@pytest.mark.parametrize("state", ["fresh", "refreshed", "expires_soon", "unavailable"])
def test_a_job_whose_sign_in_holds_or_may_by_the_call_starts(
    tmp_path: Path, state: Freshness
) -> None:
    jobs = Jobs(tmp_path, connectors=signed_in(Broker(state)))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1
    assert notices(jobs) == []


def test_a_server_with_no_sign_in_is_not_asked_about_one(tmp_path: Path) -> None:
    broker = Broker("needs_user")
    connectors = Connectors(sets=(NOTES,), broker=broker)
    jobs = Jobs(tmp_path, connectors=connectors)
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1
    assert broker.asked == []


def test_a_job_naming_a_held_back_server_s_tool_is_refused_and_says_how(
    tmp_path: Path,
) -> None:
    broker = Broker("fresh")
    connectors = signed_in(broker)
    connectors.held_back.say("notes", "notes changed its tools")
    jobs = Jobs(tmp_path, connectors=connectors)
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "connector_held_back")
    assert notices(jobs) == [
        "Job notes, due 07:40: not run, because notes is held back until you"
        " review it: lamplighter connectors review notes."
    ]
    assert broker.asked == []


def test_a_kill_after_a_sign_in_notice_still_refuses_with_its_reason(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    move = jobs.ledger.move

    async def killed(*args: Any) -> None | Failure:
        jobs.ledger.move = move  # type: ignore[method-assign]  # one kill only
        raise Killed

    jobs.ledger.move = killed  # type: ignore[method-assign]  # a kill
    jobs.at(5)
    with pytest.raises(Killed):
        run(jobs.ticker.tick())
    # You signed in again while the service was down.
    broker.state = "fresh"
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "sign_in_needed")
    assert run(jobs.inbox.pending()) == ()
    assert len(notices(jobs)) == 1


def test_a_private_job_with_the_local_model_up_runs(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    assert entry.inbound.private


def test_a_private_job_asks_the_local_models_of_its_config_at_its_start(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path, up=False)
    # The config in use now has another local model, which is up.
    jobs.local = {"other": Health(True)}
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1


def test_a_failure_reading_the_local_models_ends_the_tick(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    gone = Failure(kind="unavailable", effect="none", message="Gone.", source="m")
    jobs.local = gone
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    assert run(jobs.ticker.tick()) == gone
    assert run(jobs.inbox.pending()) == ()


def test_a_failing_file_is_told_once_and_the_last_good_stays_in_force(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    caplog.set_level(logging.WARNING)
    jobs.write(HEAD + EVERY.replace("every_minutes = 5", "every_minutes = 7"))
    jobs.at(5)
    jobs.tick()
    jobs.at(1)
    jobs.tick()
    assert jobs.told == [PROBLEM_NOTICE]
    problems = [
        r.getMessage() for r in caplog.records if "jobs.toml:" in r.getMessage()
    ]
    assert problems == ['jobs.toml: job "notes": every_minutes must divide 1440.']
    assert [row.job_id for row in jobs.rows()] == ["notes"]
    assert (tmp_path / LAST_GOOD_FILE).read_text() == HEAD + EVERY


def test_at_start_a_failing_file_gives_way_to_its_last_good_copy(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    (tmp_path / LAST_GOOD_FILE).write_text(HEAD + EVERY)
    jobs.write("not toml [")
    started(jobs)
    assert jobs.told == [PROBLEM_NOTICE]
    jobs.at(5)
    jobs.tick()
    assert [row.job_id for row in jobs.rows()] == ["notes"]


def test_a_file_that_cannot_be_read_keeps_the_jobs_in_force(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    # A folder where the file was cannot be read as one.
    (tmp_path / JOBS_FILE).unlink()
    (tmp_path / JOBS_FILE).mkdir()
    jobs.at(5)
    jobs.tick()
    assert [row.job_id for row in jobs.rows()] == ["notes"]
    assert jobs.told == []


def test_a_missing_file_is_no_jobs_and_says_nothing(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    assert jobs.rows() == () and jobs.told == []
    assert not (tmp_path / LAST_GOOD_FILE).exists()


def test_a_run_that_ended_and_was_delivered_settles_ok(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    session = row.session_id or ""
    # The run as the worker would save it, with its reply sent.
    history = History(session).start()
    history.request()
    ready = history.ready()
    history.end()
    assert not isinstance(run(jobs.log.append(session, _new(history), 0)), Failure)
    reply = Outbound(
        out_id=out_id_for(session, ready.seq),
        session_id=session,
        kind="reply",
        text="x",
    )
    assert not isinstance(run(jobs.outbox.enqueue(reply)), Failure)
    jobs.tick()
    assert jobs.rows()[0].state == "running"
    assert run(jobs.outbox.start_send(reply.out_id)) is None
    sent = DeliveryReceipt(at="2026-11-26T07:45:00.000Z")
    assert run(jobs.outbox.mark_sent(reply.out_id, sent)) is None
    assert run(jobs.ticker.settled(row)) is None
    assert jobs.rows()[0].state == "ok"


def _new(history: History) -> tuple[NewEvent, ...]:
    return tuple(
        NewEvent(
            type=e.type,
            v=e.v,
            payload=e.payload,
            at=e.at,
            run_id=e.run_id,
            step=e.step,
            duration_ms=e.duration_ms,
            cause=e.cause,
            event_id=e.event_id if e.type == USER_MESSAGE else None,
        )
        for e in history.events
    )


def test_at_start_a_file_that_cannot_be_read_gives_way_to_its_last_good_copy(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    (tmp_path / LAST_GOOD_FILE).write_text(HEAD + EVERY)
    (tmp_path / JOBS_FILE).mkdir()
    started(jobs)
    jobs.at(5)
    jobs.tick()
    assert [row.job_id for row in jobs.rows()] == ["notes"]
    assert jobs.told == []


def test_a_row_already_settled_is_not_settled_again(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    session = row.session_id or ""
    history = History(session).start()
    history.request()
    history.ready()
    history.end("failed", "x")
    assert not isinstance(run(jobs.log.append(session, _new(history), 0)), Failure)
    at = "2026-11-26T07:46:00.000Z"
    # Settled some other way first, as a tick between the turn and this call.
    assert run(jobs.ledger.move(row.key, "expired", None, at)) is None
    assert run(jobs.ticker.settled(row)) is None
    assert (jobs.rows()[0].state, jobs.rows()[0].reason) == ("expired", None)


def test_a_job_s_runs_keep_its_budgets_and_its_wait(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    fields = ("wait_hours = 3", "max_steps = 7", "max_seconds = 60")
    row = job_row(*fields, "max_dollars = 0.25")
    settings = job_settings(config, row)
    assert settings.policy.approval_minutes == 180
    assert (settings.run.max_steps, settings.run.max_seconds) == (7, 60)
    assert settings.run.max_micro_dollars == 250_000
    assert settings.run.model_max_output == config.run.model_max_output


def test_a_job_s_runs_keep_the_portable_id_of_the_config_they_run_on(
    tmp_path: Path,
) -> None:
    # A later run of the job's session is built from the id its first run
    # saved, so it must be the id of a config the store holds or would.
    config = service_config(tmp_path)
    row = job_row("max_steps = 7", "wait_hours = 3")
    own = config_record_id(config_record(config))
    assert job_settings(config, row).stored_as == own
    stored = dataclasses.replace(config, stored_as="d" * 64)
    assert job_settings(stored, row).stored_as == "d" * 64


def test_a_job_s_budgets_never_pass_the_run_settings_now_in_force(
    tmp_path: Path,
) -> None:
    # The row holds the run's budgets of when it was written, then the
    # settings are lowered before its run starts.
    config = service_config(tmp_path)
    row = job_row("max_steps = 7")
    lowered = dataclasses.replace(
        config.run, max_steps=5, max_seconds=30, max_micro_dollars=200_000
    )
    settings = job_settings(dataclasses.replace(config, run=lowered), row)
    assert settings.run.max_steps == 5
    assert (settings.run.max_seconds, settings.run.max_micro_dollars) == (30, 200_000)


class OneTool(StubTools):
    """The stub tools with only their first entry listed, so a spec tells them apart."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return super().list_tools()[:1]


def test_a_private_job_runs_on_the_private_tools(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    blobs = InMemoryBlobStore(MOST)
    tooling = tooling_for(config, StubTools(FakeClock()))(blobs)
    private_tooling = tooling_for(config, OneTool(FakeClock()))(blobs)
    for fields, each, private in (
        ((), tooling, False),
        (("private = true", 'channel = "terminal"'), private_tooling, True),
    ):
        row = job_row(*fields)
        spec = job_spec(config, row, tooling, private_tooling, "rev", False)
        expected = run_spec(job_settings(config, row), each, "rev", private)
        assert (spec.config_id, spec.private) == (expected.config_id, private)
    # A session made private keeps the job's run private too.
    row = job_row()
    spec = job_spec(config, row, tooling, private_tooling, "rev", True)
    expected = run_spec(job_settings(config, row), private_tooling, "rev", True)
    assert (spec.config_id, spec.private) == (expected.config_id, True)
    # The two tools differ, so the check above tells them apart.
    ordinary = run_spec(config, tooling, "rev", True)
    assert (
        ordinary.config_id != run_spec(config, private_tooling, "rev", True).config_id
    )


def test_a_job_naming_no_connector_tool_is_granted_no_set_of_the_chat(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    blobs = InMemoryBlobStore(MOST)
    notes = GrantedSet("notes", "Made-up notes.", ("notes__find",))
    plain = tooling_for(config, StubTools(FakeClock()))(blobs)
    granted = dataclasses.replace(plain, connectors=Connectors(sets=(notes,)))
    row = job_row()
    assert run_spec(config, granted, "rev", False).connector_sets == (notes,)
    spec = job_spec(config, row, granted, plain, "rev", False)
    assert spec.connector_sets == ()
    assert (
        spec.config_id
        == run_spec(job_settings(config, row), plain, "rev", False).config_id
    )


def test_a_job_is_granted_only_the_tools_it_names_with_their_sets_loaded(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    blobs = InMemoryBlobStore(MOST)
    files = GrantedSet("files", "Made-up files.", ("files__get",))
    plain = tooling_for(config, StubTools(FakeClock()))(blobs)
    granted = dataclasses.replace(plain, connectors=Connectors(sets=(files, NOTES)))
    row = job_row('connector_tools = ["notes__find"]')
    spec = job_spec(config, row, granted, plain, "rev", False)
    narrowed = GrantedSet("notes", "Made-up notes.", ("notes__find",))
    assert spec.connector_sets == (narrowed,)
    assert spec.preloaded_sets == ("notes",)
    only = Connectors(sets=(narrowed,), preloaded=("notes",))
    expected = run_spec(
        job_settings(config, row),
        dataclasses.replace(plain, connectors=only),
        "rev",
        False,
    )
    assert spec.config_id == expected.config_id
