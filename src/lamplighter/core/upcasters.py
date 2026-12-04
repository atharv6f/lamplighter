"""The upcasters that bring events saved by older code up to the versions read now."""

from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    CHECK_VERDICT,
    MODEL_REQUEST,
    REPLY_READY,
)
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    RUN_STARTED,
    USER_MESSAGE,
    JsonObject,
    Upcasters,
)


def _run_started_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Every run before private sessions existed was an ordinary one.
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


def _check_verdict_from_1(payload: JsonObject, at: str) -> JsonObject:
    # Before a job's check ran its repository's tests, no verdict said
    # what it found of a copy's saved tree.
    del at
    return {**payload, "tests": None}


UPCASTERS: Upcasters = {
    (RUN_STARTED, 1): _run_started_from_1,
    (RUN_STARTED, 2): _run_started_from_2,
    (RUN_STARTED, 3): _run_started_from_3,
    (USER_MESSAGE, 1): _user_message_from_1,
    (USER_MESSAGE, 2): _user_message_from_2,
    (REPLY_READY, 1): _reply_ready_from_1,
    (MODEL_REQUEST, 1): _model_request_from_1,
    (MODEL_REQUEST, 2): _model_request_from_2,
    (MODEL_REQUEST, 3): _model_request_from_3,
    (APPROVAL_ASKED, 1): _approval_asked_from_1,
    (CHECK_VERDICT, 1): _check_verdict_from_1,
}
