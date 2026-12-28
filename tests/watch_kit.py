"""Made-up checks for the tests of what they watch, find and tell."""

import dataclasses

from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Finding,
    OnEmail,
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
