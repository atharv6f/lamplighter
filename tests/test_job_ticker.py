"""The jobs part of a tick: the saved jobs, the rows, runs started and settled."""

import asyncio
import dataclasses
import hashlib
import logging
from collections.abc import Callable, Coroutine, Mapping, Set
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryOutbox,
)
from lamplighter.adapters.sqlite import SqliteFindingStore, SqliteJobStore
from lamplighter.app import job_ticker
from lamplighter.app.chat import Config, Connectors, Tooling, run_spec
from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.config_record import config_record
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.job_ticker import (
    USUAL_JOB_SECONDS,
    JobParts,
    JobTicker,
    job_settings,
    job_spec,
)
from lamplighter.core import (
    CLAIMS_REF,
    MAX_REPAIRS,
    NO_LIMITS,
    UPCASTERS,
    Account,
    GrantedSet,
    MailLook,
    MailPlace,
    RunLimits,
    RunSpec,
    WakePages,
    by_hand_row,
    job_run_spec,
)
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.job_runs import job_of
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    JOBS_CHANNEL,
    USER_MESSAGE,
    ArrivedMail,
    AtTimes,
    CameBefore,
    CheckRef,
    DeliveryReceipt,
    Failure,
    Freshness,
    FreshnessReport,
    HealthCheck,
    Inbound,
    JobSkip,
    ModelProfile,
    NewEvent,
    NewMail,
    OccurrenceRow,
    Outbound,
    ScheduledJob,
    Secret,
    Standing,
    TextPart,
    ToolEntry,
    WorkspaceInfo,
    config_record_id,
    job_json,
    job_notice_out_id,
    job_workspace_id,
    out_id_for,
    rehearsal_session_id,
    told_text,
)
from lamplighter.ports.owner_records import AccountUse
from scripts.made_up_jobs import jobs_in, write_jobs
from tests.config_kit import loaded
from tests.fake_clock import START, FakeClock
from tests.kill_kit import Killed
from tests.mail_start_kit import mail_job
from tests.model_samples import PROFILE
from tests.owner_link.no_search import NoArtifacts
from tests.run_history import History
from tests.saved_jobs_kit import jobs_saved
from tests.schedule_kit import paused
from tests.service_kit import service_config
from tests.settings_text import with_local
from tests.skipping_ledger import SkippingLedger
from tests.sqlite.helpers import opened
from tests.stub_tools import StubTools
from tests.test_attempts import verdict_of
from tests.test_job_runs import row_of as job_row
from tests.tooling_kit import tooling_for

REPOS = ("shop",)
MOST = 4_194_304
HEAD = 'zone = "UTC"\n'
# Every five minutes, so a tick a few minutes on has one due.
EVERY = '[[jobs]]\nid = "notes"\nevery_minutes = 5\nbrief = "Read my made-up notes."\n'
# The same job, naming one connector tool its runs may call.
NAMED = EVERY + 'connector_tools = ["notes__find"]\n'
NOTES = GrantedSet("notes", "Made-up notes.", ("notes__add", "notes__find"))
PRIVATE = (
    '[[jobs]]\nid = "diary"\nevery_minutes = 5\nbrief = "Read my made-up diary."\n'
    'kept_here = true\nchannel = "terminal"\n'
)


MADE_UP_FAILURE = Failure(
    kind="unavailable", effect="none", message="made up", source="test"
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


# The models of a made-up config: one on this Mac, and one that is not.
PROFILES: Mapping[str, ModelProfile] = {
    "frontier": PROFILE,
    "local": dataclasses.replace(PROFILE, stays_on_mac=True),
}


class Broker:
    """A broker that answers each freshness check as a test sets it.

    No token is asked for at a job's start, so the other two are bugs. `made`
    is when you made the sign-in.
    """

    def __init__(self, state: Freshness) -> None:
        self.state: Freshness = state
        self.made: datetime | Failure = START - timedelta(days=1)
        self.while_asked: Callable[[], None] = lambda: None
        self.asked: list[tuple[str, datetime]] = []

    async def token(self, server: str) -> Secret | Failure:
        raise AssertionError(server)

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        raise AssertionError(server)

    async def ensure_fresh(
        self, server: str, needed_until: datetime
    ) -> FreshnessReport:
        self.asked.append((server, needed_until))
        self.while_asked()
        return FreshnessReport(self.state, None, "x")

    async def signed_in_at(self, server: str) -> datetime | Failure:
        return self.made


class Jobs:
    """A job ticker on in-memory stores, in a store folder of the test's."""

    def __init__(
        self, folder: Path, up: bool = True, connectors: Connectors | None = None
    ) -> None:
        self.folder = folder
        self.connectors = connectors or Connectors()
        self.clock = FakeClock()
        self.ledger = SkippingLedger()
        self.findings = SqliteFindingStore(opened(folder / "state.db"))
        self.inbox = InMemoryInbox(MOST)
        self.outbox = InMemoryOutbox(self.clock, MOST)
        self.log = InMemoryEventLog(UPCASTERS, MOST)
        self.health = Health(up)
        # What the config a kept job would run on gives, by test.
        self.local: dict[str, HealthCheck] | None | Failure = {"local": self.health}
        # The answer for a job with a model of its own, where it is another.
        self.local_of: dict[str | None, Mapping[str, HealthCheck]] = {}
        # The own model of each job whose models were asked for.
        self.asked_for: list[str | None] = []
        # The skills of the config in use, as a test sets them.
        self.skills: frozenset[str] | None | Failure = frozenset({"weekly-report"})
        # Those that only a run kept on this Mac can load are among these.
        self.skills_here: frozenset[str] = frozenset({"weekly-report"})
        # The models of the config in use, by name.
        self.profiles: Mapping[str, ModelProfile] | None | Failure = PROFILES
        self.woken = 0
        # Each row a start asked to rehearse, and what the asking gives.
        self.rehearsed: list[OccurrenceRow] = []
        self.rehearsal: Failure | None = None
        # The models on this Mac, with None when your main one is, or a failure.
        self.here: set[str | None] | Failure = set()
        self.rehearsed_with: CameBefore | None = None
        # Whether you have all work paused.
        self.paused = False
        self.phone_paired = True
        # Every copy, as the workspace lists them, or its failure.
        self.copies: tuple[WorkspaceInfo, ...] | Failure = ()
        # What the watch of your email found, by job and account.
        self.mail: dict[MailPlace, MailLook] = {}
        self.mail_fails: Failure | None = None
        # The jobs the watch was told could start, at the newest tick.
        self.could_start: Set[str] = frozenset()
        self.ticker = JobTicker(
            JobParts(
                folder=folder,
                saved=SqliteJobStore(opened(folder / "state.db")),
                ledger=self.ledger,
                findings=self.findings,
                inbox=self.inbox,
                outbox=self.outbox,
                log=self.log,
                artifacts=NoArtifacts(),
                clock=self.clock,
                repos=REPOS,
                local_models=self.local_models,
                skills=self.skills_in_use,
                profiles=self.profiles_in_use,
                wake=self.wake,
                rehearse=self.rehearse,
                connectors=lambda: self.connectors,
                workspaces=self.workspaces,
                paused=lambda: self.paused,
                starts_here=self.starts_here,
                phone_paired=lambda: self.phone_paired,
                mail=self.mail_for,
            )
        )

    async def mail_for(
        self, could_start: Set[str]
    ) -> Mapping[MailPlace, MailLook] | Failure:
        self.could_start = could_start
        return self.mail_fails or self.mail

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return self.copies

    async def starts_here(self, model: str | None) -> bool | Failure:
        return self.here if isinstance(self.here, Failure) else model in self.here

    async def rehearse(
        self, row: OccurrenceRow, before: CameBefore | None
    ) -> Failure | None:
        self.rehearsed.append(row)
        self.rehearsed_with = before
        return self.rehearsal

    async def local_models(
        self, own_model: str | None
    ) -> Mapping[str, HealthCheck] | None | Failure:
        self.asked_for.append(own_model)
        return self.local_of.get(own_model, self.local)

    async def skills_in_use(self, kept_here: bool) -> frozenset[str] | None | Failure:
        return self.skills_here if kept_here else self.skills

    async def profiles_in_use(self) -> Mapping[str, ModelProfile] | None | Failure:
        return self.profiles

    def wake(self) -> None:
        self.woken += 1

    def write(self, text: str) -> None:
        """Make the jobs of `text` all there are, as another writer would."""
        write_jobs(self.folder, text)

    def pause(self, text: str) -> None:
        """Make the jobs of `text` all there are, each paused."""
        write_jobs(self.folder, [paused(job) for job in jobs_in(text)])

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


def test_while_all_work_is_paused_no_time_is_claimed_and_one_is_caught_up_after(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.paused = True
    for _ in range(3):
        jobs.at(5)
        jobs.tick()
    assert jobs.rows() == ()
    assert run(jobs.inbox.pending()) == ()
    jobs.paused = False
    jobs.tick()
    # Three times came due. As after a sleep, the newest one stands for all.
    (row,) = [row for row in jobs.rows() if row.state == "running"]
    assert row.due_at == "2026-11-26T07:50:00.000Z"


def test_a_time_claimed_before_the_pause_starts_after_it(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    with_check(tmp_path, "notes-tidy")
    jobs.write(HEAD + CHECKED)
    started(jobs)
    row = by_hand(jobs)
    jobs.paused = True
    jobs.tick()
    assert run(jobs.inbox.pending()) == ()
    jobs.paused = False
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [entry.inbound.native_id for entry in pending] == [row.key]


def test_a_due_time_you_skipped_is_written_as_yours_and_puts_no_brief(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    # The clock starts at 07:35:12, so five minutes on, 07:40 is due.
    jobs.ledger.skipped = (JobSkip("notes", "2026-11-26T07:40:00.000Z"),)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason, row.mode) == ("skipped", "you", None)
    assert run(jobs.inbox.pending()) == ()


def test_a_failure_reading_the_skips_ends_the_tick_and_writes_nothing(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    failed = Failure(kind="fatal", effect="none", message="made up", source="test")
    jobs.ledger.skipped = failed
    assert run(jobs.ticker.tick()) == failed
    assert jobs.rows() == ()


def test_a_coding_job_s_brief_asks_for_the_job_s_copy(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY + 'code = "shop"\n')
    started(jobs)
    # The job's copy was discarded once, so its next copy is a new one.
    gone = WorkspaceInfo(
        "w" + "9" * 16,
        "shop",
        "discarded",
        None,
        None,
        None,
        False,
        False,
        "notes",
        None,
    )
    jobs.copies = Failure(kind="unavailable", effect="none", message="x", source="t")
    jobs.at(5)
    # A list that fails puts no brief, and the next tick puts it.
    assert run(jobs.ticker.tick()) == jobs.copies
    assert run(jobs.inbox.pending()) == ()
    jobs.copies = (gone,)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    ask = entry.inbound.workspace
    assert ask is not None and ask.request is not None
    assert ask.workspace_id == job_workspace_id("notes", "shop", None, False, 1)
    assert (ask.request.repo, ask.request.mode, ask.request.job) == (
        "shop",
        "code",
        "notes",
    )


@pytest.mark.parametrize("codes", [True, False])
def test_only_a_coding_job_lets_go_of_its_copy_before_its_brief(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codes: bool
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY + 'code = "shop"\n' * codes)
    started(jobs)
    jobs.at(5)
    with monkeypatch.context() as broken:
        broken.setattr(job_ticker, "let_go_of_the_copy", _not_read)
        done = run(jobs.ticker.tick())
    # The next tick lets it go and puts the brief.
    assert (done == MADE_UP_FAILURE) == codes and len(_waiting(jobs)) == (not codes)
    jobs.tick()
    assert len(_waiting(jobs)) == 1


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


STOOD = Standing(
    headline="Two notes were new.",
    line="",
    next=(),
    due_at="2026-11-26T07:30:00.000Z",
    session_id="s" * 64,
    outside=False,
    kept_here=False,
)


def stand(jobs: Jobs, headline: str) -> None:
    """Say where the made-up job stands, as a run of an earlier day would."""
    if run(jobs.log.read(STOOD.session_id, 0)) == ():
        wrote = _new(History(STOOD.session_id).start(trigger="job"))[:2]
        saved = run(jobs.log.append(STOOD.session_id, wrote, 0))
        assert not isinstance(saved, Failure), saved
    store = SqliteJobStore(opened(jobs.folder / "state.db"))
    standing = dataclasses.replace(STOOD, headline=headline)
    assert run(store.stand("notes", standing)) is None


def test_a_run_and_its_rehearsal_are_told_the_same_of_the_job_s_past(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    stand(jobs, STOOD.headline)
    jobs.at(5)
    jobs.tick()
    (brief,) = _waiting(jobs)
    before = brief.before
    assert before is not None and "Two notes were new." in before.told
    assert jobs.rehearsed_with == before


def test_a_failure_to_read_the_job_s_past_puts_no_brief_and_is_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    with monkeypatch.context() as broken:
        broken.setattr(job_ticker, "came_before", _not_read)
        assert run(jobs.ticker.tick()) == MADE_UP_FAILURE
    assert _waiting(jobs) == [] and jobs.rehearsed == []
    jobs.tick()
    assert len(_waiting(jobs)) == 1


async def _not_read(*_: object) -> Failure:
    return MADE_UP_FAILURE


def test_a_job_kept_here_with_the_local_model_down_is_refused_and_says_so(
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
        "Job diary, due 7:40 AM: not run, because the local model is not answering."
    )


def test_a_job_kept_here_with_no_config_in_use_is_refused_and_says_so(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.local = None
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "no_config")
    assert run(jobs.inbox.pending()) == ()
    due = run(jobs.outbox.due())
    assert not isinstance(due, Failure)
    (notice,) = due
    assert notice.out_id == job_notice_out_id(
        row.session_id or "", row.key, "no_config"
    )
    assert notice.text == (
        "Job diary, due 7:40 AM: not run, because no settings are in use yet:"
        " finish setting Lamplighter up in the app, or type lamplighter config use"
        " at the Mac."
    )


def test_a_kill_after_the_no_config_notice_still_refuses_once_a_config_is_in_use(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.local = None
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
    # A config was put in use while the service was down.
    jobs.local = {"local": jobs.health}
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "no_config")
    assert run(jobs.inbox.pending()) == ()
    due = run(jobs.outbox.due())
    assert not isinstance(due, Failure) and len(due) == 1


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


def by_skill(folder: Path) -> Jobs:
    jobs = Jobs(folder)
    jobs.write(HEAD + EVERY + 'skill = "weekly-report"\n')
    started(jobs)
    jobs.at(5)
    return jobs


def test_a_job_that_works_by_a_skill_names_it_in_its_brief(tmp_path: Path) -> None:
    jobs = by_skill(tmp_path)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [entry.inbound.skill for entry in pending] == ["weekly-report"]


def test_a_job_whose_skill_is_not_in_use_is_not_run_and_says_so(
    tmp_path: Path,
) -> None:
    jobs = by_skill(tmp_path)
    jobs.skills = jobs.skills_here = frozenset({"trips"})
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "skill_missing")
    assert run(jobs.inbox.pending()) == ()
    assert notices(jobs) == [
        "Job notes, due 7:40 AM: not run, because its skill weekly-report is not in"
        " use. Put it back, or change the job."
    ]


def test_a_job_elsewhere_whose_skill_is_kept_here_says_what_to_do(
    tmp_path: Path,
) -> None:
    jobs = by_skill(tmp_path)
    jobs.skills = frozenset({"trips"})
    jobs.tick()
    assert jobs.rows()[0].reason == "skill_missing"
    assert notices(jobs) == [
        "Job notes, due 7:40 AM: not run, because its skill weekly-report can be used"
        " only by models on this Mac. Allow other models on the skill's page, or change"
        " the job."
    ]


def test_a_job_with_a_skill_is_refused_with_no_config_in_use(tmp_path: Path) -> None:
    jobs = by_skill(tmp_path)
    jobs.skills = None
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "no_config")


def test_a_failure_to_read_the_skills_ends_the_tick_and_refuses_nothing(
    tmp_path: Path,
) -> None:
    jobs = by_skill(tmp_path)
    down = Failure(kind="unavailable", effect="none", message="x", source="test")
    jobs.skills = down
    assert run(jobs.ticker.tick()) == down
    assert notices(jobs) == []
    # It starts once the skills can be read.
    jobs.skills = frozenset({"weekly-report"})
    jobs.tick()
    assert len(run(jobs.inbox.pending())) == 1  # type: ignore[arg-type]


def test_a_kill_after_the_skill_s_notice_still_refuses_once_the_skill_is_back(
    tmp_path: Path,
) -> None:
    jobs = by_skill(tmp_path)
    jobs.skills = frozenset()
    move = jobs.ledger.move

    async def killed(*args: Any) -> None | Failure:
        jobs.ledger.move = move  # type: ignore[method-assign]  # one kill only
        raise Killed

    jobs.ledger.move = killed  # type: ignore[method-assign]  # a kill
    with pytest.raises(Killed):
        run(jobs.ticker.tick())
    # The skill was put back while the service was down.
    jobs.skills = frozenset({"weekly-report"})
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "skill_missing")
    assert run(jobs.inbox.pending()) == ()
    assert len(notices(jobs)) == 1


def state_of(jobs: Jobs, key: str) -> tuple[str, str | None]:
    rows = run(jobs.ledger.rows("", 1_000))
    assert not isinstance(rows, Failure)
    (row,) = [row for row in rows if row.key == key]
    return row.state, row.reason


def test_a_job_whose_repository_left_the_settings_is_not_run_and_says_so(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY + 'code = "gone"\n')
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "repo_missing")
    assert run(jobs.inbox.pending()) == ()
    (told,) = notices(jobs)
    assert told.startswith("Job notes, due 7:40 AM: not run, because ")
    assert "gone" in told


def on_a_model(jobs: Jobs, model: str, text: str = HEAD + EVERY) -> Jobs:
    (job,) = jobs_in(text)
    write_jobs(jobs.folder, [dataclasses.replace(job, model=model)])
    started(jobs)
    jobs.at(5)
    return jobs


def test_a_job_with_a_model_of_its_own_starts_while_that_model_is_there(
    tmp_path: Path,
) -> None:
    jobs = on_a_model(Jobs(tmp_path), "frontier")
    jobs.tick()
    assert len(run(jobs.inbox.pending())) == 1  # type: ignore[arg-type]
    assert notices(jobs) == []


def test_a_job_whose_model_is_gone_is_not_run_and_says_so(tmp_path: Path) -> None:
    jobs = on_a_model(Jobs(tmp_path), "made-up-model")
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "model_missing")
    (told,) = notices(jobs)
    assert "made-up-model" in told


def test_a_job_kept_here_never_runs_on_a_model_elsewhere(tmp_path: Path) -> None:
    jobs = on_a_model(Jobs(tmp_path), "frontier", HEAD + PRIVATE)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "model_missing")


def test_a_failure_to_read_the_models_ends_the_tick_and_refuses_nothing(
    tmp_path: Path,
) -> None:
    jobs = on_a_model(Jobs(tmp_path), "frontier")
    jobs.profiles = MADE_UP_FAILURE
    assert run(jobs.ticker.tick()) == MADE_UP_FAILURE
    assert notices(jobs) == []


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
        "Job notes, due 7:40 AM: not run, because it names notes__find, which no"
        " connected app offers now: see Connections in the app."
    ]


def test_a_job_starts_when_a_tool_it_names_was_switched_off_since(
    tmp_path: Path,
) -> None:
    both = 'connector_tools = ["notes__drop", "notes__find"]\n'
    jobs = Jobs(tmp_path, connectors=Connectors(sets=(NOTES,)))
    jobs.write(HEAD + EVERY + both)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1
    assert notices(jobs) == []


def test_a_job_is_refused_when_one_of_its_servers_offers_none_of_its_tools(
    tmp_path: Path,
) -> None:
    both = 'connector_tools = ["mail__read", "notes__find"]\n'
    jobs = Jobs(tmp_path, connectors=Connectors(sets=(NOTES,)))
    jobs.write(HEAD + EVERY + both)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "connector_missing")
    assert "it names mail__read, which" in notices(jobs)[0]


def of_account(server: str, name: str, use: AccountUse = "fits") -> GrantedSet:
    account = Account(server, "notes", "Notes", name, use=use)
    return GrantedSet(server, "Made-up notes.", (f"{server}__find",), account)


def test_a_job_whose_account_you_kept_for_models_here_says_so(
    tmp_path: Path,
) -> None:
    sets = (of_account("notes", "Home", "private"), of_account("notes2", "Work"))
    jobs = Jobs(tmp_path, connectors=Connectors(sets=sets))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "connector_missing")
    assert notices(jobs) == [
        "Job notes, due 7:40 AM: not run, because you use Notes: Home only with a"
        " model on this Mac now. Give the job another account, or use that one in"
        " more chats."
    ]


def test_a_job_that_waits_for_one_of_several_accounts_names_it(tmp_path: Path) -> None:
    held = HeldBackNotices()
    held.say("notes", "Made-up words.")
    sets = (of_account("notes", "Home"), of_account("notes2", "Work"))
    jobs = Jobs(tmp_path, connectors=Connectors(sets=sets, held_back=held))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    assert "because Notes: Home is held back until" in notices(jobs)[-1]


def test_a_job_whose_server_needs_a_sign_in_waits_and_starts_after_it(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("waiting", "sign_in_needed:notes")
    assert run(jobs.inbox.pending()) == () and notices(jobs) == []
    assert jobs.ticker.awaited_accounts == {"notes"}
    # It still waits for it while all work is paused, or you'd be told twice.
    jobs.paused = True
    jobs.tick()
    assert jobs.ticker.awaited_accounts == {"notes"}
    jobs.paused = False
    jobs.at(59)
    jobs.tick()
    # Its provider is asked once of a sign-in, however long the job waits.
    assert len(broker.asked) == 1
    broker.state, broker.made = "fresh", jobs.clock.now()
    jobs.at(1)
    jobs.tick()
    assert state_of(jobs, row.key) == ("running", None)
    assert jobs.ticker.awaited_accounts == frozenset()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    (brief,) = [one.inbound for one in pending]
    assert brief.native_id == row.key
    # It says when it runs, and not when it was due to.
    assert "run at 08:40 as a catch-up" in brief.text


@pytest.mark.parametrize("how", ["paused", "ended", "removed"])
def test_a_job_you_put_off_while_it_waits_never_starts(
    tmp_path: Path, how: str
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    (job,) = jobs_in(HEAD + NAMED)
    over = dataclasses.replace(job, ended_at="2026-11-26T07:41:00.000Z")
    after = {"paused": [paused(job)], "ended": [over], "removed": []}
    write_jobs(tmp_path, after[how])
    broker.state, broker.made = "fresh", jobs.clock.now()
    jobs.at(1)
    jobs.tick()
    assert state_of(jobs, row.key) == ("refused", "called_off")
    assert run(jobs.inbox.pending()) == () and notices(jobs) == []


def test_a_job_paused_while_its_sign_in_is_asked_about_never_starts(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    broker.state, broker.made = "fresh", jobs.clock.now()
    broker.while_asked = lambda: jobs.pause(HEAD + NAMED)
    jobs.at(1)
    jobs.tick()
    assert state_of(jobs, row.key) == ("refused", "called_off")
    assert run(jobs.inbox.pending()) == ()


def test_a_run_by_hand_of_a_paused_job_starts_after_its_sign_in(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.pause(HEAD + NAMED)
    started(jobs)
    row = by_hand(jobs)
    jobs.tick()
    assert state_of(jobs, row.key) == ("waiting", "sign_in_needed:notes")
    broker.state, broker.made = "fresh", jobs.clock.now()
    jobs.at(1)
    jobs.tick()
    assert state_of(jobs, row.key) == ("running", None)


def test_a_job_that_waits_goes_on_waiting_while_the_keychain_is_locked(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    broker.made = Failure("unavailable", "none", "Locked.", "Test")
    broker.state = "unavailable"
    jobs.at(1)
    jobs.tick()
    assert state_of(jobs, row.key) == ("waiting", "sign_in_needed:notes")
    # One that has not waited yet starts, as its call may find it open.
    (tmp_path / "other").mkdir()
    other = Jobs(tmp_path / "other", connectors=signed_in(broker))
    other.write(HEAD + NAMED)
    started(other)
    other.at(5)
    other.tick()
    (row,) = other.rows()
    assert state_of(other, row.key) == ("running", None)


def test_a_job_that_waits_for_a_sign_in_lets_no_later_time_of_it_start(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + EVERY + 'connector_tools = ["notes__find"]\n')
    started(jobs)
    jobs.at(5)
    jobs.tick()
    first = len(jobs.rows())
    jobs.at(65)
    jobs.tick()
    states = [(row.state, row.reason) for row in jobs.rows()]
    assert states.count(("waiting", "sign_in_needed:notes")) == 1
    assert len(states) > first and ("skipped", "overlap") in states


def test_a_job_nobody_signs_in_for_is_refused_when_it_can_no_longer_catch_up(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    # The sign-in must hold through the run from its start: the usual
    # seconds of a run with no limit, and one wait for your yes.
    wait = timedelta(seconds=USUAL_JOB_SECONDS, hours=12)
    assert broker.asked == [("notes", jobs.clock.now() + wait)]
    # A minute before its twelve hours to catch up end, it still waits.
    (first,) = jobs.rows()
    jobs.at(12 * 60 - 1)
    jobs.tick()
    assert state_of(jobs, first.key) == ("waiting", "sign_in_needed:notes")
    assert notices(jobs) == []
    jobs.at(1)
    jobs.tick()
    assert state_of(jobs, first.key) == ("refused", "sign_in_needed")
    assert notices(jobs) == [
        "Job notes, due 7:40 AM: not run, because notes needs you to sign in"
        " again in the app, under Connections, or with"
        " lamplighter connectors sign-in notes."
    ]
    # A job's own limit is the one counted.
    (tmp_path / "short").mkdir()
    short = Jobs(tmp_path / "short", connectors=signed_in(Broker("needs_user")))
    short.write(HEAD + NAMED + "max_seconds = 60\nwait_hours = 1\n")
    started(short)
    short.at(5)
    short.tick()
    asked = short.connectors.broker
    assert isinstance(asked, Broker)
    shorter = timedelta(seconds=60, hours=1)
    assert asked.asked == [("notes", short.clock.now() + shorter)]
    # A coding job's run is capped by `[code]`'s seconds, not the run's.
    (tmp_path / "coding").mkdir()
    coding = Jobs(tmp_path / "coding", connectors=signed_in(Broker("needs_user")))
    coding.write(HEAD + NAMED + 'code = "shop"\nmax_seconds = 1200\n')
    started(coding)
    coding.at(5)
    coding.tick()
    asked = coding.connectors.broker
    assert isinstance(asked, Broker)
    longer = timedelta(seconds=1_200, hours=12)
    assert asked.asked == [("notes", coding.clock.now() + longer)]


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
        "Job notes, due 7:40 AM: not run, because notes is held back until you"
        " review it in the app, under Connections, or with"
        " lamplighter connectors review notes."
    ]
    assert broker.asked == []


def test_a_kill_after_a_sign_in_notice_still_refuses_with_its_reason(
    tmp_path: Path,
) -> None:
    broker = Broker("needs_user")
    jobs = Jobs(tmp_path, connectors=signed_in(broker))
    jobs.write(HEAD + NAMED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    move = jobs.ledger.move

    async def killed(*args: Any) -> None | Failure:
        jobs.ledger.move = move  # type: ignore[method-assign]  # one kill only
        raise Killed

    jobs.ledger.move = killed  # type: ignore[method-assign]  # a kill
    jobs.at(12 * 60)
    with pytest.raises(Killed):
        run(jobs.ticker.tick())
    # You signed in again while the service was down.
    broker.state = "fresh"
    jobs.tick()
    assert state_of(jobs, row.key) == ("refused", "sign_in_needed")
    assert run(jobs.inbox.pending()) == ()
    assert len(notices(jobs)) == 1


CHECKED = EVERY + 'check = "notes-tidy"\n'
WOKEN = EVERY + 'wake_test = "is-new"\n'
SCRIPT = b"#!/bin/sh\nexit 0\n"


def with_check(folder: Path, name: str) -> None:
    (folder / "checks").mkdir(exist_ok=True)
    (folder / "checks" / f"{name}.sh").write_bytes(SCRIPT)


def test_a_claim_keeps_the_hash_of_the_job_s_check_and_runs(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    with_check(tmp_path, "notes-tidy")
    jobs.write(HEAD + CHECKED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert row.state == "running"
    assert row.check_hash == hashlib.sha256(SCRIPT).hexdigest()
    assert row.wake_hash is None
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1


def by_hand(jobs: Jobs) -> OccurrenceRow:
    """Write the row of a run by hand of the notes now, as the press saves it."""
    (job,) = jobs_saved(jobs.folder)
    hashes = check_hashes(jobs.folder, (job,), file_bytes)
    row = by_hand_row(job, hashes, jobs.clock.now(), set())
    assert run(jobs.ledger.record_tick((row,), {}, ())) is None
    return row


def test_a_run_by_hand_is_started_by_the_next_tick_as_a_scheduled_one(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    with_check(tmp_path, "notes-tidy")
    jobs.write(HEAD + CHECKED)
    started(jobs)
    row = by_hand(jobs)
    assert row.check_hash == hashlib.sha256(SCRIPT).hexdigest()
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    assert (entry.inbound.native_id, entry.inbound.sent_at) == (row.key, row.due_at)


def test_a_run_by_hand_whose_check_is_not_there_is_refused_as_a_scheduled_one(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + CHECKED)
    started(jobs)
    row = by_hand(jobs)
    jobs.tick()
    (found,) = (one for one in jobs.rows() if one.key == row.key)
    assert (found.state, found.reason) == ("refused", "check_missing")
    assert run(jobs.inbox.pending()) == ()


@pytest.mark.parametrize(("text", "name"), [(CHECKED, "notes-tidy"), (WOKEN, "is-new")])
def test_a_job_whose_check_is_not_there_is_refused_and_says_so(
    tmp_path: Path, text: str, name: str
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + text)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "check_missing")
    assert run(jobs.inbox.pending()) == ()
    due = run(jobs.outbox.due())
    assert not isinstance(due, Failure)
    (notice,) = due
    assert notice.out_id == job_notice_out_id(
        row.session_id or "", row.key, "check_missing"
    )
    assert notice.text == (
        f"Job notes, due 7:40 AM: not run, because its check {name} is not in the"
        " checks folder, or cannot be read."
    )


def test_a_check_added_after_its_claim_still_leaves_the_row_refused(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + CHECKED)
    started(jobs)
    move = jobs.ledger.move

    async def killed(*args: Any) -> None | Failure:
        jobs.ledger.move = move  # type: ignore[method-assign]  # one kill only
        raise Killed

    jobs.ledger.move = killed  # type: ignore[method-assign]  # a kill
    jobs.at(5)
    with pytest.raises(Killed):
        run(jobs.ticker.tick())
    # The check was added while the service was down: the claim said it
    # was not there, and the notice went out.
    with_check(tmp_path, "notes-tidy")
    jobs.tick()
    first, *_ = sorted(jobs.rows(), key=lambda found: found.due_at)
    assert (first.state, first.reason) == ("refused", "check_missing")
    assert run(jobs.inbox.session_of(JOBS_CHANNEL, first.key)) is None


def test_a_job_kept_here_whose_check_is_gone_says_so_with_the_model_down(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path, up=False)
    jobs.write(HEAD + PRIVATE + 'check = "diary-tidy"\n')
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    # Waiting for the model would not help: the check is still gone after.
    assert (row.state, row.reason) == ("refused", "check_missing")
    assert jobs.health.asked == 0


def test_a_check_that_cannot_be_read_is_told_once_and_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    jobs = Jobs(tmp_path)
    # A folder where the check was cannot be read as one.
    (tmp_path / "checks" / "notes-tidy.sh").mkdir(parents=True)
    jobs.write(HEAD + CHECKED)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    jobs.at(5)
    jobs.tick()
    assert [row.reason for row in jobs.rows()] == ["check_missing"] * 2
    told = [r.getMessage() for r in caplog.records if "notes-tidy.sh" in r.getMessage()]
    assert len(told) == 1


def test_a_job_kept_here_with_the_local_model_up_runs(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    (entry,) = pending
    assert entry.inbound.kept_here


def saved_job(jobs: Jobs) -> ScheduledJob:
    """Give the one job as it is saved now."""
    (job,) = jobs_saved(jobs.folder)
    return job


def test_a_job_whose_run_starts_here_is_kept_here_before_its_brief_goes_in(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.here = {None}
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [entry.inbound.kept_here for entry in pending] == [True]
    (row,) = jobs.rows()
    assert job_of(row).kept_here and saved_job(jobs).kept_here
    # Another main model now changes nothing about what it wrote.
    jobs.here = set()
    jobs.at(5)
    jobs.tick()
    assert all(job_of(each).kept_here for each in jobs.rows())


def test_a_job_given_a_model_elsewhere_while_a_run_here_waited_goes_on_there(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.here = {None}
    # The run is claimed as one kept here, and does not start yet.
    jobs.rehearsal = MADE_UP_FAILURE
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    assert run(jobs.ticker.tick()) == MADE_UP_FAILURE
    elsewhere = dataclasses.replace(saved_job(jobs), model="frontier", kept_here=False)
    write_jobs(jobs.folder, [elsewhere])
    jobs.rehearsal = None
    jobs.tick()
    (row,) = jobs.rows()
    # The run is kept, and the job is not: nothing would let its next one start.
    assert job_of(row).kept_here and not saved_job(jobs).kept_here


def test_a_run_claimed_here_stays_here_when_your_main_model_changes_first(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.here = {None}
    # The tick stops between the claim and the brief, as at a kill.
    jobs.rehearsal = MADE_UP_FAILURE
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    assert run(jobs.ticker.tick()) == MADE_UP_FAILURE
    jobs.here, jobs.rehearsal = set(), None
    jobs.tick()
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [entry.inbound.kept_here for entry in pending] == [True]


def test_a_job_elsewhere_is_not_kept(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    assert not job_of(row).kept_here and not saved_job(jobs).kept_here


def test_with_no_answer_on_where_it_starts_nothing_is_claimed(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.here = MADE_UP_FAILURE
    jobs.at(5)
    assert run(jobs.ticker.tick()) == MADE_UP_FAILURE
    assert jobs.rows() == ()


def test_jobs_kept_here_that_start_in_one_tick_share_one_look_at_the_model(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    model = Health(False)
    jobs.local = {"local": model}
    jobs.write(HEAD + PRIVATE + PRIVATE.replace("diary", "letters"))
    started(jobs)
    jobs.at(5)
    jobs.tick()
    # A model that hangs takes seconds to be called down. Two such waits in
    # one tick would be taken for the Mac waking up.
    assert model.asked == 1
    jobs.at(10)
    jobs.tick()
    assert model.asked == 2


def test_a_model_that_is_away_refuses_no_job_that_is_set_to_another(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.local = {"other": Health(False)}
    jobs.local_of = {"local": {"local": Health(True)}}
    own = PRIVATE.replace("diary", "album") + 'model = "local"\n'
    jobs.write(HEAD + PRIVATE + own)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    # Both start in one tick, and one's answer is not the other's.
    states = {row.key.split("@")[0]: row.reason for row in jobs.rows()}
    assert states == {"diary": "local_model_down", "album": None}


def test_a_job_kept_here_asks_the_local_models_of_its_config_at_its_start(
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


def test_a_job_kept_here_asks_for_the_models_its_own_run_may_call(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path, up=False)
    jobs.write(HEAD + PRIVATE + 'model = "local"\n')
    started(jobs)
    jobs.at(5)
    jobs.tick()
    # It has a model of its own, which is away, so it doesn't start to fail.
    (row,) = jobs.rows()
    assert (row.state, row.reason) == ("refused", "local_model_down")
    assert jobs.asked_for == ["local"]


def test_a_failure_reading_the_local_models_ends_the_tick(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    gone = Failure(kind="unavailable", effect="none", message="Gone.", source="m")
    jobs.local = gone
    jobs.write(HEAD + PRIVATE)
    started(jobs)
    jobs.at(5)
    assert run(jobs.ticker.tick()) == gone
    assert run(jobs.inbox.pending()) == ()


def test_with_no_job_a_tick_writes_nothing(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    assert jobs.rows() == () and notices(jobs) == []


def test_a_run_that_ended_and_was_delivered_settles_ok(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    jobs.at(5)
    jobs.tick()
    (row,) = jobs.rows()
    session = row.session_id or ""
    # The run as the worker would save it, with its reply sent.
    history = History(session).start(trigger="job")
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


def test_a_repair_is_told_what_its_first_attempt_was(tmp_path: Path) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD + EVERY)
    started(jobs)
    stand(jobs, STOOD.headline)
    jobs.at(5)
    jobs.tick()
    (first,) = _waiting(jobs)
    (row,) = jobs.rows()
    session = row.session_id or ""
    history = History(session).start(trigger="job")
    told = user_message_payload(first)
    history.events[2] = dataclasses.replace(history.events[2], payload=told)
    history.request()
    history.reply(TextPart("Done."))
    history.add("check_verdict", verdict_payload(verdict_of("fail"), 0, None))
    history.ready(held=True, repair=True)
    history.end()
    assert not isinstance(run(jobs.log.append(session, _new(history), 0)), Failure)
    # Where the job stands has changed since, and the repair still starts as
    # its first attempt did.
    stand(jobs, "Later.")
    assert run(jobs.ticker.settled(row)) is None
    (_, repair) = _waiting(jobs)
    assert repair.native_id != first.native_id
    assert repair.before == first.before


def _waiting(jobs: Jobs) -> list[Inbound]:
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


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


@pytest.mark.parametrize("by_mail", [False, True])
def test_a_run_is_over_with_its_reply_on_the_mac_while_no_phone_is_paired(
    tmp_path: Path, by_mail: bool
) -> None:
    if by_mail:
        jobs = waits_for_mail(tmp_path)
        mail_came(jobs, "m1")
    else:
        jobs = Jobs(tmp_path)
        jobs.write(HEAD + EVERY)
        started(jobs)
        jobs.at(5)
    jobs.phone_paired = False
    jobs.tick()
    (row,) = jobs.rows()
    assert job_of(row).channel == "telegram"
    session = row.session_id or ""
    history = History(session).start(trigger="job")
    history.request()
    ready = history.ready()
    history.end()
    assert not isinstance(run(jobs.log.append(session, _new(history), 0)), Failure)
    # The reply is saved, and nobody has looked at it yet.
    out_id = out_id_for(session, ready.seq)
    reply = Outbound(out_id=out_id, session_id=session, kind="reply", text="x")
    assert not isinstance(run(jobs.outbox.enqueue(reply)), Failure)
    jobs.tick()
    assert jobs.rows()[0].state == "ok"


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


def test_a_job_s_runs_keep_its_wait(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    settings = job_settings(config, job_row("wait_hours = 3", "max_steps = 7"))
    assert settings.policy.approval_minutes == 180
    assert settings.run == config.run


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


def limits_of(spec: RunSpec) -> RunLimits:
    """Give the limits a spec holds its runs to."""
    return RunLimits(
        spec.max_steps, spec.max_seconds, spec.max_tokens, spec.max_micro_dollars
    )


def test_a_job_s_run_is_held_to_its_own_limits_and_else_to_yours(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))

    def held(yours: RunLimits, *fields: str) -> RunLimits:
        row = job_row(*fields)
        return limits_of(job_spec(config, row, tooling, tooling, "rev", False, yours))

    assert held(NO_LIMITS) == NO_LIMITS
    yours = RunLimits(steps=40, seconds=600, micro_dollars=1_000_000)
    assert held(yours) == yours
    # The job's own holds where it has one, also where it is the higher.
    fields = ("max_steps = 7", "max_dollars = 2.5")
    assert held(yours, *fields) == RunLimits(7, 600, None, 2_500_000)
    assert held(NO_LIMITS, *fields) == RunLimits(7, None, None, 2_500_000)


def test_a_change_of_the_limits_leaves_a_job_s_config_id(tmp_path: Path) -> None:
    # So a run found open after a restart is carried on under the new ones.
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    first, second = (
        job_spec(config, job_row(), tooling, tooling, "rev", False, limits)
        for limits in (NO_LIMITS, RunLimits(steps=3))
    )
    assert first.config_id == second.config_id


def test_a_job_s_run_is_told_which_apps_to_do_without(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    row = job_row('without = ["slack"]')
    spec = job_spec(config, row, tooling, tooling, "rev", False, NO_LIMITS)
    assert spec.go_without == ("slack",)


def test_a_job_you_sent_out_has_your_yes_for_its_own_earlier_runs(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    row = job_row()
    assert (
        job_spec(config, row, tooling, tooling, "rev", False, NO_LIMITS)
    ).own_job_sent_out is None
    job = dataclasses.replace(job_of(row), sent_out_at="2026-11-26T07:00:00.000Z")
    sent = dataclasses.replace(row, job_json=job_json(job))
    spec = job_spec(config, sent, tooling, tooling, "rev", False, NO_LIMITS)
    assert spec.own_job_sent_out == (row.job_id, "2026-11-26T07:00:00.000Z")


def test_a_job_s_run_is_offered_no_sub_run(tmp_path: Path) -> None:
    # Its check sees only its own session's changes, never a child's.
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    assert run_spec(config, tooling, "rev", False).sub_runs != ()
    spec = job_spec(config, job_row(), tooling, tooling, "rev", False, NO_LIMITS)
    assert (spec.sub_runs, spec.site_names) == ((), ())


def test_a_job_s_held_call_lapses_when_its_time_to_catch_up_ends(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    # Due at 07:30, it may catch up for three hours.
    row = job_row("catch_up_hours = 3")
    spec = job_spec(config, row, tooling, tooling, "rev", False, NO_LIMITS)
    assert spec.hold_lapses_at == "2026-11-26T10:30:00.000Z"
    assert run_spec(config, tooling, "rev", False).hold_lapses_at is None


class OneTool(StubTools):
    """The stub tools with only their first entry listed, so a spec tells them apart."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return super().list_tools()[:1]


def expected_of(settings: Config, each: Tooling, kept_here: bool) -> RunSpec:
    """Give the spec of a job's run on these settings and tools."""
    return job_run_spec(
        run_spec(settings, each, "rev", kept_here, max_repairs=MAX_REPAIRS)
    )


def test_a_job_s_run_has_the_tool_that_says_how_the_job_went(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    assert job_spec(
        config, job_row(), tooling, tooling, "rev", False, NO_LIMITS
    ).for_job
    assert not run_spec(config, tooling, "rev", False).for_job


def test_a_job_kept_here_runs_on_the_tools_for_it(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    blobs = InMemoryBlobStore(MOST)
    tooling = tooling_for(config, StubTools(FakeClock()))(blobs)
    kept_tooling = tooling_for(config, OneTool(FakeClock()))(blobs)
    for fields, each, kept_here in (
        ((), tooling, False),
        (("kept_here = true", 'channel = "terminal"'), kept_tooling, True),
    ):
        row = job_row(*fields)
        spec = job_spec(config, row, tooling, kept_tooling, "rev", False, NO_LIMITS)
        settings = job_settings(config, row)
        expected = expected_of(settings, each, kept_here)
        assert (spec.config_id, spec.kept_here) == (expected.config_id, kept_here)
    # A session kept here since keeps the job's run here too.
    row = job_row()
    spec = job_spec(config, row, tooling, kept_tooling, "rev", True, NO_LIMITS)
    settings = job_settings(config, row)
    expected = expected_of(settings, kept_tooling, True)
    assert (spec.config_id, spec.kept_here) == (expected.config_id, True)
    # A job's run may be repaired, so its config id is not a chat's.
    assert spec.max_repairs == MAX_REPAIRS
    chat = run_spec(settings, kept_tooling, "rev", True)
    assert chat.config_id != spec.config_id
    # The two tools differ, so the check above tells them apart.
    ordinary = run_spec(config, tooling, "rev", True)
    assert ordinary.config_id != run_spec(config, kept_tooling, "rev", True).config_id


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
    spec = job_spec(config, row, granted, plain, "rev", False, NO_LIMITS)
    assert spec.connector_sets == ()
    assert (
        spec.config_id == expected_of(job_settings(config, row), plain, False).config_id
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
    spec = job_spec(config, row, granted, plain, "rev", False, NO_LIMITS)
    narrowed = GrantedSet("notes", "Made-up notes.", ("notes__find",))
    assert spec.connector_sets == (narrowed,)
    assert spec.preloaded_sets == ("notes",)
    only = Connectors(sets=(narrowed,), preloaded=("notes",))
    each = dataclasses.replace(plain, connectors=only)
    expected = expected_of(job_settings(config, row), each, False)
    assert spec.config_id == expected.config_id


def test_a_job_s_run_names_its_check_with_the_hash_kept_at_the_claim(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    plain = job_row()
    checked = dataclasses.replace(
        job_row('check = "notes-tidy"'), v=2, check_hash="c" * 64
    )
    claims = job_spec(config, plain, tooling, tooling, "rev", False, NO_LIMITS)
    spec = job_spec(config, checked, tooling, tooling, "rev", False, NO_LIMITS)
    assert claims.check == CLAIMS_REF
    assert spec.check == CheckRef("notes-tidy", "c" * 64)
    # Another check, or another version of it, is another config.
    assert spec.config_id != claims.config_id
    newer = dataclasses.replace(checked, check_hash="d" * 64)
    assert job_spec(
        config, newer, tooling, tooling, "rev", False, NO_LIMITS
    ).config_id not in (
        spec.config_id,
        claims.config_id,
    )


def test_a_session_whose_check_was_missing_still_gets_a_spec(tmp_path: Path) -> None:
    # The row was refused, but your reply to its notice runs in its session.
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    refused = dataclasses.replace(
        job_row('check = "notes-tidy"'),
        v=2,
        check_hash="missing",
        state="refused",
        reason="check_missing",
    )
    assert job_spec(
        config, refused, tooling, tooling, "rev", False, NO_LIMITS
    ).check == (CLAIMS_REF)


def test_a_job_s_run_names_its_wake_test_with_the_hash_kept_at_the_claim(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    woken = dataclasses.replace(
        job_row('wake_test = "notes-new"'), v=2, wake_hash="b" * 64
    )
    spec = job_spec(config, woken, tooling, tooling, "rev", False, NO_LIMITS)
    plain = job_spec(config, job_row(), tooling, tooling, "rev", False, NO_LIMITS)
    assert spec.wake == CheckRef("notes-new", "b" * 64)
    assert plain.wake is None
    # It decides whether a run starts, not how a run behaves.
    assert spec.config_id == plain.config_id
    # A row whose test was missing is refused, and so has no test to run.
    missing = dataclasses.replace(woken, wake_hash="missing", state="refused")
    assert (
        job_spec(config, missing, tooling, tooling, "rev", False, NO_LIMITS).wake
        is None
    )


def test_a_job_that_wakes_on_page_changes_names_its_pages_in_order(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    pages = 'wake_on_change = ["https://example.com/b", "https://example.com/a"]'
    row = job_row(pages)
    spec = job_spec(config, row, tooling, tooling, "rev", False, NO_LIMITS)
    plain = job_spec(config, job_row(), tooling, tooling, "rev", False, NO_LIMITS)
    urls = ("https://example.com/b", "https://example.com/a")
    assert spec.wake == WakePages(urls, told_text(job_of(row)), None)
    assert spec.config_id == plain.config_id


def test_a_rehearsal_s_row_is_built_from_the_jobs_the_next_tick_takes(
    tmp_path: Path,
) -> None:
    jobs = Jobs(tmp_path)
    jobs.write(HEAD)
    started(jobs)
    key = f"notes@{jobs.clock.wall.strftime('%Y-%m-%dT%H:%M:%SZ')}#rehearsal"
    assert run(jobs.ticker.rehearsal_row(key)) is None
    # A job saved since the last tick is rehearsed at once.
    jobs.write(HEAD + EVERY)
    row = run(jobs.ticker.rehearsal_row(key))
    assert isinstance(row, OccurrenceRow)
    assert (row.key, row.job_id) == (key, "notes")
    assert row.session_id == rehearsal_session_id(key)
    # Reading it saved nothing.
    assert jobs.rows() == ()


def test_a_job_with_a_model_of_its_own_runs_on_it(tmp_path: Path) -> None:
    config = loaded(tmp_path, with_local())
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))

    def first_model(row: OccurrenceRow) -> str:
        spec = job_spec(config, row, tooling, tooling, "rev", False, NO_LIMITS)
        return spec.routes[-1].models[0]

    row = job_row()
    own = dataclasses.replace(job_of(row), model="local")
    assert first_model(row) == "frontier"
    assert first_model(dataclasses.replace(row, job_json=job_json(own))) == "local"


MAIL_HERE = ("post-room", "gmail")
MAIL_SET = GrantedSet("gmail", "Made-up mail.", ("gmail__get_message",))


def waits_for_mail(tmp_path: Path, *also: AtTimes) -> Jobs:
    """Give a ticker whose one job new email starts, after its first tick."""
    jobs = Jobs(tmp_path, connectors=Connectors(sets=(MAIL_SET,)))
    write_jobs(tmp_path, (mail_job(also=also),))
    return started(jobs)


def mail_came(jobs: Jobs, *ids: str) -> None:
    """Have the watch find these from the job's saved mark, and nothing after."""
    marks = run(jobs.ledger.mail_marks())
    assert not isinstance(marks, Failure)
    upto = dataclasses.replace(marks[MAIL_HERE], place=ids[-1])
    jobs.mail[MAIL_HERE] = MailLook(marks[MAIL_HERE], (), NewMail(ids, 0, upto))


def briefs(jobs: Jobs) -> list[Inbound]:
    pending = run(jobs.inbox.pending())
    assert not isinstance(pending, Failure)
    return [each.inbound for each in pending]


def test_new_email_starts_one_run_told_of_its_ids(tmp_path: Path) -> None:
    jobs = waits_for_mail(tmp_path)
    jobs.at(5)
    mail_came(jobs, "m1", "m2")
    jobs.tick()
    (row,) = jobs.rows()
    assert row.key.endswith("#mail") and row.state == "running"
    (brief,) = briefs(jobs)
    assert brief.native_id == row.key
    assert "because new email came. New messages in gmail, oldest first" in brief.text
    assert "by id: m1, m2." in brief.text
    # The mark moved with the row, so the same find starts nothing more.
    jobs.at(5)
    jobs.tick()
    jobs.at(5)
    jobs.tick()
    assert len(jobs.rows()) == 1


def test_a_run_that_new_email_starts_here_is_kept_here(tmp_path: Path) -> None:
    jobs = waits_for_mail(tmp_path)
    jobs.here = {None}
    jobs.at(5)
    mail_came(jobs, "m1")
    jobs.tick()
    (row,) = jobs.rows()
    (brief,) = briefs(jobs)
    assert job_of(row).kept_here and saved_job(jobs).kept_here and brief.kept_here


def test_the_watch_is_told_which_jobs_could_start(tmp_path: Path) -> None:
    jobs = waits_for_mail(tmp_path)
    assert jobs.could_start == {"post-room"}
    jobs.at(5)
    mail_came(jobs, "m1")
    jobs.tick()
    jobs.at(5)
    jobs.tick()
    # Its run is open, so its next mail waits, whatever else is wrong.
    assert jobs.could_start == frozenset()


def test_a_watch_that_fails_ends_the_tick_and_starts_nothing(tmp_path: Path) -> None:
    jobs = waits_for_mail(tmp_path)
    jobs.at(5)
    mail_came(jobs, "m1")
    jobs.mail_fails = Failure("unavailable", "none", "The drive is full.", "test")
    assert run(jobs.ticker.tick()) == jobs.mail_fails
    assert jobs.rows() == ()


def test_the_spec_of_a_run_says_whether_new_email_started_it(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(MOST))
    row = job_row()
    by_mail = dataclasses.replace(row, mail=(ArrivedMail("gmail", ("m1",)),))

    def spec_of(row: OccurrenceRow) -> RunSpec:
        return job_spec(config, row, tooling, tooling, "rev", False, NO_LIMITS)

    assert spec_of(by_mail).started_by_mail and not spec_of(row).started_by_mail


def test_mail_that_comes_while_a_run_is_open_starts_the_next_after_it(
    tmp_path: Path,
) -> None:
    jobs = waits_for_mail(tmp_path)
    jobs.at(5)
    mail_came(jobs, "m1")
    jobs.tick()
    mail_came(jobs, "m2")
    jobs.at(5)
    jobs.tick()
    (first,) = jobs.rows()
    at = jobs.rows()[0].claimed_at
    assert run(jobs.ledger.move(first.key, "ok", None, at)) is None
    jobs.tick()
    assert [each.mail[0].ids for each in jobs.rows()] == [("m2",), ("m1",)]


def test_a_job_due_at_the_moment_mail_comes_has_one_run_first(tmp_path: Path) -> None:
    # The clock starts at 07:35:12, and the job has a time at 07:40.
    jobs = waits_for_mail(tmp_path, AtTimes(("07:40",)))
    jobs.at(5)
    mail_came(jobs, "m1")
    jobs.tick()
    (row,) = jobs.rows()
    assert row.key == "post-room@2026-11-26T07:40:00Z" and row.mail == ()
    marks = run(jobs.ledger.mail_marks())
    assert not isinstance(marks, Failure) and marks[MAIL_HERE].place is None


def test_a_kill_at_the_tick_s_write_loses_no_mail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = waits_for_mail(tmp_path)
    jobs.at(5)
    mail_came(jobs, "m1")

    async def killed(*given: object) -> None:
        raise Killed

    with monkeypatch.context() as cut:
        cut.setattr(jobs.ledger, "record_tick", killed)
        with pytest.raises(Killed):
            jobs.tick()
    assert jobs.rows() == ()
    jobs.tick()
    assert len(briefs(jobs)) == 1


def test_a_look_waits_for_what_a_run_would_wait_for(tmp_path: Path) -> None:
    jobs = waits_for_mail(tmp_path)
    (job,) = jobs_saved(tmp_path)
    assert run(jobs.ticker.why_not_now(job)) is None
    broker = Broker("needs_user")
    jobs.connectors = Connectors(
        sets=(MAIL_SET,), broker=broker, signed_in=frozenset({"gmail"})
    )
    found = run(jobs.ticker.why_not_now(job))
    assert isinstance(found, tuple) and found[0] == "sign_in_needed:gmail"
    jobs.connectors = Connectors()
    found = run(jobs.ticker.why_not_now(job))
    assert isinstance(found, tuple) and found[0] == "connector_missing"
    # Asking writes nothing and tells nobody.
    assert jobs.rows() == () and notices(jobs) == []
