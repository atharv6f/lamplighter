"""The fold: one session's saved events turned into the records a client holds.

It is given the session's own events and its side log's, one at a time in
`pos` order, and gives the new state and what each event changed. It is
pure, and it never fails on an event: one it cannot place changes
nothing, and the caller writes a line to the service's log.

Each event type has one case, in the file of the kind of thing it makes.
A new case is a function there and one line in a table here.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
    ANSWER_SAVED,
    APPROVAL_ASKED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
    CANCELLED,
    CHAT_ANSWERING_SET,
    CHAT_MODEL_SET,
    CHAT_SENT_OUT,
    CHECK_VERDICT,
    COMPACTION,
    COMPACTION_REQUEST,
    CONTEXT_TRIMMED,
    EFFECTS_UNDONE,
    LIMIT_HIT,
    MESSAGE_TAKEN_BACK,
    MODE_CHANGED,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    NOTICE_SAVED,
    PRIVACY_CHANGED,
    READ_VERSION,
    REPEAT_DECLINED,
    REPEAT_OFFERED,
    REPLY_READY,
    ROUTE_DECIDED,
    RUN_SEEN,
    SCREEN_RESULT,
    SESSION_DELETED,
    SESSION_MOVED,
    SESSION_NAMED,
    SESSION_STARTED,
    TOOL_INTENT,
    TOOL_RESULT,
    UNDO_PLANNED,
    WORKSPACE_SAVED,
)
from lamplighter.core.link import (
    project_context,
    project_message,
    project_notice,
    project_offer,
    project_owner,
    project_question,
    project_run,
    project_session,
    project_step,
    project_undo,
)
from lamplighter.core.link.session_fold import Case, Folded, SessionFold
from lamplighter.core.questions_in_a_row import with_event
from lamplighter.ports import (
    ANSWER_NOT_TAKEN,
    APPROVAL_ANSWERED,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Event,
)

# The types only a side log holds. Any other type belongs to a session's
# own stream, and either kind in the wrong stream cannot be placed.
SIDE_LOG_TYPES = frozenset(
    {
        SESSION_NAMED,
        SESSION_MOVED,
        MODE_CHANGED,
        PRIVACY_CHANGED,
        CHAT_MODEL_SET,
        CHAT_ANSWERING_SET,
        CHAT_SENT_OUT,
        RUN_SEEN,
        MESSAGE_TAKEN_BACK,
        ANSWER_SAVED,
        REPEAT_OFFERED,
        REPEAT_DECLINED,
    }
)

# The case of each type the session's own stream holds. A type the code
# reads that has no case here changes nothing of its own, though its
# outside text may still mark the session.
OWN_CASES: Mapping[str, Case] = {
    SESSION_STARTED: project_session.session_started,
    RUN_STARTED: project_run.run_started,
    MODEL_REQUEST: project_run.model_request,
    MODEL_RESPONSE: project_run.model_response,
    ACCOUNT_PICKED: project_run.account_picked,
    ROUTE_DECIDED: project_run.route_decided,
    COMPACTION: project_context.compaction,
    CONTEXT_TRIMMED: project_context.context_trimmed,
    LIMIT_HIT: project_run.limit_hit,
    CANCELLED: project_run.cancelled,
    CHECK_VERDICT: project_run.check_verdict,
    WORKSPACE_SAVED: project_run.workspace_saved,
    RUN_END: project_run.run_end,
    USER_MESSAGE: project_message.user_message,
    REPLY_READY: project_message.reply_ready,
    APPROVAL_ASKED: project_question.approval_asked,
    APPROVAL_ANSWERED: project_question.approval_answered,
    APPROVAL_EXPIRED: project_question.approval_expired,
    APPROVAL_SUPERSEDED: project_question.approval_superseded,
    NOTICE_SAVED: project_notice.notice_saved,
    TOOL_INTENT: project_step.tool_intent,
    TOOL_RESULT: project_step.tool_result,
    SCREEN_RESULT: project_step.screen_result,
    ANSWER_NOT_TAKEN: project_question.answer_not_taken,
    SESSION_DELETED: project_owner.session_deleted,
    UNDO_PLANNED: project_undo.undo_planned,
    EFFECTS_UNDONE: project_undo.effects_undone,
}

# The types of a run's events that its totals are summed from, as the
# day's report sums them. Each is kept with the run as it arrives.
SUMMED_TYPES = frozenset(
    {
        MODEL_REQUEST,
        MODEL_RESPONSE,
        COMPACTION_REQUEST,
        COMPACTION,
        ROUTE_DECIDED,
        TOOL_RESULT,
        RUN_END,
    }
)

# The case of each type a side log holds.
SIDE_CASES: Mapping[str, Case] = {
    MODE_CHANGED: project_session.mode_changed,
    PRIVACY_CHANGED: project_session.privacy_changed,
    CHAT_SENT_OUT: project_session.chat_sent_out,
    CHAT_MODEL_SET: project_session.chat_model_set,
    CHAT_ANSWERING_SET: project_session.chat_answering_set,
    ANSWER_SAVED: project_question.answer_saved,
    SESSION_NAMED: project_owner.session_named,
    SESSION_MOVED: project_owner.session_moved,
    MESSAGE_TAKEN_BACK: project_owner.message_taken_back,
    RUN_SEEN: project_run.run_seen,
    REPEAT_OFFERED: project_offer.repeat_offered,
    REPEAT_DECLINED: project_offer.repeat_declined,
}


def fold(state: SessionFold, event: Event) -> Folded:
    """Give the fold after one event of the session, and what it changed.

    An event of another session is a mistake of the caller's, not of the
    log, so it raises.
    """
    if event.session_id not in (state.session_id, state.side_log):
        raise ValueError(f"event {event.event_id} is not of session {state.session_id}")
    if state.outside.look:
        # What a look found is told in its check's chat, and nothing else of it
        # is for you. With no session in its fold, no list and no page has it.
        return Folded(state, (), True)
    unplaced = Folded(state, (), False)
    if not _fits_its_stream(state, event):
        return unplaced
    on_side = event.session_id == state.side_log
    case = (SIDE_CASES if on_side else OWN_CASES).get(event.type)
    moved = (
        state if on_side else _with_run_event(_with_newest_time(state, event), event)
    )
    folded = Folded(moved, (), True) if case is None else case(moved, event)
    if folded is None:
        # The worker marks a session that holds outside text by any event
        # of it, so an event the fold cannot place still marks it.
        folded = unplaced
    if on_side:
        return folded
    counted = with_event(folded.fold.in_a_row, event)
    folded = replace(folded, fold=replace(folded.fold, in_a_row=counted))
    # Each of these reads any event, whatever its own case made of it.
    for also in (
        project_session.read_outside,
        project_session.held,
        project_session.awaiting_sign_in,
    ):
        folded = also(folded, event)
    return folded


def _fits_its_stream(state: SessionFold, event: Event) -> bool:
    # A type or version this code does not read was written by newer code,
    # and the fold never guesses at it. Each stream holds its own types, and
    # the session's own stream begins with its one `session_started`.
    if READ_VERSION.get(event.type) != event.v:
        return False
    if event.session_id == state.side_log:
        return event.type in SIDE_LOG_TYPES
    if event.type in SIDE_LOG_TYPES:
        return False
    return (event.type == SESSION_STARTED) == (state.session is None)


def _with_run_event(state: SessionFold, event: Event) -> SessionFold:
    # The run's totals are summed from its own events, so each is kept as
    # it arrives, whether or not its type has a case of its own yet.
    run = state.run
    if run is None or event.run_id != run.id or event.type not in SUMMED_TYPES:
        return state
    return replace(state, run_events=(*state.run_events, event))


def _with_newest_time(state: SessionFold, event: Event) -> SessionFold:
    # A session's newest time and place move with each event of its own
    # stream, and are sent with the session's next change. The owner's own
    # acts in the side log, such as marking a run seen, do not move them,
    # so a list sorted by the time does not reorder when the owner looks,
    # and a rename does not stop a delete the owner asked for. A writer
    # stamps its time before its transaction, so an event later in `pos`
    # may carry an earlier time: the later of the two is kept.
    if state.session is None:
        return state
    newest = max(state.session.last_at, event.at)
    moved_on = replace(state.session, last_at=newest, newest_pos=event.pos)
    return replace(state, session=moved_on)
