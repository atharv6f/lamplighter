"""Maps what Ollama reports as wrong to this repo's failure kinds."""

from lamplighter.adapters.ollama.parts import ADAPTER
from lamplighter.adapters.too_large_words import says_too_large
from lamplighter.adapters.wire_json import Unreadable, parse_object
from lamplighter.ports import Failure, FailureKind, JsonValue

_KIND_BY_STATUS: dict[int, FailureKind] = {
    400: "invalid_input",
    401: "needs_user",
    403: "needs_user",
    404: "fatal",
    408: "transient",
    413: "too_large",
    429: "throttled",
    503: "unavailable",
    504: "timeout",
}
# An error is one text with no code. These are its words for a model that
# does not fit in the Mac's memory now.
_NO_MEMORY = ("out of memory", "not enough memory", "insufficient memory")
_RETRIED: frozenset[FailureKind] = frozenset(
    {"transient", "throttled", "timeout", "unavailable"}
)
_MESSAGE_BY_KIND: dict[FailureKind, str] = {
    "transient": "Ollama had a fault that may clear by itself.",
    "throttled": "Ollama asked for a slower pace.",
    "timeout": "Ollama did not answer in time.",
    "unavailable": "Ollama could not be reached or cannot run the model now.",
    "invalid_input": "Ollama rejected the request as wrong.",
    "too_large": "The request is larger than the model's context window.",
    "needs_user": "Ollama refused the request's access.",
    "fatal": "Ollama answered in a way this adapter cannot use.",
}


def failure(kind: FailureKind, detail: dict[str, JsonValue]) -> Failure:
    """Build a Failure of this adapter. A model call never changes the world."""
    return Failure(
        kind=kind,
        effect="none",
        message=_MESSAGE_BY_KIND[kind],
        source=f"ModelClient/{ADAPTER}",
        detail=detail,
    )


def failure_for_error(status: int, error: object) -> Failure:
    """Give the Failure for the value under `error`, with the status it came with."""
    text = str(error)
    detail: dict[str, JsonValue] = {"status": status, "provider_message": text}
    if says_too_large(text):
        return failure("too_large", detail)
    if any(words in text.lower() for words in _NO_MEMORY):
        return failure("unavailable", {**detail, "memory": "full"})
    return failure(_kind(status), detail)


def failure_for_response(status: int, body: bytes) -> Failure:
    """Give the Failure for a response whose status is not 200."""
    try:
        error: object = parse_object(body.decode("utf-8", "replace")).get("error")
    except Unreadable:
        error = None
    if error is None:
        return failure(_kind(status), {"status": status})
    return failure_for_error(status, error)


def may_retry(why: Failure) -> bool:
    """Say whether a call that ended with this failure may be tried again.

    The same request would most likely give a reply the model got wrong
    again, and a model that does not fit in memory is not loaded a second
    time a moment later.
    """
    lasting = "model_output" in why.detail or "memory" in why.detail
    return why.kind in _RETRIED and not lasting


def _kind(status: int) -> FailureKind:
    if status in _KIND_BY_STATUS:
        return _KIND_BY_STATUS[status]
    return "transient" if status >= 500 else "invalid_input"
