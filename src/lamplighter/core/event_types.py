"""The names of the event types the loop writes, and the version it reads of each."""

from lamplighter.ports import (
    ANSWER_NOT_TAKEN,
    APPROVAL_ANSWERED,
    EFFECTS_UNDONE,
    RUN_END,
    RUN_STARTED,
    UNDO_PLANNED,
    USER_MESSAGE,
    WAKE_CHECKED,
)

SESSION_STARTED = "session_started"
MODEL_REQUEST = "model_request"
MODEL_RESPONSE = "model_response"
TOOL_INTENT = "tool_intent"
TOOL_RESULT = "tool_result"
LIMIT_HIT = "limit_hit"
CANCELLED = "cancelled"
# The account each call of an account's tool goes to, and why.
ACCOUNT_PICKED = "account_picked"
REPLY_READY = "reply_ready"
# Whether your newest message, read again by itself, asks for a change on one of
# Lamplighter's own pages that a chat which has read outside text wants to make.
SECOND_READING = "second_reading"
# A whole reply given back to the model, once in a run, as the record says otherwise.
REPLY_SENT_BACK = "reply_sent_back"
ROUTE_DECIDED = "route_decided"
CONTEXT_TRIMMED = "context_trimmed"
COMPACTION_REQUEST = "compaction_request"
COMPACTION = "compaction"
CONTEXT_TOO_LARGE = "context_too_large"
APPROVAL_ASKED = "approval_asked"
APPROVAL_EXPIRED = "approval_expired"
APPROVAL_SUPERSEDED = "approval_superseded"
MEMORY_SNAPSHOT = "memory_snapshot"
MEMORY_CANDIDATE = "memory_candidate"
CHECK_VERDICT = "check_verdict"
SCREEN_RESULT = "screen_result"
WORKSPACE_SAVED = "workspace_saved"
WORKSPACE_MARKED = "workspace_marked"
# A call held because you keep all work on this Mac: once, when first held.
OUTWARD_HELD = "outward_held"
# A run that waits for you to sign in again: once, when it begins to wait.
SIGN_IN_AWAITED = "sign_in_awaited"
# You signed in again, so a run that waited goes on, with a note to its model.
SIGNED_IN_AGAIN = "signed_in_again"
# A model call dropped before its reply was whole, since a chat needed the
# model or you paused all work: the request is no step of the run, which
# asks again later.
MODEL_GAVE_WAY = "model_gave_way"
# What a text that a job was about to send by itself was found to hold, before
# it went out or was held.
SEND_READ = "send_read"
# What the owner link saves in a session's side log, a stream of its own
# beside the session, so an owner's act never takes the run's place in it.
SESSION_NAMED = "session_named"
SESSION_MOVED = "session_moved"
MODE_CHANGED = "mode_changed"
# Written by the switch for private chats, which is gone. It is still read.
PRIVACY_CHANGED = "privacy_changed"
CHAT_MODEL_SET = "chat_model_set"
# How much a chat's model thinks and how long its answers are.
CHAT_ANSWERING_SET = "chat_answering_set"
# Your yes to send all of a chat that this Mac's model answered to another one.
CHAT_SENT_OUT = "chat_sent_out"
RUN_SEEN = "run_seen"
MESSAGE_TAKEN_BACK = "message_taken_back"
ANSWER_SAVED = "answer_saved"
# A chat offered to do the same again every week, and you said no to that.
REPEAT_OFFERED = "repeat_offered"
REPEAT_DECLINED = "repeat_declined"
# What the service saves in its own session: its notices, and that a session
# was deleted, was brought back, or is gone for good.
NOTICE_SAVED = "notice_saved"
SESSION_DELETED = "session_deleted"
SESSION_BROUGHT_BACK = "session_brought_back"
SESSION_EMPTIED = "session_emptied"
# What work outside a run spent, saved in the service's own session so
# the day's caps count it.
SPEND_NOTED = "spend_noted"
# A start of the service that pings the heartbeat, so what left this Mac
# counts the pings from their schedule.
PINGS_BEGAN = "pings_began"

# The payload version of each type this code reads. A newer version was
# written by newer code, and old code never guesses at its meaning.
READ_VERSION = {
    SESSION_STARTED: 2,
    RUN_STARTED: 4,
    USER_MESSAGE: 4,
    MODEL_REQUEST: 4,
    MODEL_RESPONSE: 2,
    TOOL_INTENT: 1,
    TOOL_RESULT: 1,
    LIMIT_HIT: 1,
    CANCELLED: 1,
    ACCOUNT_PICKED: 1,
    REPLY_READY: 3,
    REPLY_SENT_BACK: 1,
    RUN_END: 3,
    ROUTE_DECIDED: 1,
    CONTEXT_TRIMMED: 1,
    COMPACTION_REQUEST: 1,
    COMPACTION: 2,
    CONTEXT_TOO_LARGE: 1,
    APPROVAL_ASKED: 3,
    APPROVAL_ANSWERED: 2,
    APPROVAL_EXPIRED: 1,
    APPROVAL_SUPERSEDED: 1,
    MEMORY_SNAPSHOT: 1,
    MEMORY_CANDIDATE: 1,
    CHECK_VERDICT: 2,
    SCREEN_RESULT: 1,
    UNDO_PLANNED: 1,
    EFFECTS_UNDONE: 1,
    ANSWER_NOT_TAKEN: 1,
    WORKSPACE_SAVED: 1,
    WORKSPACE_MARKED: 1,
    OUTWARD_HELD: 1,
    SIGN_IN_AWAITED: 1,
    SIGNED_IN_AGAIN: 1,
    MODEL_GAVE_WAY: 1,
    SEND_READ: 1,
    WAKE_CHECKED: 1,
    SESSION_NAMED: 1,
    SESSION_MOVED: 1,
    MODE_CHANGED: 1,
    PRIVACY_CHANGED: 1,
    CHAT_MODEL_SET: 1,
    CHAT_ANSWERING_SET: 1,
    CHAT_SENT_OUT: 1,
    RUN_SEEN: 1,
    MESSAGE_TAKEN_BACK: 1,
    ANSWER_SAVED: 1,
    REPEAT_OFFERED: 1,
    REPEAT_DECLINED: 1,
    NOTICE_SAVED: 1,
    SPEND_NOTED: 1,
    SESSION_DELETED: 3,
    SESSION_BROUGHT_BACK: 1,
    SESSION_EMPTIED: 1,
    PINGS_BEGAN: 1,
    SECOND_READING: 1,
}
