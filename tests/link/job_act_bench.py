"""A link whose jobs acts save to a store on one file, for the tests of each act."""

import asyncio
import dataclasses
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteArtifactLibrary,
    SqliteChangeStore,
    SqliteEventLog,
    SqliteFindingStore,
    SqliteJobLedger,
    SqliteJobStore,
)
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.link import (
    ACTS,
    ActRunner,
    JobsParts,
    LinkContext,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.models import ModelsParts
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import Failure, OccurrenceRow, RolloutLedger, ScheduledJob
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    JobArrangeParams,
    JobEndParams,
    JobKeepOnParams,
    JobPauseParams,
    JobPutBackParams,
    JobResumeParams,
    JobRunNowParams,
    JobSkipParams,
    JobUntellParams,
    JobUseModelParams,
    JobWatchAgainParams,
    Status,
)
from scripts.made_up_jobs import set_jobs
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.link.version_kit import put_in_use, version_stores
from tests.saved_jobs_kit import job_saved
from tests.schedule_kit import NO_REPOS
from tests.settings_text import GOOD
from tests.sqlite.helpers import opened

LIMIT = 200_000
_PARAMS: dict[str, Any] = {
    "job.run_now": JobRunNowParams,
    "job.skip": JobSkipParams,
    "job.pause": JobPauseParams,
    "job.end": JobEndParams,
    "job.keep_on": JobKeepOnParams,
    "job.resume": JobResumeParams,
    "job.use_model": JobUseModelParams,
    "job.put_back": JobPutBackParams,
    "job.arrange": JobArrangeParams,
    "job.untell": JobUntellParams,
    "job.watch_again": JobWatchAgainParams,
}


@dataclasses.dataclass
class JobActBench:
    """The act runner of a link with the jobs wired, on a store in `folder`."""

    connection: sqlite3.Connection
    clock: FakeClock
    ledger: SqliteJobLedger
    acts: SqliteActStore
    runner: ActRunner
    version: VersionStores

    def press(
        self, call: str, request_id: str = "req-1", **params: Any
    ) -> JsonObject | Refusal | Failure:
        record = _PARAMS[call](request_id=request_id, **params)
        return asyncio.run(self.runner.run(call, record, "made-up client"))

    def answered(
        self, call: str, request_id: str = "req-1", **params: Any
    ) -> JsonObject:
        found = self.press(call, request_id, **params)
        assert isinstance(found, dict), found
        return found

    def refused(self, call: str, request_id: str = "req-1", **params: Any) -> Refusal:
        found = self.press(call, request_id, **params)
        assert isinstance(found, Refusal), found
        return found

    def job(self, job_id: str) -> ScheduledJob:
        return job_saved(self.connection, job_id)

    def unsettled(self) -> tuple[OccurrenceRow, ...]:
        found = asyncio.run(self.ledger.unsettled())
        assert not isinstance(found, Failure), found
        return found


async def _no_status() -> Status | Failure:
    raise AssertionError("no jobs act reads the status")


def job_act_bench(
    folder: Path,
    jobs: Sequence[ScheduledJob],
    rollout: RolloutLedger | None = None,
    settings: str | None = None,
    keys: tuple[str, ...] = ("anthropic",),
) -> JobActBench:
    """Give a bench whose store in `folder` holds `jobs`; close its connection.

    `rollout` says which config is in use, none when it is not given.
    `settings` are the settings in use, none when they are not given. `keys`
    are the providers whose key is held.
    """
    connection = opened(folder / "state.db")
    asyncio.run(set_jobs(connection, jobs))
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    ledger = SqliteJobLedger(connection)
    hub = SignalHub()
    in_use = InMemoryRolloutLedger() if rollout is None else rollout
    parts = JobsParts(
        ledger,
        SqliteJobStore(connection),
        folder,
        NO_REPOS,
        in_use,
        SqliteChangeStore(connection),
        SqliteFindingStore(connection),
    )
    version = version_stores(folder / "version", settings or GOOD)
    if settings is not None:
        put_in_use(version)
    models = ModelsParts(health=dict, down=dict, has_key=keys.__contains__)
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts(
            [parts, version, models, ArtifactParts(SqliteArtifactLibrary(connection))]
        ),
    )
    acts = SqliteActStore(connection, clock, LIMIT)
    runner_parts = RunnerParts(
        acts=acts,
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, runner_parts, ACTS, LEVELS)
    return JobActBench(connection, clock, ledger, acts, runner, version)
