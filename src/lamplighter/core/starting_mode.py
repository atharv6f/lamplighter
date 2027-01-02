"""The permission mode a new session saves in its first event.

A session's mode is kept in its own streams from its start, so a later
change of your default moves no session that exists, and a replay of its
log gives each run the mode it ran under.
"""

from lamplighter.core.job_runs import job_of
from lamplighter.core.mode_in_force import mode_in_force
from lamplighter.core.run_deps import Deps
from lamplighter.ports import (
    COMMENT_CHANNEL,
    HANDED_CHANNEL,
    JOBS_CHANNEL,
    SHADOW_CHANNEL,
    Failure,
    Inbound,
    JobLedger,
    side_log_id,
)
from lamplighter.ports.owner_records import PermissionMode


async def starting_mode(
    inbound: Inbound, deps: Deps
) -> PermissionMode | None | Failure:
    """Give the mode for the session this first row starts, or None to save none.

    A helper takes the mode in force in its parent at its start, so a
    session you made read only cannot act through a helper. A parent from
    before modes runs as `auto`, and so does its helper. A chat takes
    your default mode at the moment it starts. A job's session takes its
    job's own mode, as the job was when its occurrence was claimed. A
    rehearsal saves none, nor does a comment's helper: each runs as `auto`
    and changes nothing whatever the mode. Nor does the run of a call the app
    handed over, which asks you whatever the mode.
    """
    if saves_no_mode(inbound):
        return None
    if inbound.channel == JOBS_CHANNEL:
        # Only the service runs jobs, and only it is given the ledger.
        if deps.jobs is None:
            return None
        return await job_mode(deps.jobs, inbound.conversation)
    if inbound.sub_run is not None:
        return await _mode_of(inbound.sub_run.session_id, deps)
    return deps.default_mode()


def saves_no_mode(inbound: Inbound) -> bool:
    """Say whether the session this first row starts saves no mode, and runs as auto."""
    return inbound.channel in (SHADOW_CHANNEL, COMMENT_CHANNEL, HANDED_CHANNEL)


async def job_mode(jobs: JobLedger, session_id: str) -> PermissionMode | Failure:
    """Give the mode a job's session starts in: its job's, as its row was claimed."""
    row = await jobs.of_session(session_id)
    if isinstance(row, Failure):
        return row
    if row is None:
        # A tick writes an occurrence's row before the row that starts its
        # run, so a job's session with no row is a store that lost one.
        return Failure(
            kind="fatal",
            effect="none",
            message="A job's session has no row in the run ledger.",
            source="starting_mode",
        )
    return job_of(row).permission_mode


async def _mode_of(session_id: str, deps: Deps) -> PermissionMode | Failure:
    own = await deps.log.read(session_id, 0)
    if isinstance(own, Failure):
        return own
    side = await deps.log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    return mode_in_force(session_id, own, side)
