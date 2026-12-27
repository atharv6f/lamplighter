"""The capability `pause_work`: you pause all work but the chats, and resume it.

The pause is a key of the owner file. A change writes the file first,
forced to the drive, and then puts the new settings where the service
holds them and tells its workers. A kill between the two leaves the file,
which the next start reads.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_pause_work import PauseWorkParts
from lamplighter.ports import Failure, utc_text
from lamplighter.ports.owner_records import (
    WorkPauseParams,
    WorkPauseReturns,
    WorkResumeParams,
    WorkResumeReturns,
)

# Neither act asks for a yes, so no challenge is bound to what it found.
_STATE = ""


async def work_pause(
    context: LinkContext, params: WorkPauseParams, client: str
) -> Plan | Unchanged:
    """Plan the pause. Asked while it is paused, it keeps the time it began."""
    del params, client
    if context.settings.held.get().paused_since is not None:
        return Unchanged(WorkPauseReturns(at_pos=0))

    async def write() -> WorkPauseReturns | Failure:
        failed = _put(context, utc_text(context.clock.now()))
        return WorkPauseReturns(at_pos=0) if failed is None else failed

    return Plan(way=Written(write), state=_STATE)


async def work_resume(
    context: LinkContext, params: WorkResumeParams, client: str
) -> Plan | Unchanged:
    """Plan the end of the pause. Asked with nothing paused, it changes nothing."""
    del params, client
    if context.settings.held.get().paused_since is None:
        return Unchanged(WorkResumeReturns(at_pos=0))

    async def write() -> WorkResumeReturns | Failure:
        failed = _put(context, None)
        return WorkResumeReturns(at_pos=0) if failed is None else failed

    return Plan(way=Written(write), state=_STATE)


def _put(context: LinkContext, since: str | None) -> Failure | None:
    settings = context.settings
    now = dataclasses.replace(settings.held.get(), paused_since=since)
    failed = settings.write(now)
    if failed is not None:
        return failed
    settings.held.put(now)
    context.own.get(PauseWorkParts).changed()
    context.signals.status_changed()
    return None


ACTS: Mapping[str, ActRow] = {
    "work.pause": ActRow(handler=work_pause),
    "work.resume": ActRow(handler=work_resume),
}
