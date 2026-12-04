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
REPLY_READY = "reply_ready"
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

# The payload version of each type this code reads. A newer version was
# written by newer code, and old code never guesses at its meaning.
READ_VERSION = {
    SESSION_STARTED: 1,
    RUN_STARTED: 4,
    USER_MESSAGE: 3,
    MODEL_REQUEST: 4,
    MODEL_RESPONSE: 1,
    TOOL_INTENT: 1,
    TOOL_RESULT: 1,
    LIMIT_HIT: 1,
    CANCELLED: 1,
    REPLY_READY: 2,
    RUN_END: 1,
    ROUTE_DECIDED: 1,
    CONTEXT_TRIMMED: 1,
    COMPACTION_REQUEST: 1,
    COMPACTION: 1,
    CONTEXT_TOO_LARGE: 1,
    APPROVAL_ASKED: 2,
    APPROVAL_ANSWERED: 1,
    APPROVAL_EXPIRED: 1,
    APPROVAL_SUPERSEDED: 1,
    MEMORY_SNAPSHOT: 1,
    MEMORY_CANDIDATE: 1,
    CHECK_VERDICT: 1,
    SCREEN_RESULT: 1,
    UNDO_PLANNED: 1,
    EFFECTS_UNDONE: 1,
    ANSWER_NOT_TAKEN: 1,
    WORKSPACE_SAVED: 1,
    WORKSPACE_MARKED: 1,
    WAKE_CHECKED: 1,
}
