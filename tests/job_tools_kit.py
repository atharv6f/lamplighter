"""Made-up jobs, runs and accounts for the tests of the tools a chat has on jobs."""

import asyncio
import dataclasses
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryJobLedger
from lamplighter.app.job_tools_parts import JobToolsParts, skill_not_in_use
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.core.event_types import REPLY_READY, RUN_END, TOOL_RESULT
from lamplighter.ports import (
    Asker,
    Event,
    Failure,
    JobsFile,
    OccurrenceRow,
    ScheduledJob,
    job_hash,
    job_json,
    job_session_id,
    read_jobs_file,
    utc_text,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import save_made
from tests.link.made_events import Log

REPOS = None
ZONE = "America/Los_Angeles"
ACCOUNTS = {"mail": ("mail__draft", "mail__find"), "notes": ("notes__find",)}
JOBS = f"""# Made-up jobs.
v = 1
zone = "{ZONE}"

[[jobs]]
id = "morning-mail"
times = ["08:30"]
days = ["mon", "fri"]
brief = "Say which mail needs a reply. Leave out newsletters."
connector_tools = ["mail__draft", "mail__find"]

[[jobs]]
id = "tide-watch"  # by hand
every_minutes = 30
brief = "Say when the made-up tide turns."

[[jobs]]
id = "old-letters"
times = ["21:00"]
brief = "Sort the made-up letters."
private = true
channel = "mac"
"""


class JobsBench:
    """A store with made-up jobs, a ledger and a log, and the parts on them.

    It is Wednesday 2026-11-25 23:35 in the zone of the jobs.
    """

    def __init__(self, store: Path, text: str | None = JOBS) -> None:
        self.store = store
        self.accounts: dict[str, tuple[str, ...]] = dict(ACCOUNTS)
        # Those only a private job may use.
        self.private_accounts: dict[str, tuple[str, ...]] = {}
        self.skills = {"weekly-report", "trips"}
        self.clock = FakeClock()
        self.ledger = InMemoryJobLedger()
        self.log = InMemoryEventLog({}, 1_000_000)
        if text is not None:
            (store / JOBS_FILE).write_text(text)

    def parts(self, asker: Asker = "run") -> JobToolsParts:
        return JobToolsParts(
            folder=self.store,
            repos=REPOS,
            ledger=self.ledger,
            log=self.log,
            clock=self.clock,
            account_tools=lambda private: (
                self.accounts | self.private_accounts if private else self.accounts
            ),
            skill_problem=self.skill_problem,
            asker=asker,
        )

    async def skill_problem(self, name: str) -> str | None:
        return skill_not_in_use(name, self.skills)

    def text(self) -> str:
        return (self.store / JOBS_FILE).read_text()

    def jobs(self) -> JobsFile:
        found = read_jobs_file(self.text().encode(), REPOS)
        assert not isinstance(found, Failure), found
        return found

    def job(self, job_id: str) -> ScheduledJob:
        return next(job for job in self.jobs().jobs if job.id == job_id)

    def row(self, job_id: str, day: int, **fields: object) -> OccurrenceRow:
        """Save the row of a run due at 08:30 of a day of November, and give it."""
        due = utc_text(datetime(2026, 11, day, 16, 30, tzinfo=UTC))
        key = f"{job_id}@{due[:19]}Z"
        text = job_json(self.job(job_id), ZONE)
        row = OccurrenceRow(
            key=key,
            job_id=job_id,
            due_at=due,
            state="running",
            reason=None,
            mode="on_time",
            session_id=job_session_id(key),
            deliver_to="telegram",
            jobs_hash="a" * 64,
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
        private: bool = False,
        ending: str | None = None,
    ) -> None:
        """Save a run in the row's session that replied `text`.

        `ending` is how the run said the job went, if it did.
        """
        assert row.session_id is not None
        log = Log(session=row.session_id)
        events: list[Event] = [log.started(), log.run(trigger=trigger, private=private)]
        if read_outside:
            events.append(log.in_run(TOOL_RESULT, {"tainted": True}))
        events.append(log.in_run(REPLY_READY, {"text": text}))
        how = None if ending is None else {"ending": ending, "headline": "Made up."}
        events.append(log.in_run(RUN_END, {"job_ending": how}))
        asyncio.run(save_made(self.log, *events))
