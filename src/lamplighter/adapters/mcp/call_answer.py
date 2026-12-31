"""What a connector call's last answer becomes: the model's result, or a failure.

A read changed nothing, so every failure of one has effect "none". A
change that may have begun has effect "unknown" whenever the server
might have done part of it, and the provider never sends it again.
"""

from collections.abc import Mapping
from typing import Any, cast

from lamplighter.adapters.mcp.result_text import result_text
from lamplighter.adapters.mcp.undo_recipe import recipe
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    Compensated,
    ConnectorRow,
    Failure,
    FailureEffect,
    FailureKind,
    ImagePart,
    JsonObject,
    JsonValue,
    ToolResult,
    where_to_sign_in,
)

SOURCE = "ToolProvider/mcp"
# The JSON-RPC codes a server gives before it runs anything: bad
# arguments, a confirmation it wants on its side, no such method, and
# MCP's own code for a tool it will not run now.
_INVALID_PARAMS = -32602
_NEEDS_CONFIRMATION = -32021
_REFUSED_BEFORE_RUNNING = (-32601, -32022)
# How much of a server's own words a failure keeps for the log.
_DETAIL_CHARS = 2_000


def answer(
    row: ConnectorRow,
    server: str,
    sent: JsonObject,
    got: Mapping[str, Any] | SessionFailure,
    images: Mapping[int, ImagePart],
) -> ToolResult | Failure:
    """Give the port's answer to a call whose session gave this.

    `got` is the result object, or the failure left after the provider's
    one new try for a sign-in or a broken connection. `sent` is the call's
    arguments with the row's fixed values in, which an undo may need.
    `images` are the images of `got` that were kept, by their blocks' places.
    """
    if isinstance(got, SessionFailure):
        if got.kind == "protocol_error" and got.code == _INVALID_PARAMS:
            return _arguments_refused(server, got)
        return _failed(row, server, got)
    if not _well_formed(got):
        unreadable = SessionFailure("bad_reply", "The result had no known shape.")
        return _failed(row, server, unreadable)
    text, seen = result_text(got, images), tuple(images.values())
    read = row.action_class == "read"
    if got.get("isError") is True:
        if read:
            # The model reads the server's words and may try again.
            return ToolResult(text, is_error=True, effect="none", images=seen)
        return _failure(
            "unavailable",
            "unknown",
            f"{row.model_name} said it failed. It may have changed something, so"
            " it is not tried again.",
            {"server_text": text[:_DETAIL_CHARS]},
        )
    if read:
        return ToolResult(text, is_error=False, effect="none", images=seen)
    undo = None if row.undo is None else recipe(server, row.undo, sent, got)
    return ToolResult(text, is_error=False, effect="done", undo=undo, images=seen)


def _arguments_refused(server: str, got: SessionFailure) -> ToolResult:
    # The core's check passed these arguments, so the server holds a rule
    # its schema did not state. The port says a mistake the model can fix
    # is an error result, and the server's words say what to fix.
    said = f": {got.detail}" if got.detail else "."
    return ToolResult(
        f"{server} refused the call's arguments{said}",
        is_error=True,
        effect="none",
        refused=True,
    )


def compensation(
    server: str, got: Mapping[str, Any] | SessionFailure
) -> Compensated | Failure:
    """Give the compensator's answer to an undo call whose session gave this.

    The undo is a change, so a failure after the call was sent has effect
    "unknown". Arguments the server refused ran nothing.
    """
    if isinstance(got, SessionFailure):
        if got.kind == "protocol_error" and got.code == _INVALID_PARAMS:
            said = f": {got.detail}" if got.detail else "."
            refused = f"{server} refused the undo's arguments{said}"
            return _failure("invalid_input", "none", refused, _detail(got))
        return _refused_before_running(server, got) or _change_failed(server, got)
    if not _well_formed(got):
        unreadable = SessionFailure("bad_reply", "The result had no known shape.")
        return _change_failed(server, unreadable)
    return Compensated(is_error=got.get("isError") is True, text=result_text(got))


def sign_in_missing(server: str) -> Failure:
    """Give the failure of a server that asks for a sign-in its mapping file lacks.

    A refused call ran nothing, and no token can be given to it.
    """
    return Failure(
        "denied",
        "none",
        f"{server} asks for a sign-in, and its mapping file has none.",
        SOURCE,
    )


def cannot_answer(server: str) -> Failure:
    """Give the failure of a call whose server asked, before running it, for input.

    It is input your yes cannot give, and nothing you do here would change
    that, so the kind is `denied`. Nothing ran, so its effect is "none"
    whatever the row's class.
    """
    return Failure("denied", "none", _asked_for_input(server), SOURCE)


def unsent(server: str, got: SessionFailure) -> Failure:
    """Give the failure of a call that was never sent, as opening its session failed.

    Nothing reached the server, so its effect is "none" whatever the row's
    class.
    """
    return _refused_before_running(server, got) or _read_failed(server, got)


def _well_formed(result: Mapping[str, Any]) -> bool:
    # Only what this file and the text rules read is checked: the rest of
    # a result is the server's business. MCP lets `structuredContent` be any
    # JSON value, so a list or a `null` is as good as an object.
    content = result.get("content", [])
    if not isinstance(content, list):
        return False
    for block in cast(list[object], content):
        if not isinstance(block, dict):
            return False
        held = cast(dict[str, object], block)
        if not isinstance(held.get("type"), str):
            return False
        if held["type"] == "text" and not isinstance(held.get("text"), str):
            return False
    return isinstance(result.get("isError", False), bool)


def _failed(row: ConnectorRow, server: str, got: SessionFailure) -> Failure:
    refused = _refused_before_running(server, got)
    if refused is not None:
        return refused
    if row.action_class == "read":
        return _read_failed(server, got)
    return _change_failed(server, got)


def _refused_before_running(server: str, got: SessionFailure) -> Failure | None:
    # Each of these says the server ran nothing, for a read or a change.
    detail = _detail(got)
    if got.kind == "protocol_error" and got.code == _NEEDS_CONFIRMATION:
        return _failure(
            "denied",
            "none",
            f"{server} wants a confirmation on its side, which Lamplighter does not"
            " give, so the call was not made.",
            detail,
        )
    if got.kind == "protocol_error" and got.code in _REFUSED_BEFORE_RUNNING:
        return _failure(
            "unavailable", "none", f"{server} refused to run the call.", detail
        )
    if got.kind == "sign_in_needed":
        return _failure(
            "needs_user",
            "none",
            f"{server} needs you to sign in again {where_to_sign_in(server)}.",
            detail,
        )
    if got.kind == "throttled":
        wait = None if got.retry_after_s is None else got.retry_after_s * 1000
        return Failure(
            "throttled",
            "none",
            f"{server} asked Lamplighter to wait before calling it again.",
            SOURCE,
            retry_after_ms=wait,
            detail=detail,
        )
    if got.kind == "left_alone":
        return _failure("conflict", "none", got.message, detail)
    if got.kind == "unreachable":
        return _failure(
            "unavailable", "none", f"{server} could not be reached.", detail
        )
    return None


def _read_failed(server: str, got: SessionFailure) -> Failure:
    detail = _detail(got)
    if got.kind == "timed_out":
        return _failure("timeout", "none", f"{server} did not answer in time.", detail)
    if got.kind == "input_required":
        return _failure("denied", "none", _asked_for_input(server), detail)
    if got.kind == "server_ended":
        return _failure(
            "unavailable",
            "none",
            f"The connection to {server} broke, so the call did not finish.",
            detail,
        )
    # Another protocol error, or an answer that could not be read.
    return _failure("unavailable", "none", f"{server}'s call failed.", detail)


def _change_failed(server: str, got: SessionFailure) -> Failure:
    detail = _detail(got)
    if got.kind == "timed_out":
        return _failure(
            "timeout",
            "unknown",
            f"{server} did not answer in time, so the change may have happened.",
            detail,
        )
    if got.kind == "input_required":
        return _failure("denied", "unknown", _asked_for_input(server), detail)
    if got.kind == "server_ended":
        return _failure(
            "unavailable",
            "unknown",
            f"The connection to {server} broke during the call, so it may have"
            " happened.",
            detail,
        )
    # An internal error may come after part of the work, and an answer that
    # could not be read may hide one that said it was done.
    return _failure(
        "unavailable",
        "unknown",
        f"{server}'s call failed, and the change may have happened.",
        detail,
    )


def _asked_for_input(server: str) -> str:
    return (
        f"{server} asked for something Lamplighter cannot give, so the call did"
        " not finish."
    )


def _detail(got: SessionFailure) -> JsonObject:
    detail: dict[str, JsonValue] = {"session": got.kind, "said": got.message}
    if got.code is not None:
        detail["code"] = got.code
    if got.detail:
        detail["server_text"] = got.detail[:_DETAIL_CHARS]
    return detail


def _failure(
    kind: FailureKind, effect: FailureEffect, message: str, detail: JsonObject
) -> Failure:
    return Failure(kind, effect, message, SOURCE, detail=detail)
