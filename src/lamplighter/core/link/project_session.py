"""The fold's cases for a session itself: its start, its mode, its model, outside text.

A session waiting for its first event, which has only an inbox row and a
side log, is built here too, so the two kinds of `Session` agree.
"""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core import harness_texts
from lamplighter.core.deleted_session import SERVICE_CHANNEL
from lamplighter.core.event_types import OUTWARD_HELD, RUN_END, SIGN_IN_AWAITED
from lamplighter.core.hold_step import wants_text
from lamplighter.core.job_runs import brief_alone
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import (
    UNSENT_STATE,
    Folded,
    Outside,
    SessionFold,
    session_mode,
)
from lamplighter.core.mode_in_force import as_mode, looser, mode_change
from lamplighter.core.session_answering import chat_answering
from lamplighter.core.session_model import chat_model
from lamplighter.core.session_privacy import is_sent_out, privacy_change
from lamplighter.core.sign_in_wait import ENDS_THE_NEED, servers_of
from lamplighter.core.status_text import is_look, job_name_of
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    COMMENT_CHANNEL,
    HANDED_CHANNEL,
    JOBS_CHANNEL,
    Event,
    ImagePart,
    Inbound,
    SentFile,
    SentLink,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue

# The channels whose messages come from the phone: Telegram's, and the
# phone's own name on the owner link. Every other channel is on this Mac.
_PHONE_CHANNELS = ("telegram", "phone")

# How much of a session's first message a list shows when it has no name.
FIRST_WORDS = 80


def session_started(fold: SessionFold, event: Event) -> Folded | None:
    """Make the session from its first event.

    Its mode is the side log's newest change when one came first, as when
    `session.start` saved a mode with the message, else the event's. Its
    name, folder and reply place are the side log's too, when you set
    them before it began.
    """
    channel = event.payload.get("channel")
    mode = event.payload.get("mode")
    parent_fits, parent = _parent(event.payload)
    if not isinstance(channel, str) or not parent_fits:
        return None
    if mode is not None and mode not in records.PERMISSION_MODE_VALUES:
        return None
    started = replace(fold, started_mode=mode)
    kind = _kind(channel, parent, fold.outside.job)
    began = _began_on(kind, channel, fold.outside)
    session = records.Session(
        id=fold.session_id,
        session_kind=kind,
        name=fold.named,
        began_on=began,
        reply_place=fold.moved_to or fold.outside.place or began,
        kept_here=False,
        read_outside=False,
        mode=session_mode(started),
        folder=fold.filed,
        model=fold.chosen_model,
        thinking=fold.chosen_thinking,
        answers=fold.chosen_answers,
        job=fold.outside.job,
        parent=parent,
        started_at=event.at,
        last_at=event.at,
        newest_pos=event.pos,
        state=UNSENT_STATE,
    )
    started = replace(started, session=session)
    return Folded(started, (records.SessionChange(session=session),), True)


def mode_changed(fold: SessionFold, event: Event) -> Folded | None:
    """Set the session's mode, and mark the change in its timeline.

    A new session's first mode, whose `was` is null, is no change to mark.
    A change saved before the session's first event is kept for it.
    """
    to = mode_change(event.payload, fold.session_id)
    if to is None:
        return None
    was = as_mode(event.payload.get("was"))
    changed = replace(fold, changed_mode=to)
    if changed.session is None:
        return Folded(changed, (), True)
    session = replace(changed.session, mode=to)
    changes: list[records.Change] = [records.SessionChange(session=session)]
    if was is not None:
        line = _mode_line(was, to, event.payload.get("by"))
        marker = records.MarkerItem(
            id=event.event_id,
            at=event.at,
            marker="mode_changed",
            line=marked(line, "harness"),
        )
        changes.append(records.ItemChange(session=fold.session_id, item=marker))
    return Folded(replace(changed, session=session), tuple(changes), True)


def _mode_line(
    was: records.PermissionMode, to: records.PermissionMode, by: JsonValue
) -> str:
    if by == "you":
        return harness_texts.mode_changed(was, to)
    if by == "parent":
        return harness_texts.mode_follows_parent(was, to)
    # The harness only tightens a job's mode for your reply, so a looser one
    # is the job's own, put back.
    if looser(to, was):
        return harness_texts.mode_back_for_the_job(was, to)
    return harness_texts.mode_for_your_reply(was, to)


def privacy_changed(fold: SessionFold, event: Event) -> Folded | None:
    """Keep the session on this Mac once the old switch for it was turned on.

    Turning it off again was no yes to send the chat anywhere, so it changes
    nothing. The switch worked only once a session had begun, so one before
    that cannot be placed.
    """
    to = privacy_change(event.payload, fold.session_id)
    if to is None or fold.session is None:
        return None
    if not to:
        return Folded(fold, (), True)
    return _kept(fold, fold.session, True)


def chat_sent_out(fold: SessionFold, event: Event) -> Folded | None:
    """Stop keeping the session on this Mac, since you said to send it elsewhere."""
    if fold.session is None or not is_sent_out(event, fold.session_id):
        return None
    return _kept(fold, fold.session, False)


def _kept(fold: SessionFold, session: records.Session, kept_here: bool) -> Folded:
    changed = replace(session, kept_here=kept_here)
    change = records.SessionChange(session=changed)
    return Folded(replace(fold, session=changed), (change,), True)


def chat_model_set(fold: SessionFold, event: Event) -> Folded | None:
    """Give the chat the model you set for it, or your main model again.

    One set before the chat began is kept for its first event.
    """
    found = chat_model(event.payload, fold.session_id)
    if found is None:
        return None
    chosen = replace(fold, chosen_model=found.name)
    if chosen.session is None:
        return Folded(chosen, (), True)
    session = replace(chosen.session, model=found.name)
    change = records.SessionChange(session=session)
    return Folded(replace(chosen, session=session), (change,), True)


def chat_answering_set(fold: SessionFold, event: Event) -> Folded | None:
    """Give the chat how much its model thinks and how long its answers are.

    What was set before the chat began is kept for its first event.
    """
    found = chat_answering(event.payload, fold.session_id)
    if found is None:
        return None
    chosen = replace(
        fold,
        chosen_thinking=found.thinking or fold.chosen_thinking,
        chosen_answers=found.answers or fold.chosen_answers,
    )
    if chosen.session is None:
        return Folded(chosen, (), True)
    session = replace(
        chosen.session,
        thinking=chosen.chosen_thinking,
        answers=chosen.chosen_answers,
    )
    change = records.SessionChange(session=session)
    return Folded(replace(chosen, session=session), (change,), True)


def read_outside(folded: Folded, event: Event) -> Folded:
    """Mark the session once it holds outside text, by the worker's own rule.

    The first such event also puts a mark in its timeline. The mark's id
    adds a word to the event's, because a message's item already has the
    event's id.
    """
    session = folded.fold.session
    if session is None or session.read_outside or not holds_outside_text(event):
        return folded
    marker = records.MarkerItem(
        id=f"{event.event_id}/read_outside",
        run=event.run_id,
        at=event.at,
        marker="read_outside",
        line=marked(harness_texts.READ_OUTSIDE, "harness"),
    )
    marked_item = records.ItemChange(session=session.id, item=marker)
    return _with_session(folded, replace(session, read_outside=True), marked_item)


def held(folded: Folded, event: Event) -> Folded:
    """Say on the session whether its run waits on a call held on this Mac.

    `outward_held` puts what the call wants and since when. Its run then
    writes nothing more until the call is let go, set aside or given up,
    so any later event of the session's own log takes the hold off.
    """
    session = folded.fold.session
    if session is None:
        return folded
    if event.type == OUTWARD_HELD:
        work = _held_work(session, event)
        return (
            folded
            if work is None
            else _with_session(folded, replace(session, held=work))
        )
    if session.held is None:
        return folded
    return _with_session(folded, replace(session, held=None))


def awaiting_sign_in(folded: Folded, event: Event) -> Folded:
    """Say on the session whether its run waits for you to sign in again.

    It waits until you have, or until a message or the run's end sets the
    wait aside. Another event may come while it waits, such as your press on
    an old question.
    """
    session = folded.fold.session
    if session is None:
        return folded
    before = session.sign_in_wait
    if event.type == SIGN_IN_AWAITED:
        since = event.at if before is None else before.since
        wait = records.SignInWait(accounts=servers_of(event), since=since)
        return _with_session(folded, replace(session, sign_in_wait=wait))
    if before is None or event.type not in (*ENDS_THE_NEED, RUN_END):
        return folded
    return _with_session(folded, replace(session, sign_in_wait=None))


def _held_work(session: records.Session, event: Event) -> records.HeldWork | None:
    tool, target = event.payload.get("tool"), event.payload.get("target")
    if not isinstance(tool, str) or not isinstance(target, str):
        return None
    # The model chose the call's target, so it is shown as the model's words.
    wants = marked(wants_text(tool, target), "model")
    return records.HeldWork(session=session.id, wants=wants, since=event.at)


def _with_session(
    folded: Folded, session: records.Session, *added: records.Change
) -> Folded:
    # One event sends its session once, as the last case left it.
    changes = (
        *(
            change
            for change in folded.changes
            if not isinstance(change, records.SessionChange)
        ),
        records.SessionChange(session=session),
        *added,
    )
    return Folded(replace(folded.fold, session=session), changes, folded.placed)


def waiting_session(
    row: Inbound,
    side: SessionFold,
    default_mode: records.PermissionMode,
) -> records.Session:
    """Give the session of a message that waits, before its first event.

    `side` is the session's fold of its side log alone. With no mode in it,
    as for a phone's message, the session has the owner's default now: the
    lane saves that same mode when it routes the row.
    """
    parent = row.sub_run.session_id if row.sub_run is not None else None
    kind = _kind(row.channel, parent, side.outside.job)
    began = _began_on(kind, row.channel, side.outside)
    if kind == "chat" and row.workspace is not None:
        kind = "review" if row.workspace.review is not None else "coding"
    return records.Session(
        id=side.session_id,
        session_kind=kind,
        name=side.named,
        first_words=first_words(
            typed_text(row), row.outside, row.images, names_added(row.files, row.links)
        ),
        began_on=began,
        reply_place=side.moved_to or side.outside.place or began,
        kept_here=row.kept_here,
        read_outside=False,
        mode=side.changed_mode or default_mode,
        folder=side.filed,
        model=side.chosen_model,
        thinking=side.chosen_thinking,
        answers=side.chosen_answers,
        job=side.outside.job,
        workspace=row.workspace.workspace_id if row.workspace is not None else None,
        parent=parent,
        started_at=row.received_at,
        last_at=row.received_at,
        state=UNSENT_STATE,
    )


def typed_text(row: Inbound) -> str:
    """Give a waiting message as you wrote it: a job's without the service's line."""
    return brief_alone(row.text) if row.channel == JOBS_CHANNEL else row.text


def first_words(
    text: str,
    outside: bool,
    images: Sequence[ImagePart],
    named: Sequence[str],
) -> records.MarkedText:
    """Give the start of a session's first message, as a list shows it.

    A longer message is marked cut. Its whole text is the session's first
    message item, so no blob is named for it. A message of images alone is
    named by their count, and one with files or links alone by the first of
    `named`, which `names_added` gives.
    """
    if named and not text.strip():
        return marked(named[0], "outside")
    if images and not text.strip():
        words = "Image" if len(images) == 1 else f"{len(images)} images"
        return marked(words, "harness")
    source: records.TextSource = "outside" if outside else "you"
    return replace(marked(text[:FIRST_WORDS], source), cut=len(text) > FIRST_WORDS)


def title_of(session: records.Session) -> str:
    """Give the name of a session, or the start of its first message without one."""
    first = session.first_words
    return session.name or (first.text if first is not None else "")


def names_added(files: Sequence[SentFile], links: Sequence[SentLink]) -> list[str]:
    """Give the name of each file and each linked thing of a message."""
    return [*(sent.file.name for sent in files), *(link.title for link in links)]


def outside_of(own: Sequence[Event], channel: str | None) -> Outside:
    """Give what a session's fold needs that its own log does not say.

    `own` is the session's own events, whose first message names the job
    a job's session runs. `channel` is where the session's messages go,
    as the service works it out: a job's from its ledger row, a helper's
    from its parent, any other from its first message. None is a session
    that has not started.
    """
    job = job_name_of(own)
    return Outside(
        job=None
        if job is None
        else records.JobName(
            job=job.job_id, kept_here=job.kept_here, rehearsal=job.rehearsal
        ),
        place=None if channel is None else place_of_channel(channel),
        look=is_look(own),
    )


def place_of_channel(channel: str) -> records.Place:
    """Give the place a session's messages come from, by its channel's name."""
    return "phone" if channel in _PHONE_CHANNELS else "mac"


def _began_on(
    kind: records.SessionKind, channel: str, outside: Outside
) -> records.Place:
    # A chat began where its first message came in. The place looked up
    # outside is where it sends now, which a move changes, so it is read
    # only for a job's session and a helper, whose own channel names no
    # place: theirs is their job's, or their parent's.
    if kind == "chat" or outside.place is None:
        return place_of_channel(channel)
    return outside.place


def _kind(
    channel: str, parent: str | None, job: records.JobName | None
) -> records.SessionKind:
    # A session's first run decides between a chat, a coding session and a
    # review; until it starts, a session that is none of these is a chat.
    if channel == SERVICE_CHANNEL:
        return "service"
    if parent is not None or channel in (COMMENT_CHANNEL, HANDED_CHANNEL):
        return "helper"
    if channel == JOBS_CHANNEL or job is not None:
        return "job"
    return "chat"


def _parent(payload: JsonObject) -> tuple[bool, str | None]:
    # Whether the payload's parent fits, and the parent's session id: None
    # for a session with no parent.
    parent = payload.get("parent")
    if parent is None:
        return True, None
    found = parent.get("session_id") if isinstance(parent, dict) else None
    return isinstance(found, str), found if isinstance(found, str) else None
