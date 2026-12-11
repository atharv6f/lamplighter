"""The link service as the running service builds it, over in-memory stores.

The laws reach it through the same port as the fake. It offers every built
capability, where the service offers the listed ones, so a law can call a
handler whose need is not built yet. Its world moves the service's own
parts: the jobs file's reading, and safe mode.
"""

import dataclasses
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.link import (
    HelloFacts,
    LinkContext,
    LinkService,
    built_capabilities,
)
from lamplighter.app.service_status import StatusParts, link_status
from lamplighter.core import (
    DailyCaps,
    JobSessions,
    OpenQuestions,
    ReadySessions,
    Sender,
)
from lamplighter.core.jobs_reading import NO_JOBS, JobsReading
from lamplighter.core.sender import SenderParts
from lamplighter.core.session_channels import SessionChannels
from lamplighter.ports import Channel, Failure
from lamplighter.ports.owner_records import OwnerFacts, Status
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.owner_link.fake import CODE_REVISION

UP_SINCE = datetime(2026, 11, 26, 7, 0, tzinfo=UTC)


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


def _no_channel(channel: str, session_id: str) -> Channel | None:
    del channel, session_id
    return None


def service_link(world: ServiceWorld) -> LinkService:
    """Give the link service over fresh stores, reading `world` at each call."""
    loop = in_memory(ModelByRequest(in_order()))
    channels = SessionChannels(loop.log, JobSessions(InMemoryJobLedger()))
    parts = StatusParts(
        log=loop.log,
        inbox=loop.inbox,
        clock=loop.clock,
        zone=ZoneInfo("UTC"),
        caps=DailyCaps(loop.log, loop.clock, 3.0, 100),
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
    )

    async def status() -> Status | Failure:
        now = dataclasses.replace(parts, jobs=world.jobs)
        return await link_status(now, world.safe, reading=False)

    facts = HelloFacts(
        role="service",
        code_revision=CODE_REVISION,
        owner=OwnerFacts(zone=None, phone_paired=False),
        other_version="The service runs a different version of this program.",
    )
    context = LinkContext(log=loop.log, status=status)
    return LinkService(context, facts, built_capabilities())
