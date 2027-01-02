"""Made-up jobs, runs and accounts for the tests of the tools a chat has on jobs."""

import asyncio
import dataclasses
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteJobStore
from lamplighter.app.job_tools_parts import JobToolsParts, skill_not_in_use
from lamplighter.app.send_places import FindPlaces
from lamplighter.core.event_types import REPLY_READY, RUN_END, TOOL_RESULT
from lamplighter.core.kept_artifact import NO_SUCH
from lamplighter.core.model_called import NamedModel
from lamplighter.ports import (
    ArtifactHead,
    Asker,
    Event,
    OccurrenceRow,
    ScheduledJob,
    job_hash,
    job_json,
    job_session_id,
    utc_text,
)
from scripts.made_up_jobs import jobs_in, set_jobs
from tests.any_page import a_page
from tests.fake_clock import FakeClock
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.no_places import no_places
from tests.saved_jobs_kit import job_saved, jobs_on
from tests.sqlite.helpers import opened

ZONE = "America/Los_Angeles"
ACCOUNTS = {"mail": ("mail__draft", "mail__find"), "notes": ("notes__find",)}
MODELS = (
    NamedModel("frontier", "Claude Opus 5.6"),
    NamedModel("quick", "Claude Haiku 5.5"),
    NamedModel("local", "Qwen4 35B"),
)
JOBS = f"""
zone = "{ZONE}"

[[jobs]]
id = "morning-mail"
times = ["08:30"]
days = ["mon", "fri"]
brief = "Say which mail needs a reply. Leave out newsletters."
connector_tools = ["mail__draft", "mail__find"]

[[jobs]]
id = "tide-watch"
every_minutes = 30
brief = "Say when the made-up tide turns."

[[jobs]]
id = "old-letters"
times = ["21:00"]
brief = "Sort the made-up letters."
kept_here = true
channel = "mac"
"""


class JobsBench:
    """A store with made-up jobs, a ledger and a log, and the parts on them.

    It is Wednesday 2026-11-25 23:35 in the zone of the jobs.
    """

    def __init__(self, store: Path, text: str = JOBS) -> None:
        self.store = store
        self.accounts: dict[str, tuple[str, ...]] = dict(ACCOUNTS)
        # Those only a kept job may use.
        self.kept_accounts: dict[str, tuple[str, ...]] = {}
        # The models on this Mac, with None when your main one is.
        self.here: set[str | None] = set()
        self.phone_paired = True
        self.skills = {"weekly-report", "trips"}
        self.pages = {"a-0123456789ab"}
        self.places: FindPlaces = no_places
        self.clock = FakeClock()
        self.ledger = InMemoryJobLedger()
        self.log = InMemoryEventLog({}, 1_000_000)
        self.connection = opened(store / "state.db")
        self.saved = SqliteJobStore(self.connection)
        self.save(*jobs_in(text))

    def parts(self, asker: Asker = "run") -> JobToolsParts:
        return JobToolsParts(
            folder=self.store,
            saved=self.saved,
            ledger=self.ledger,
            log=self.log,
            clock=self.clock,
            account_tools=lambda kept_here: (
                self.accounts | self.kept_accounts if kept_here else self.accounts
            ),
            skill_problem=self.skill_problem,
            page_to_keep=self.page_to_keep,
            places=self.places,
            asker=asker,
            starts_here=self.starts_here,
            models=self.models,
            phone_paired=lambda: self.phone_paired,
        )

    async def models(self) -> tuple[NamedModel, ...]:
        """Give the models a job can be given."""
        return MODELS

    async def starts_here(self, model: str | None) -> bool:
        """Say whether a job with this model starts on this Mac: `self.here` do."""
        return model in self.here

    async def skill_problem(self, name: str, kept_here: bool) -> str | None:
        del kept_here
        return skill_not_in_use(name, self.skills)

    async def page_to_keep(
        self, artifact_id: str, kept_here: bool
    ) -> ArtifactHead | str:
        if artifact_id in self.pages:
            return a_page(artifact_id, kept_here)
        return NO_SUCH.format(id=artifact_id)

    def save(self, *jobs: ScheduledJob) -> None:
        """Make these all the jobs there are."""
        asyncio.run(set_jobs(self.connection, jobs))

    def jobs(self) -> tuple[ScheduledJob, ...]:
        return jobs_on(self.connection)

    def job(self, job_id: str) -> ScheduledJob:
        return job_saved(self.connection, job_id)

    def row(self, job_id: str, day: int, **fields: object) -> OccurrenceRow:
        """Save the row of a run due at 08:30 of a day of November, and give it."""
        due = utc_text(datetime(2026, 11, day, 16, 30, tzinfo=UTC))
        key = f"{job_id}@{due[:19]}Z"
        text = job_json(self.job(job_id))
        row = OccurrenceRow(
            key=key,
            job_id=job_id,
            due_at=due,
            state="running",
            reason=None,
            mode="on_time",
            session_id=job_session_id(key),
            deliver_to="telegram",
            job_hash=job_hash(text),
            job_json=text,
            claimed_at=due,
            ended_at=None,
        )
        asyncio.run(self.ledger.record_tick((row,), {}, ()))
        return dataclasses.replace(row, **fields)  # type: ignore[arg-type]

    def ended(self, row: OccurrenceRow, state: str, reason: str | None = None) -> None:
        """Settle the row, as the ticker does once its run has ended."""
        moved = self.ledger.move(row.key, state, reason, row.due_at)  # type: ignore[arg-type]
        assert asyncio.run(moved) is None

    def said(
        self,
        row: OccurrenceRow,
        text: str,
        trigger: str = "job",
        read_outside: bool = False,
        kept_here: bool = False,
        ending: str | None = None,
    ) -> None:
        """Save a run in the row's session that replied `text`.

        `ending` is how the run said the job went, if it did.
        """
        assert row.session_id is not None
        log = Log(session=row.session_id)
        events: list[Event] = [
            log.started(),
            log.run(trigger=trigger, kept_here=kept_here),
        ]
        if read_outside:
            events.append(log.in_run(TOOL_RESULT, {"tainted": True}))
        events.append(log.in_run(REPLY_READY, {"text": text}))
        how = None if ending is None else {"ending": ending, "headline": "Made up."}
        events.append(log.in_run(RUN_END, {"job_ending": how}))
        asyncio.run(save_made(self.log, *events))
