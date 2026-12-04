"""A session's root is itself, or the root of the parent its first event names."""

import asyncio
import dataclasses

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryJobLedger
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.session_channels import SessionChannels
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import (
    SUB_RUN_CHANNEL,
    EventLog,
    Failure,
    JsonObject,
    NewEvent,
    SubRunOrigin,
    to_plain,
)
from tests.run_history import AT, inbound

ROOT, CHILD = "sess-root", "c" + "1" * 24
ORIGIN = SubRunOrigin(ROOT, "run-1", 7, "read_pages", 1)


async def _started(log: EventLog, session_id: str, payload: JsonObject) -> None:
    saved = await log.append(
        session_id, (NewEvent("session_started", 1, payload, AT),), 0
    )
    assert not isinstance(saved, Failure), saved


def test_a_child_has_its_parents_root_and_a_session_you_started_is_its_own() -> None:
    async def scenario() -> None:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "terminal"})
        parent = to_plain(ORIGIN)
        await _started(log, CHILD, {"channel": SUB_RUN_CHANNEL, "parent": parent})
        roots = SessionRoots(log)
        assert await roots.root_of(ROOT) == ROOT
        assert await roots.root_of(CHILD) == ROOT
        assert await roots.root_of("sess-never-seen") == "sess-never-seen"

    asyncio.run(scenario())


def test_a_row_for_a_child_not_started_yet_has_the_root_its_origin_names() -> None:
    async def scenario() -> None:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "terminal"})
        roots = SessionRoots(log)
        row = inbound("brief", "Read it.", CHILD)
        assert await roots.root_of_row(row) == CHILD
        with_origin = dataclasses.replace(row, sub_run=ORIGIN)
        assert await roots.root_of_row(with_origin) == ROOT
        # Asked before it started, the child was not kept as its own root.
        parent = to_plain(ORIGIN)
        await _started(log, CHILD, {"channel": SUB_RUN_CHANNEL, "parent": parent})
        assert await roots.root_of(CHILD) == ROOT

    asyncio.run(scenario())


def test_a_childs_messages_go_to_its_parents_channel() -> None:
    async def scenario() -> None:
        log = InMemoryEventLog({}, 20_000)
        await _started(log, ROOT, {"channel": "telegram"})
        parent = to_plain(ORIGIN)
        await _started(log, CHILD, {"channel": SUB_RUN_CHANNEL, "parent": parent})
        channels = SessionChannels(log, JobSessions(InMemoryJobLedger()))
        assert await channels.channel_of(CHILD) == "telegram"

    asyncio.run(scenario())
