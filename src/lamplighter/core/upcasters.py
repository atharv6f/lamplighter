"""The upcasters that bring events saved by older code up to the versions read now."""

from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    CHECK_VERDICT,
    COMPACTION,
    MEMORY_CANDIDATE,
    MEMORY_SNAPSHOT,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    REPLY_READY,
    ROUTE_DECIDED,
    SESSION_DELETED,
    SESSION_STARTED,
    WORKSPACE_MARKED,
)
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    CLAIMS,
    CLAIMS_CHECK_HASH,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    JsonObject,
    Upcasters,
)


def _run_started_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Every run before kept sessions existed was an ordinary one.
    del at
    return {**payload, "private": False}


def _run_started_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Before a job could name a check, every run was judged by the claim
    # check.
    del at
    return {**payload, "check": {"name": CLAIMS, "hash": CLAIMS_CHECK_HASH}}


def _run_started_from_3(payload: JsonObject, at: str) -> JsonObject:
    # Before repairs, every run was a first attempt.
    del at
    return {**payload, "attempt": 0}


def _run_started_from_4(payload: JsonObject, at: str) -> JsonObject:
    # A run of a coding chat also holds its copy and what the copy was made
    # from, and each has the mark of its own.
    named = _kept_here_from_private(payload, at)
    copy, asked = named.get("workspace"), named.get("asked")
    if isinstance(copy, dict):
        named = {**named, "workspace": _kept_here_from_private(copy, at)}
    if isinstance(asked, dict) and isinstance(asked["request"], dict):
        request = _kept_here_from_private(asked["request"], at)
        named = {**named, "asked": {**asked, "request": request}}
    return named


def _kept_here_from_private(payload: JsonObject, at: str) -> JsonObject:
    # What is kept on this Mac was called private. The value is the same, so
    # what was closed to a paid model stays closed.
    del at
    return {
        "kept_here" if key == "private" else key: value
        for key, value in payload.items()
    }


def _workspace_marked_from_1(payload: JsonObject, at: str) -> JsonObject:
    # The mark itself was the word.
    del at
    mark = payload["mark"]
    return {**payload, "mark": "kept_here" if mark == "private" else mark}


def _user_message_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before the times were kept, a message was your own words, sent and
    # seen when its event was saved, and no job's brief.
    return {
        **payload,
        "outside": False,
        "sent_at": at,
        "received_at": at,
        "job_id": None,
    }


def _user_message_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Before repairs, no message started one.
    del at
    return {**payload, "repair": None}


def _reply_ready_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before repairs, every reply was sent and no repair followed one, so
    # none kept its own text apart.
    del at
    return {**payload, "held": False, "repair": False, "own_text": None}


def _reply_ready_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Every reply then ended with a footer whose first line was its check's,
    # which no words of the model could follow, so the last blank line parts
    # the two. No reply was compared with the record.
    del at
    _, gap, under = str(payload.get("text")).rpartition("\n\n")
    footer = under if gap and under.startswith("[Check: ") else None
    return {**payload, "footer": footer, "differs": False}


def _model_request_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before routes, the settings held one model, and it had no name.
    del at
    return {**payload, "model_name": None}


def _model_request_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Before the prompt was sized, a request had no size and no estimate,
    # and named no blob of its own.
    del at
    return {**payload, "size_bytes": None, "estimate": None, "blobs": []}


def _model_request_from_3(payload: JsonObject, at: str) -> JsonObject:
    # Before a request saved the hash of what its history was shown under,
    # nothing says what that was. None never matches a hash, so a reply to
    # it goes back with no reasoning.
    del at
    return {**payload, "built_under": None}


def _approval_asked_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before questions had buttons, every question took a typed yes, so
    # none needed its code.
    del at
    return {**payload, "code_reason": None}


def _approval_asked_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Before the owner link showed a question whole, a question did not
    # save the kind of change it asked about, nor whether it leaves the Mac.
    del at
    return {**payload, "action_class": None, "outward": None}


def _check_verdict_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before a job's check ran its repository's tests, no verdict said
    # what it found of a copy's saved tree.
    del at
    return {**payload, "tests": None}


def _session_started_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before sessions had modes, each one ran in the one mode there was,
    # which a null mode stands for.
    del at
    return {**payload, "mode": None}


def _user_message_from_3(payload: JsonObject, at: str) -> JsonObject:
    # Before the owner link, a message came in on its session's first
    # channel, since no session moved, and no skill was picked for it.
    # The channel is left null here and read as that one where the
    # session is known, because an upcaster is given no session.
    del at
    return {**payload, "channel": None, "skill": None}


def _approval_answered_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before the owner link, an answer came in on its session's channel,
    # was never marked unexpected and brought no proof.
    del at
    return {**payload, "channel": None, "unexpected": False, "proof": None}


def _run_end_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before second looks, no run named a reason to look at it again.
    del at
    return {**payload, "second_look": []}


def _run_end_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Before a job's run was asked how the job went, none said.
    del at
    return {**payload, "job_ending": None}


def _reply_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before the cache was kept for an hour, no reply stored a token for one.
    # A reply whose server gave no counts has none to add to.
    del at
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return payload
    return {**payload, "usage": {**usage, "cache_write_hour": 0}}


def _session_deleted_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before a deleted session was kept for 30 days, it was exported first,
    # and the event was its own notice of where. Nothing of it was kept.
    del at
    return {
        "session": payload["session"],
        "events": payload["events"],
        "for_good": True,
    }


def _session_deleted_from_2(payload: JsonObject, at: str) -> JsonObject:
    # Before what a deleted chat had spent stayed counted, it was not saved.
    del at
    return {**payload, "spent": []}


UPCASTERS: Upcasters = {
    (SESSION_DELETED, 1): _session_deleted_from_1,
    (SESSION_DELETED, 2): _session_deleted_from_2,
    (SESSION_STARTED, 1): _session_started_from_1,
    (RUN_STARTED, 1): _run_started_from_1,
    (RUN_STARTED, 2): _run_started_from_2,
    (RUN_STARTED, 3): _run_started_from_3,
    (RUN_STARTED, 4): _run_started_from_4,
    (ROUTE_DECIDED, 1): _kept_here_from_private,
    (MEMORY_SNAPSHOT, 1): _kept_here_from_private,
    (MEMORY_CANDIDATE, 1): _kept_here_from_private,
    (WORKSPACE_MARKED, 1): _workspace_marked_from_1,
    (USER_MESSAGE, 1): _user_message_from_1,
    (USER_MESSAGE, 2): _user_message_from_2,
    (USER_MESSAGE, 3): _user_message_from_3,
    (APPROVAL_ANSWERED, 1): _approval_answered_from_1,
    (RUN_END, 1): _run_end_from_1,
    (RUN_END, 2): _run_end_from_2,
    (REPLY_READY, 1): _reply_ready_from_1,
    (REPLY_READY, 2): _reply_ready_from_2,
    (MODEL_REQUEST, 1): _model_request_from_1,
    (MODEL_REQUEST, 2): _model_request_from_2,
    (MODEL_REQUEST, 3): _model_request_from_3,
    (MODEL_RESPONSE, 1): _reply_from_1,
    (COMPACTION, 1): _reply_from_1,
    (APPROVAL_ASKED, 1): _approval_asked_from_1,
    (APPROVAL_ASKED, 2): _approval_asked_from_2,
    (CHECK_VERDICT, 1): _check_verdict_from_1,
}
