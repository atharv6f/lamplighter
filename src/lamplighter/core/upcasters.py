"""The upcasters that bring events saved by older code up to the versions read now."""

from lamplighter.core.event_types import MODEL_REQUEST
from lamplighter.ports import RUN_STARTED, JsonObject, Upcasters


def _run_started_from_1(payload: JsonObject) -> JsonObject:
    # Every run before private sessions existed was an ordinary one.
    return {**payload, "private": False}


def _model_request_from_1(payload: JsonObject) -> JsonObject:
    # Before routes, the settings held one model, and it had no name.
    return {**payload, "model_name": None}


def _model_request_from_2(payload: JsonObject) -> JsonObject:
    # Before the prompt was sized, a request had no size and no estimate,
    # and named no blob of its own.
    return {**payload, "size_bytes": None, "estimate": None, "blobs": []}


def _model_request_from_3(payload: JsonObject) -> JsonObject:
    # Before a request saved the hash of what its history was shown under,
    # nothing says what that was. None never matches a hash, so a reply to
    # it goes back with no reasoning.
    return {**payload, "built_under": None}


UPCASTERS: Upcasters = {
    (RUN_STARTED, 1): _run_started_from_1,
    (MODEL_REQUEST, 1): _model_request_from_1,
    (MODEL_REQUEST, 2): _model_request_from_2,
    (MODEL_REQUEST, 3): _model_request_from_3,
}
