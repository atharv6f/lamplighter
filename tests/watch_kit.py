"""Made-up checks for the tests of what they watch, find and tell."""

import asyncio
import dataclasses
import sqlite3
from collections.abc import Collection, Sequence

from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.core.upcasters import UPCASTERS
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Finding,
    NewEvent,
    OnEmail,
    SavedFinding,
    ScheduledJob,
    ToldLine,
    Topic,
    Watch,
    Watched,
)

CHAT = "chat-lease"
ROSA = Watched("Rosa", "rosa@larkspur.example")
OFFICE = Watched("the building office", "larkspur.example")
LEASE = Topic("the lease and repairs")
PARKING = Topic("parking", "18:00")
EMAIL = Watch("gmail", (ROSA, OFFICE), (LEASE,))
ANYONE = Watch("gmail", (), ())
PASSPORTS = Watched("the passport office", "https://passports.example/times")
PAGE = Watch(None, (PASSPORTS,), (Topic("free times in January"),))
FOUND_AT = "2026-12-26T15:05:00.000Z"


def check_job(
    watch: Watch = EMAIL, job_id: str = "the-lease", zone: str = "UTC"
) -> ScheduledJob:
    """Give the job of a check, as its watch makes it."""
    if watch.account is None:
        start = AtTimes(("08:00",), WEEKDAYS)
        pages, tools = tuple(one.at for one in watch.looks_at), ()
    else:
        start = OnEmail(watch.account, tuple(sorted(w.at for w in watch.looks_at)))
        pages, tools = None, (f"{watch.account}__search",)
    return ScheduledJob(
        id=job_id,
        name="The lease",
        zone=zone,
        starts=(start,),
        told=(ToldLine("Look at it."),),
        channel="terminal",
        wake_on_change=pages,
        connector_tools=tools,
        from_chat=CHAT,
        watch=watch,
    )


def finding(name: str = "one", **changes: object) -> Finding:
    """Give a made-up finding of the check, with some fields changed."""
    found = Finding(
        id=name,
        job_id="the-lease",
        session_id=f"look-{name}",
        headline="Rosa sent the lease",
        words="It is attached, and she wrote that nothing else changed.",
        found_at=FOUND_AT,
        topic=LEASE.about,
        outside=True,
    )
    return dataclasses.replace(found, **changes)  # pyright: ignore[reportArgumentType]


def begin_chat(connection: sqlite3.Connection, chat: str = CHAT) -> None:
    """Begin the check's chat, since a check is there only as long as its chat."""
    log = SqliteEventLog(connection, UPCASTERS, 100_000)
    payload = {"channel": "app", "conversation": chat, "mode": None}
    began = NewEvent(SESSION_STARTED, READ_VERSION[SESSION_STARTED], payload, FOUND_AT)
    assert asyncio.run(log.append(chat, [began], 0)) == 1


class NoFindings:
    """No check has found anything. Satisfies FindingStore, for a store with none."""

    async def save(self, findings: Sequence[Finding]) -> None:
        raise AssertionError(f"nothing is found here: {findings}")

    async def waiting(self) -> tuple[SavedFinding, ...]:
        return ()

    async def of_job(self, job_id: str, limit: int) -> tuple[SavedFinding, ...]:
        del job_id, limit
        return ()

    async def make_due(self, ids: Collection[str], at: str, counted: bool) -> None:
        raise AssertionError(f"nothing is found here: {ids} {at} {counted}")

    async def mark_told(self, ids: Collection[str], at: str) -> None:
        raise AssertionError(f"nothing is found here: {ids} {at}")

    async def drop(self, ids: Collection[str], at: str) -> None:
        raise AssertionError(f"nothing is found here: {ids} {at}")
