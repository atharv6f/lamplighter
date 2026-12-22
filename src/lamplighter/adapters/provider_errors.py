"""Maps what a provider of OpenAI's formats reports as wrong to failure kinds."""

from collections.abc import Mapping
from typing import Any, Protocol

from lamplighter.adapters.retry_after import retry_after_ms
from lamplighter.adapters.wire_json import (
    Unreadable,
    object_or_empty,
    parse_object,
)
from lamplighter.ports import Failure, FailureKind, JsonValue

_KIND_BY_STATUS: dict[int, FailureKind] = {
    400: "invalid_input",
    401: "needs_user",
    402: "out_of_credit",
    403: "needs_user",
    404: "fatal",
    408: "transient",
    409: "transient",
    413: "too_large",
    429: "throttled",
    503: "unavailable",
    504: "timeout",
}
# A code says more than the status it comes with: a spent balance and a
# request to slow down are both a 429, and only a person can fix the first.
_KIND_BY_CODE: dict[str, FailureKind] = {
    "server_error": "transient",
    "rate_limit_exceeded": "throttled",
    "insufficient_quota": "out_of_credit",
    "billing_hard_limit_reached": "needs_user",
    "invalid_api_key": "needs_user",
    "context_length_exceeded": "too_large",
    "invalid_prompt": "invalid_input",
    "bio_policy": "invalid_input",
    "misalignment_policy_violation": "invalid_input",
    # What OpenAI says of a ChatGPT plan. A limit that is reached is not a
    # request to slow down: it may take hours or days to be over.
    "subscription_sharing_usage_limit_exceeded": "out_of_credit",
    "subscription_sharing_user_not_eligible": "needs_user",
    "subscription_sharing_invalid_user": "needs_user",
    "subscription_sharing_usage_unavailable": "unavailable",
    "subscription_sharing_user_unavailable": "unavailable",
    "subscription_sharing_unsupported_capability": "invalid_input",
}
# A code whose failure needs other words than its kind's.
_MESSAGE_BY_CODE = {
    "subscription_sharing_usage_limit_exceeded": (
        "You've reached the usage limit of your ChatGPT plan."
    ),
    "subscription_sharing_user_not_eligible": (
        "ChatGPT doesn't let Lamplighter use this account's plan."
    ),
}
# What a message says where neither the code nor the status tells. In order:
# a prompt over the window at OpenRouter, vLLM and DeepSeek, then at Google;
# and a wrong key at Google, which answers one with a 400.
_KIND_BY_WORDS: tuple[tuple[str, FailureKind], ...] = (
    ("maximum context length", "too_large"),
    ("exceeds the maximum number of tokens", "too_large"),
    ("pass a valid api key", "needs_user"),
)
_RETRIED: frozenset[FailureKind] = frozenset(
    {"transient", "throttled", "timeout", "unavailable"}
)
# The adapter writes these itself. A provider's own message may quote part of
# a request, so it goes into `detail` and never into `message`.
_MESSAGE_BY_KIND: dict[FailureKind, str] = {
    "transient": "{} had a problem and couldn't answer.",
    "throttled": "{} is getting too many requests.",
    "timeout": "{} didn't answer in time.",
    "unavailable": "Couldn't get an answer from {}.",
    "invalid_input": "{} rejected the request.",
    "too_large": "That's more text than the model at {} can take at once.",
    "needs_user": "{} rejected your account or key.",
    "out_of_credit": "You're out of {} credit.",
    "fatal": "{} sent an answer Lamplighter can't read.",
}


class Named(Protocol):
    """A provider, as its failures name it.

    `name` is the adapter's name in a profile, and `label` the name a
    person knows the provider by.
    """

    @property
    def name(self) -> str:
        """Give the adapter's name."""
        ...

    @property
    def label(self) -> str:
        """Give the name a person knows."""
        ...


def failure(
    provider: Named,
    kind: FailureKind,
    detail: dict[str, JsonValue],
    wait_ms: int | None = None,
) -> Failure:
    """Build a Failure of this provider. A model call never changes the world."""
    words = _MESSAGE_BY_CODE.get(str(detail.get("error_code")))
    return Failure(
        kind=kind,
        effect="none",
        message=words or _MESSAGE_BY_KIND[kind].format(provider.label),
        source=f"ModelClient/{provider.name}",
        retry_after_ms=wait_ms,
        detail=detail,
    )


def failure_in_stream(provider: Named, error: dict[str, Any]) -> Failure:
    """Give the Failure for an error that arrived inside a stream.

    An error this adapter has never seen is treated as a fault that may
    clear, because one new word from the provider must not stop the service.
    """
    code = str(error.get("code"))
    # OpenRouter gives the status it had from the company behind it as the code.
    status = int(code) if code.isdecimal() else None
    kind = _kind(status, error) or "transient"
    return failure(provider, kind, _detail(error))


def failure_for_response(
    provider: Named, status: int, headers: Mapping[str, str], body: bytes
) -> Failure:
    """Give the Failure for a response whose status is not 200.

    A body that is not the documented JSON still gets one, from the status.
    Header names must be in lower case.
    """
    error = _error_in(body)
    kind = _kind(status, error) or _kind_of_unlisted(status)
    wait = retry_after_ms(headers.get("retry-after")) if kind == "throttled" else None
    detail: dict[str, JsonValue] = {
        "status": status,
        "request_id": headers.get("x-request-id"),
        **_detail(error),
    }
    return failure(provider, kind, detail, wait)


def may_retry(why: Failure) -> bool:
    """Say whether a call that ended with this failure may be tried again."""
    return why.kind in _RETRIED


def _kind(status: int | None, error: dict[str, Any]) -> FailureKind | None:
    """Give the kind the code, the words or the status names, in that order."""
    code = str(error.get("code"))
    if code in _KIND_BY_CODE:
        return _KIND_BY_CODE[code]
    said = str(error.get("message")).lower()
    for words, kind in _KIND_BY_WORDS:
        if words in said:
            return kind
    return None if status is None else _KIND_BY_STATUS.get(status)


def _kind_of_unlisted(status: int) -> FailureKind:
    if status >= 500:
        return "transient"
    # Under 400 it is no error, and no reply either: a redirect, for one.
    return "invalid_input" if status >= 400 else "fatal"


def _detail(error: dict[str, Any]) -> dict[str, JsonValue]:
    return {
        "error_type": error.get("type"),
        "error_code": error.get("code"),
        "provider_message": error.get("message"),
    }


def _error_in(body: bytes) -> dict[str, Any]:
    try:
        text = body.decode("utf-8", errors="replace").strip()
        # Google sends the error of a streamed call inside a list of one.
        if text.startswith("["):
            text = text.removeprefix("[").removesuffix("]")
        return object_or_empty(parse_object(text).get("error"))
    except Unreadable:
        # A gateway in between may answer with a page that is not the API's JSON.
        return {}
