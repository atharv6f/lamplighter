"""Moves waiting messages and stops from the inbox into a session's log."""

from collections.abc import Sequence

from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import CLAIMS_REF, RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    JOBS_CHANNEL,
    RUN_STARTED,
    USER_MESSAGE,
    Failure,
    Inbound,
    InboxEntry,
    NewEvent,
    inbound_event_id,
    utc_text,
)


async def finish_routing(
    session_id: str, routes: Sequence[tuple[int, int]], deps: Deps
) -> Failure | None:
    """Mark each inbox row as routed to the seq where its message is saved."""
    for inbox_id, seq in routes:
        marked = await deps.inbox.mark_routed(inbox_id, session_id, seq)
        if isinstance(marked, Failure):
            return marked
    return None


async def use_up_with_no_run(
    session_id: str,
    view: RunView,
    rows: Sequence[InboxEntry],
    new_session: bool,
    deps: Deps,
) -> Failure | None:
    """Use up rows that came with no run open: stops, or a press.

    A new session gets its `session_started` first, so each row has a seq
    to be routed to.
    """
    seq = view.last_seq
    if new_session:
        started = session_started(rows[0].inbound, utc_text(deps.clock.now()))
        saved = await deps.log.append(session_id, (started,), view.last_seq)
        if isinstance(saved, Failure):
            return saved
        seq = saved
    return await finish_routing(session_id, [(row.inbox_id, seq) for row in rows], deps)


async def start_run(
    session_id: str,
    view: RunView,
    messages: Sequence[InboxEntry],
    new_session: bool,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Save a new run with the messages that start it, in one batch.

    The inbox rows are marked by the next pass, which finds the messages
    in the log.
    """
    first = messages[0].inbound
    from_job = first.channel == JOBS_CHANNEL
    # The spec's check judges only a run its job's own brief starts: any
    # other run in a job's session, such as your reply, gets the claim
    # check, so a job's script never judges what you asked yourself.
    check = spec.check if from_job else CLAIMS_REF
    run_id = deps.ids.new_id()
    at = utc_text(deps.clock.now())
    batch: list[NewEvent] = []
    if new_session:
        batch.append(session_started(first, at))
    batch.append(
        NewEvent(
            type=RUN_STARTED,
            v=READ_VERSION[RUN_STARTED],
            payload={
                "config_id": spec.config_id,
                "portable_config_id": spec.portable_config_id,
                "code_revision": spec.code_revision,
                "trigger": _trigger(first),
                "attempt": 0 if first.repair is None else first.repair.attempt,
                "check": {"name": check.name, "hash": check.hash},
                "wall": spec.wall,
                "private": spec.private,
            },
            at=at,
            run_id=run_id,
            cause=_event_id(first),
        )
    )
    batch.extend(
        NewEvent(
            type=USER_MESSAGE,
            v=READ_VERSION[USER_MESSAGE],
            payload=user_message_payload(row.inbound),
            at=at,
            run_id=run_id,
            event_id=_event_id(row.inbound),
        )
        for row in messages
    )
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def take_messages(
    session_id: str, view: RunView, messages: Sequence[InboxEntry], deps: Deps
) -> Failure | None:
    """Add messages that arrived during the open run, before its next model call."""
    at = utc_text(deps.clock.now())
    batch = [
        in_run(
            view,
            at,
            USER_MESSAGE,
            user_message_payload(row.inbound),
            event_id=_event_id(row.inbound),
        )
        for row in messages
    ]
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None


def _trigger(first: Inbound) -> str:
    if first.channel != JOBS_CHANNEL:
        return "message"
    return "job" if first.repair is None else "repair"


def session_started(inbound: Inbound, at: str) -> NewEvent:
    """Give the first event of a new session, which names where it came from."""
    return NewEvent(
        type=SESSION_STARTED,
        v=READ_VERSION[SESSION_STARTED],
        payload={"channel": inbound.channel, "conversation": inbound.conversation},
        at=at,
    )


def _event_id(inbound: Inbound) -> str:
    return inbound_event_id(inbound.channel, inbound.native_id)
