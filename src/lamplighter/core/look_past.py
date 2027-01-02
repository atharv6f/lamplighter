"""What a check's look is told of before it: what you know already, and what you wrote.

Without the first it would find the same email's news again at each look. Without the
second it would go on telling you about a lease that you said you have signed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.core.job_past import (
    MOST_MESSAGES,
    PastReader,
    is_yours,
    readable_events,
    your_words,
)
from lamplighter.core.job_words import time_words
from lamplighter.core.live_path import live_path
from lamplighter.ports import (
    CameBefore,
    Event,
    EventLog,
    Failure,
    FindingStore,
    JobStore,
    SavedFinding,
    ScheduledJob,
    run_asker,
)

# How many of the check's findings a look is told, whenever they were found.
MOST_TOLD = 10


@dataclass(frozen=True, slots=True)
class LookStores:
    """What the past of a check is read from."""

    saved: JobStore
    findings: FindingStore
    log: EventLog


async def before_a_look(
    job: ScheduledJob, stores: LookStores
) -> CameBefore | None | Failure:
    """Give what a look of the check `job` is told of what came before, or None.

    What it found and you were not told yet is among it, as you are told soon. What
    was dropped, and that it couldn't look, is not.
    """
    found = await stores.findings.of_job(job.id, MOST_TOLD * 2)
    if isinstance(found, Failure):
        return found
    known = [
        saved
        for saved in found
        if saved.dropped_at is None and saved.finding.kind == "found"
    ][:MOST_TOLD]
    yours = await _yours(job, stores)
    if isinstance(yours, Failure):
        return yours
    if not known and not yours:
        return None
    zone = ZoneInfo(job.zone)
    return CameBefore(
        told=_told(known, zone),
        said=_said(yours, zone),
        outside=any(saved.finding.outside for saved in known),
    )


async def _yours(job: ScheduledJob, stores: LookStores) -> list[Event] | Failure:
    # Only what you wrote since the check was set up is about what it told you.
    every = await stores.saved.all()
    if isinstance(every, Failure):
        return every
    made_at = next((saved.made_at for saved in every if saved.job.id == job.id), None)
    if made_at is None or job.from_chat is None:
        return []
    reader = PastReader(run_asker(job.kept_here))
    events = await readable_events(job.from_chat, reader, stores.log)
    if events is None or isinstance(events, Failure):
        return [] if events is None else events
    yours = [e for e in live_path(events) if is_yours(e) and e.at > made_at]
    return yours[-MOST_MESSAGES:]


def _told(known: Sequence[SavedFinding], zone: ZoneInfo) -> str:
    if not known:
        return ""
    lines = ["Already told, newest first:"]
    lines.extend(
        f"- {time_words(saved.finding.found_at, zone)},"
        f" {saved.finding.headline}: {saved.finding.words}"
        for saved in known
    )
    return "\n".join(lines)


def _said(yours: Sequence[Event], zone: ZoneInfo) -> str:
    if not yours:
        return ""
    lines = ["What the person wrote in the check's chat since, oldest first:"]
    lines.extend(f"- {time_words(e.at, zone)}, {your_words(e)}" for e in yours)
    return "\n".join(lines)
