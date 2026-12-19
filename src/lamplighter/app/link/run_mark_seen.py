"""`run.mark_seen`: you mark runs as seen, one `run_seen` in each session's side log."""

from lamplighter.app.link.act_runner import Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.core.event_types import READ_VERSION, RUN_SEEN
from lamplighter.ports import ActChange, Failure, NewEvent, SideLogEvents, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_RUN = "No run has the id {run}, so no run was marked."


async def run_mark_seen(
    context: LinkContext, params: records.RunMarkSeenParams, client: str
) -> Plan | Refusal | Failure:
    """Plan one `run_seen` in the side log of each session the runs belong to.

    A run that is not saved is refused with `no_such`, and none is marked.
    With no run named, no session gets a mark. The mark approves no action,
    so the act asks for no yes.
    """
    del client
    sessions = await _runs_by_session(context, params.runs)
    if not isinstance(sessions, dict):
        return sessions
    at = utc_text(context.clock.now())
    logs = tuple(
        SideLogEvents(session_id, (_run_seen(session_id, runs, at),))
        for session_id, runs in sessions.items()
    )
    return Plan(
        Saved(ActChange(side_logs=logs), records.RunMarkSeenReturns(at_pos=0)),
        state="",
    )


async def _runs_by_session(
    context: LinkContext, runs: tuple[str, ...]
) -> dict[str, list[str]] | Refusal | Failure:
    # Each session, in the order its first run is named, with its runs. A
    # run named twice is marked once.
    sessions: dict[str, list[str]] = {}
    for run in dict.fromkeys(runs):
        session_id = await context.log.session_of_run(run)
        if isinstance(session_id, Failure):
            return session_id
        if session_id is None:
            return refusal("no_such", NO_RUN.format(run=run))
        sessions.setdefault(session_id, []).append(run)
    return sessions


def _run_seen(session_id: str, runs: list[str], at: str) -> NewEvent:
    payload = {"session": session_id, "runs": list(runs)}
    return NewEvent(RUN_SEEN, READ_VERSION[RUN_SEEN], payload, at)
