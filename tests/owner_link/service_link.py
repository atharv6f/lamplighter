"""The link service as the running service builds it, over in-memory stores.

The laws reach it through the same port as the fake. It offers every built
capability, where the service offers the listed ones, so a law can call a
handler whose need is not built yet. Its world moves the service's own
parts: the jobs file's reading, and safe mode.
"""

import asyncio
import dataclasses
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.link import (
    ACTS,
    ActRunner,
    HelloFacts,
    LinkContext,
    LinkService,
    RunnerParts,
    SignalHub,
    built_capabilities,
)
from lamplighter.app.service_status import StatusParts, link_status
from lamplighter.core import (
    DailyCaps,
    DayCaps,
    Held,
    JobSessions,
    OpenQuestions,
    ReadySessions,
    Sender,
)
from lamplighter.core.jobs_reading import NO_JOBS, JobsReading
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.core.sender import SenderParts
from lamplighter.ports import ActChange, Channel, Failure, SavedAct
from lamplighter.ports.owner_records import OwnerFacts, Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.owner_link.fake import CODE_REVISION
from tests.owner_link.own_parts import own_parts_on

UP_SINCE = datetime(2026, 11, 26, 7, 0, tzinfo=UTC)
# Where the service says it writes its log.
SERVICE_LOG = "~/Library/Logs/Lamplighter/made-up/service.log"


@dataclass
class ServiceWorld:
    """What the service's parts hold that a law moves."""

    jobs: JobsReading = NO_JOBS
    safe: bool = False

    def jobs_file_broke(self, problem: str) -> None:
        """The jobs ticker read a version of the file that fails."""
        self.jobs = JobsReading(in_force=None, problem=problem, failing_hash="0" * 64)

    def safe_mode_began(self) -> None:
        """The service started in safe mode."""
        self.safe = True


class NoActsSaved:
    """The act store of a link that offers no act yet. Satisfies ActStore.

    No handler of an act is built, so the gates refuse every act before the
    runner reaches its store; a call here is a test's bug.
    """

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        raise AssertionError("this link offers no act")

    async def note(self, act: SavedAct) -> int | Failure:
        raise AssertionError("this link offers no act")

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        raise AssertionError("this link offers no act")

    async def drop_before(self, at: str) -> int | Failure:
        raise AssertionError("this link offers no act")


def runner_without_acts(context: LinkContext) -> ActRunner:
    """Give the act runner of a link that offers no act yet."""
    clock = FakeClock()
    parts = RunnerParts(
        acts=NoActsSaved(),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    return ActRunner(context, parts, ACTS, LEVELS)


def _no_channel(channel: str, session_id: str) -> Channel | None:
    del channel, session_id
    return None


def service_link(world: ServiceWorld) -> LinkService:
    """Give the link service over fresh stores, reading `world` at each call."""
    loop = in_memory(ModelByRequest(in_order()))
    channels = ReplyPlaces(loop.log, JobSessions(InMemoryJobLedger()))
    parts = StatusParts(
        log=loop.log,
        inbox=loop.inbox,
        outbox=loop.outbox,
        places=channels,
        clock=loop.clock,
        zone=lambda: ZoneInfo("UTC"),
        caps=DailyCaps(
            loop.log, loop.clock, Held(DayCaps(3_000_000, 100)), lambda: ZoneInfo("UTC")
        ),
        readies=(ReadySessions(), ReadySessions()),
        questions=OpenQuestions(),
        sender=Sender(
            SenderParts(loop.outbox, loop.log, loop.clock, channels, _no_channel)
        ),
        up_since=UP_SINCE,
        telegram=None,
        heartbeat=None,
        health=None,
        jobs=NO_JOBS,
        unused_copies=0,
        paused_since=None,
    )

    settings = settings_parts()

    async def status() -> Status | Failure:
        now = dataclasses.replace(parts, jobs=world.jobs)
        keep_here = settings.held.get().keep_here
        return await link_status(
            now, world.safe, reading=False, keep_here=keep_here, log=SERVICE_LOG
        )

    facts = HelloFacts(
        role="service",
        code_revision=CODE_REVISION,
        owner=lambda: OwnerFacts(zone=None, phone_paired=False),
        other_version="The service runs a different version of this program.",
    )
    hub = SignalHub()
    context = LinkContext(
        log=loop.log,
        status=status,
        inbox=loop.inbox,
        feed=quiet_feed(loop.log),
        signals=hub,
        ahead=lambda: {},
        outbox=loop.outbox,
        places=channels,
        clock=loop.clock,
        settings=settings,
        operations=no_long_work(hub),
        own=own_parts_on(loop),
    )
    runner = runner_without_acts(context)
    return LinkService(context, facts, built_capabilities(), runner)
