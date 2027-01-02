"""A link with the jobs wired, on a log, a run ledger and a caught-up feed."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryRolloutLedger,
)
from lamplighter.app.link import JobsParts, LinkContext, OwnParts, SignalHub
from lamplighter.app.link.handlers import MARKS
from lamplighter.app.owner import Owner
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    JOBS_CHANNEL,
    Event,
    Evidence,
    Failure,
    FindingStore,
    JobStore,
    JsonValue,
    OccurrenceRow,
    OccurrenceState,
    ScheduledJob,
)
from lamplighter.ports.owner_records import AttentionEntry, Status
from lamplighter.ports.verdict import CheckOutcome, CheckVerdict
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed, save_made
from tests.link.made_events import Log
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.no_changes import NoChanges
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import NO_REPOS, job, utc
from tests.skipping_ledger import SkippingLedger
from tests.watch_kit import NoFindings

LIMIT = 200_000
NOTES = job("notes", every_minutes=60)
PAGE_WATCH = dataclasses.replace(
    job("page-watch", every_minutes=30), kept_here=True, channel="terminal"
)


def claimed(found: ScheduledJob, at: str) -> OccurrenceRow:
    instant = utc(at)
    facts = facts_of(found, {}, instant)
    return facts.claimed(instant, "on_time")


def skipped(found: ScheduledJob, at: str) -> OccurrenceRow:
    instant = utc(at)
    facts = facts_of(found, {}, instant)
    return facts.skipped(instant, "collapsed")


@dataclasses.dataclass
class JobsBench:
    """A link on a log, a ledger and a caught-up feed, with the jobs wired."""

    log: InMemoryEventLog = dataclasses.field(
        default_factory=lambda: InMemoryEventLog({}, LIMIT)
    )
    ledger: SkippingLedger = dataclasses.field(default_factory=SkippingLedger)
    # The saved jobs, none to start with.
    saved: JobStore = dataclasses.field(default_factory=store_of)
    # The store's folder, which holds the checks, and which config is in use.
    folder: Path = Path("made-up-store")
    rollout: InMemoryRolloutLedger = dataclasses.field(
        default_factory=InMemoryRolloutLedger
    )
    # What the checks among the jobs found.
    findings: FindingStore = dataclasses.field(default_factory=NoFindings)
    owner: Owner = dataclasses.field(default_factory=Owner)
    clock: FakeClock = dataclasses.field(default_factory=FakeClock)
    # What the status gives, and what needs you, when a read asks.
    status: Status | None = None
    needs_you: Sequence[AttentionEntry] = ()
    made: dict[str, Log] = dataclasses.field(default_factory=dict[str, Log])
    started: int = 0
    newest: dict[str, str] = dataclasses.field(default_factory=dict[str, str])

    def write(self, *rows: OccurrenceRow) -> None:
        assert asyncio.run(self.ledger.record_tick(rows, {}, ())) is None

    def ran(self, row: OccurrenceRow, *triggers: str, **more: JsonValue) -> None:
        """Save a run started by each trigger, after the session's start.

        `more` goes into each run's start, such as the config it ran on.
        """
        assert row.session_id is not None
        made = self.made.get(row.session_id)
        events: list[Event] = []
        if made is None:
            made = self.made[row.session_id] = Log(session=row.session_id)
            events.append(made.started(channel=JOBS_CHANNEL))
        for trigger in triggers:
            self.started += 1
            run_id = f"{row.job_id}-run-{self.started}"
            self.newest[row.session_id] = run_id
            events.append(made.run(run_id, trigger=trigger, **more))
        asyncio.run(save_made(self.log, *events))

    def judged(self, row: OccurrenceRow, outcome: CheckOutcome) -> None:
        """Save the check's verdict on the newest run of the row's session."""
        assert row.session_id is not None
        verdict = CheckVerdict(
            outcome=outcome,
            strength="necessary_only",
            measured="none",
            evidence=(Evidence(kind="note", text="Made-up note."),),
            check_id="made-up-check",
            check_hash="b" * 64,
            tainted=False,
        )
        made = self.made[row.session_id]
        payload = verdict_payload(verdict, 0, None)
        event = made.in_run(CHECK_VERDICT, payload, run_id=self.newest[row.session_id])
        asyncio.run(save_made(self.log, event))

    def move(self, row: OccurrenceRow, state: OccurrenceState, at: str) -> None:
        assert asyncio.run(self.ledger.move(row.key, state, None, at)) is None

    def context(self) -> LinkContext:
        head = asyncio.run(self.log.head())
        assert isinstance(head, int)
        hub = SignalHub()
        parts = JobsParts(
            self.ledger,
            self.saved,
            self.folder,
            NO_REPOS,
            self.rollout,
            NoChanges(),
            self.findings,
        )

        async def status() -> Status | Failure:
            assert self.status is not None, "this read asks for no status"
            return self.status

        async def needs_you(context: LinkContext) -> Sequence[AttentionEntry]:
            return self.needs_you

        return LinkContext(
            log=self.log,
            status=status,
            inbox=InMemoryInbox(LIMIT),
            feed=quiet_feed(self.log, place=head),
            signals=hub,
            ahead=lambda: {},
            **vars(outbox_parts(self.log, self.clock)),
            settings=settings_parts(owner=self.owner),
            operations=no_long_work(hub),
            marks=MARKS,
            attention=(needs_you,),
            own=OwnParts([parts]),
        )
