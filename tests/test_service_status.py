"""The service's status, gathered from the store and from both lanes."""

import asyncio
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.service_status import StatusParts, status_of
from lamplighter.core import (
    DailyCaps,
    JobSessions,
    OpenQuestions,
    ReadySessions,
    Sender,
)
from lamplighter.core.jobs_reading import NO_JOBS
from lamplighter.core.sender import SenderParts
from lamplighter.core.session_channels import SessionChannels
from lamplighter.ports import Channel
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import History
from tests.undo_kit import seed


def no_channel(channel: str, session_id: str) -> Channel | None:
    del channel, session_id
    return None


def test_the_status_names_the_run_working_in_each_lane() -> None:
    loop = in_memory(ModelByRequest(in_order()))
    seed(loop, History("sess-b").start().events)
    seed(loop, History("sess-a").start(native_id="m2").events)
    chat_ready, code_ready = ReadySessions(), ReadySessions()
    chat_ready.begin("sess-b")
    code_ready.begin("sess-a")
    channels = SessionChannels(loop.log, JobSessions(InMemoryJobLedger()))
    parts = StatusParts(
        log=loop.log,
        clock=loop.clock,
        zone=ZoneInfo("UTC"),
        caps=DailyCaps(loop.log, loop.clock, 3.0, 100),
        readies=(chat_ready, code_ready),
        questions=OpenQuestions(),
        sender=Sender(
            SenderParts(loop.outbox, loop.log, loop.clock, channels, no_channel)
        ),
        up_since=datetime(2026, 11, 26, 7, 0, tzinfo=UTC),
        telegram=None,
        heartbeat=None,
        health=None,
        jobs=NO_JOBS,
        # Handed on to the text as it was counted at the start.
        unused_copies=2,
    )
    text = asyncio.run(status_of(parts, safe_mode=False, leaves_mac=False))
    assert (
        "At the start, no open run was working in 2 workspaces."
        " lamplighter code list shows them."
    ) in text.splitlines()
    working = [line for line in text.splitlines() if line.startswith("Working:")]
    assert [line.split(",")[0] for line in working] == [
        "Working: sess-b",
        "Working: sess-a",
    ]
