"""Moves waiting messages and stops from the inbox into a session's log."""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core.comments_to_tell import comments_to_tell
from lamplighter.core.connector_grant import accounts_in
from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
    MEMORY_SNAPSHOT,
    MODEL_RESPONSE,
    READ_VERSION,
    SESSION_STARTED,
)
from lamplighter.core.handed_call import HANDED, handed_reply
from lamplighter.core.harness_texts import MEMORY_UNREAD_NOTICE
from lamplighter.core.memory_snapshot import snapshot_payload
from lamplighter.core.put_aside import FOLLOW_UP, first_reply, put_aside_at
from lamplighter.core.reply_mode import act_as_the_job, ask_as_your_chats
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import CLAIMS_REF, RunSpec
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.session_copy import kept_handle
from lamplighter.core.skill_news import news_for
from lamplighter.core.starting_mode import starting_mode
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    COMMENT_CHANNEL,
    JOBS_CHANNEL,
    RUN_STARTED,
    USER_MESSAGE,
    AboutThing,
    Failure,
    Inbound,
    InboxEntry,
    JsonObject,
    JsonValue,
    NewEvent,
    Outbound,
    inbound_event_id,
    out_id_for,
    to_plain,
    utc_text,
)
from lamplighter.ports.owner_records import PermissionMode


async def finish_routing(
    session_id: str, routes: Sequence[tuple[int, int]], deps: Deps
) -> Failure | None:
    """Mark each inbox row as routed to the seq where its message is saved."""
    for inbox_id, seq in routes:
        marked = await deps.inbox.mark_routed(inbox_id, session_id, seq)
        if isinstance(marked, Failure):
            return marked
    return None


async def use_up_unstarted(session_id: str, deps: Deps) -> Failure | None:
    """Use up every pending row of a session whose run is not to start.

    Each row is routed to the session with no run, so it is never taken
    again.
    """
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    pending = await deps.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    rows = [row for row in pending if row.inbound.conversation == session_id]
    if not rows:
        return None
    return await use_up_with_no_run(session_id, view, rows, not events, deps)


async def use_up_with_no_run(
    session_id: str,
    view: RunView,
    rows: Sequence[InboxEntry],
    new_session: bool,
    deps: Deps,
) -> Failure | None:
    """Use up rows that came with no run open: stops, a press, or messages refused.

    A new session gets its `session_started` first, so each row has a seq
    to be routed to. A message already saved in the log, by a run that a
    kill cut off before its rows were marked, is routed to its own seq.
    """
    seq = view.last_seq
    if new_session:
        mode = await starting_mode(rows[0].inbound, deps)
        if isinstance(mode, Failure):
            return mode
        started = session_started(rows[0].inbound, utc_text(deps.clock.now()), mode)
        saved = await deps.log.append(session_id, (started,), view.last_seq)
        if isinstance(saved, Failure):
            return saved
        seq = saved
    routes = [(row.inbox_id, _saved_at(view, row.inbound, seq)) for row in rows]
    return await finish_routing(session_id, routes, deps)


def _saved_at(view: RunView, inbound: Inbound, otherwise: int) -> int:
    saved = inbound_event_id(inbound.channel, inbound.native_id)
    return view.event_ids.get(saved, otherwise)


def _trigger(first: Inbound, spec: RunSpec) -> str:
    # What started the run: a rehearsal of a job, what a job's run put aside,
    # a job, a repair of a job's run, a comment, a parent run's call, or your
    # message.
    if spec.kind == "shadow":
        return "shadow"
    if first.follow_up is not None:
        return FOLLOW_UP
    if first.channel == JOBS_CHANNEL:
        return "job" if first.repair is None else "repair"
    if first.channel == COMMENT_CHANNEL:
        return "comment"
    if first.handed is not None:
        return HANDED
    if first.sub_run is not None:
        return "sub_run"
    return "message"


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
    in the log. With memory on, a session's first run, and its first after
    it is kept on this Mac or sent out, also saves the memory index it gets, before
    `run_started`. When memory could not be read, the index is empty and
    you are told once, after the batch, unless the run is a rehearsal. A
    kill between the batch and the notice loses only the notice: the
    snapshot records the failure. A run you start in a job's session asks
    before changes when your chats do, and the model is told that your
    message is about that job. A run about what a job put aside starts with
    those calls, and one the app handed a call over with that call, in the same
    batch, so a kill never leaves it without them.
    Nothing is saved when one of the messages was taken back meanwhile.
    """
    first = messages[0].inbound
    trigger = _trigger(first, spec)
    run_id = deps.ids.new_id()
    at = utc_text(deps.clock.now())
    opening = await _opening(session_id, view, first, new_session, trigger, at, deps)
    if isinstance(opening, Failure):
        return opening
    batch = opening
    if view.session_job is not None:
        messages = [_about_the_job(row, view.session_job) for row in messages]
    told = await comments_to_tell(session_id, messages, spec.kept_here, deps)
    if isinstance(told, Failure):
        return told
    snapshot = await _snapshot(view, spec, deps, run_id, at)
    if snapshot is not None:
        batch.append(snapshot)
    batch.append(
        NewEvent(
            type=RUN_STARTED,
            v=READ_VERSION[RUN_STARTED],
            payload=_run_started(messages, spec),
            at=at,
            run_id=run_id,
            cause=_event_id(first),
        )
    )
    # A message that replaces an earlier one is told what that one was, too.
    before = view.event_ids.get(first.replaces or "", view.last_seq + 1)
    news = news_for(view.skills, spec.skills, spec.kept_here, before)
    batch.extend(
        NewEvent(
            type=USER_MESSAGE,
            v=READ_VERSION[USER_MESSAGE],
            payload=user_message_payload(
                row.inbound,
                deps.zone(),
                told.get(row.inbox_id, ()),
                news if row is messages[0] else None,
            ),
            at=at,
            run_id=run_id,
            event_id=_event_id(row.inbound),
        )
        for row in messages
    )
    calls = await _calls_by_code(session_id, first, spec, run_id, at, deps)
    if isinstance(calls, Failure):
        return calls
    batch.extend(calls)
    taken = await _one_was_taken_back(messages, deps)
    if isinstance(taken, Failure):
        return taken
    if taken:
        return None
    saved = await deps.log.append(session_id, batch, view.last_seq)
    if isinstance(saved, Failure):
        return saved
    # A rehearsal sends nothing, so it says nothing of memory either.
    if snapshot is None or "failed" not in snapshot.payload or spec.kind == "shadow":
        return None
    seq = view.last_seq + batch.index(snapshot) + 1
    notice = Outbound(
        out_id=out_id_for(session_id, seq),
        session_id=session_id,
        kind="notice",
        text=MEMORY_UNREAD_NOTICE,
    )
    queued = await deps.outbox.enqueue(notice)
    return queued if isinstance(queued, Failure) else None


def _run_started(messages: Sequence[InboxEntry], spec: RunSpec) -> JsonObject:
    first = messages[0].inbound
    # The spec's check judges only a run its job's own brief starts: any
    # other run in a job's session, such as your reply or what the job put
    # aside, gets the claim check, so a job's script never judges what you
    # asked yourself, nor the same result again.
    trigger = _trigger(first, spec)
    from_job = first.channel == JOBS_CHANNEL
    check = spec.check if from_job and trigger != FOLLOW_UP else CLAIMS_REF
    started: dict[str, JsonValue] = {
        "config_id": spec.config_id,
        "portable_config_id": spec.portable_config_id,
        "code_revision": spec.code_revision,
        "trigger": trigger,
        "attempt": 0 if first.repair is None else first.repair.attempt,
        "check": {"name": check.name, "hash": check.hash},
        "wall": spec.wall,
        "kept_here": spec.kept_here,
        **_run_workspace(first, spec),
    }
    if spec.preloaded_sets and trigger != HANDED:
        # Their servers' own descriptions are in the run's first request,
        # so the start itself brings outside text in, as a load would. A
        # handed call's run makes no request.
        started["preloaded_sets"] = [name for name in spec.preloaded_sets]
    if any(row.inbound.on_this_mac for row in messages):
        # Saved only when asked, so a run saved before the key existed, or
        # by code that does not know it, reads as an ordinary one.
        started["on_this_mac"] = True
    return started


async def _opening(
    session_id: str,
    view: RunView,
    first: Inbound,
    new_session: bool,
    trigger: str,
    at: str,
    deps: Deps,
) -> list[NewEvent] | Failure:
    # What comes before the run: a new session's first event, or the mode that a
    # run in a job's session decides under, which goes in its side log.
    if new_session:
        mode = await starting_mode(first, deps)
        if isinstance(mode, Failure):
            return mode
        return [session_started(first, at, mode)]
    if view.session_job is None:
        return []
    put = ask_as_your_chats if trigger == "message" else act_as_the_job
    failed = await put(session_id, first, deps)
    return [] if failed is None else failed


async def _calls_by_code(
    session_id: str,
    message: Inbound,
    spec: RunSpec,
    run_id: str,
    at: str,
    deps: Deps,
) -> list[NewEvent] | Failure:
    # What a job's run put aside, called again by code, or the call the app
    # handed over. The step is empty, as no model was asked.
    accounts = accounts_in(spec.connector_sets)
    if message.handed is not None:
        first = handed_reply(message.handed, accounts, deps.ids.new_id())
    elif message.follow_up is not None:
        events = await deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        asks = tuple(put_aside_at(events, message.follow_up.asks).values())
        first = first_reply(asks, accounts, deps.ids.new_id)
    else:
        return []
    saved = [(MODEL_RESPONSE, first.reply)]
    saved.extend((ACCOUNT_PICKED, pick) for pick in first.picks)
    return [
        NewEvent(type=kind, v=READ_VERSION[kind], payload=payload, at=at, run_id=run_id)
        for kind, payload in saved
    ]


def _about_the_job(row: InboxEntry, job_id: str) -> InboxEntry:
    # You read the job's result as you write, so "do this on Mondays" is
    # about the job. Its brief says which job, but far up in a long session.
    if row.inbound.channel == JOBS_CHANNEL or row.inbound.about is not None:
        return row
    about = AboutThing("job", job_id)
    return replace(row, inbound=replace(row.inbound, about=about))


async def _snapshot(
    view: RunView, spec: RunSpec, deps: Deps, run_id: str, at: str
) -> NewEvent | None:
    # A session gets one index, at its first run, and keeps it to its end,
    # so the front is the same at every step of the session. It gets
    # another only when it is kept on this Mac, or sent out.
    if spec.memory is None or spec.kept_here in view.memory_indexes:
        return None
    stored = await deps.memory.items()
    payload = snapshot_payload(
        stored,
        spec.memory,
        spec.kept_here,
        spec.context.estimate_bytes_per_token,
        spec.skills,
    )
    return NewEvent(
        type=MEMORY_SNAPSHOT,
        v=READ_VERSION[MEMORY_SNAPSHOT],
        payload=payload,
        at=at,
        run_id=run_id,
    )


async def take_messages(
    session_id: str, view: RunView, messages: Sequence[InboxEntry], deps: Deps
) -> Failure | None:
    """Add messages that arrived during the open run, before its next model call.

    Nothing is added when one of them was taken back meanwhile.
    """
    told = await comments_to_tell(session_id, messages, view.kept_here, deps)
    if isinstance(told, Failure):
        return told
    at = utc_text(deps.clock.now())
    batch = [
        in_run(
            view,
            at,
            USER_MESSAGE,
            user_message_payload(row.inbound, deps.zone(), told.get(row.inbox_id, ())),
            event_id=_event_id(row.inbound),
        )
        for row in messages
    ]
    taken = await _one_was_taken_back(messages, deps)
    if isinstance(taken, Failure):
        return taken
    if taken:
        return None
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def _one_was_taken_back(
    messages: Sequence[InboxEntry], deps: Deps
) -> bool | Failure:
    """Say whether you took one of these back since the pass read them.

    Nothing is saved then, and the next pass uses that one up and reads the rest.
    It is asked right before the messages are saved. The inbox and the event log
    promise to let no other work go first, so none can be taken back in between.
    One that is saved can't be taken back any more.
    """
    pending = await deps.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    asked = {row.inbox_id for row in messages}
    return any(row.taken_back and row.inbox_id in asked for row in pending)


def session_started(inbound: Inbound, at: str, mode: PermissionMode | None) -> NewEvent:
    """Give the first event of a new session, which names where it came from.

    A child's session names the call that started it, so its questions and
    notices go where its parent's do. A job's session names its job.
    `mode` is the mode it starts in, as `starting_mode` gives it.
    """
    payload: dict[str, JsonValue] = {
        "channel": inbound.channel,
        "conversation": inbound.conversation,
        "mode": mode,
    }
    if inbound.sub_run is not None:
        payload["parent"] = to_plain(inbound.sub_run)
    if inbound.channel == JOBS_CHANNEL:
        # A brief's id is its occurrence's key: the job, an `@` and a time.
        # Named here since the brief may be used up with no run.
        payload["job"] = inbound.native_id.partition("@")[0]
    if inbound.look:
        # Such a session is shown nowhere, and this alone tells it apart.
        payload["look"] = True
    return NewEvent(
        type=SESSION_STARTED,
        v=READ_VERSION[SESSION_STARTED],
        payload=payload,
        at=at,
    )


def _run_workspace(first: Inbound, spec: RunSpec) -> dict[str, JsonValue]:
    # Each run of a coding session names its copy, with the marks the copy
    # had when the run began. The first run also keeps the ask its copy was
    # made from, so each later run asks for the same one: for a review, the
    # ask with its fetched request, which may be a row this run does not
    # start with, as when a stop came between.
    # A first message that asks for a copy waits for a turn with one, so
    # only a later message can ask with none, which no channel sends.
    if first.workspace is not None and spec.workspace is None:
        raise ValueError("a message that asks for a copy needs the copy's spec")
    if spec.workspace is None:
        return {}
    kept: dict[str, JsonValue] = {"workspace": kept_handle(spec.workspace)}
    if first.workspace is not None:
        if spec.asked is None or spec.asked.request is None:
            raise ValueError("a copy's first run keeps the request it was made from")
        kept["asked"] = to_plain(spec.asked)
    return kept


def _event_id(inbound: Inbound) -> str:
    return inbound_event_id(inbound.channel, inbound.native_id)
