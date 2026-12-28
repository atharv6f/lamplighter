"""The JSON-RPC 2.0 messages of MCP, and the one failure value its session gives.

MCP's client code lives in the `mcp_*.py` files at the root of `adapters/`,
so that any adapter may use it: this file, a file for each transport, and
the session. None of them is an adapter.
"""

import json
from dataclasses import dataclass
from typing import Any, Literal, cast

from lamplighter.ports import saved_json

# The two revisions of MCP this client speaks, by the spec's own names.
MODERN = "2026-07-28"
LEGACY = "2025-11-25"
# The versions a legacy server may answer `initialize` with, the one asked
# for first. A server may answer with an older version than the client
# asked for, and the client goes on in it if it speaks it. Slack's server
# answers 2025-06-18, which has the same handshake, headers and tool
# messages as the ones this client uses from 2025-11-25.
LEGACY_VERSIONS = (LEGACY, "2025-06-18")
# The keys a modern request carries in `params._meta`.
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
# The port's cap on one tool's text is 26,214,400 bytes, and a message holds
# that text and some JSON around it.
MAX_MESSAGE_BYTES = 32 * 1024 * 1024
# JSON-RPC's own code for a method the receiver does not have.
METHOD_NOT_FOUND = -32601

type FailureKind = Literal[
    "server_ended",
    "timed_out",
    "protocol_error",
    "bad_reply",
    "unreachable",
    "sign_in_needed",
    "throttled",
    "input_required",
    "left_alone",
]


@dataclass(frozen=True, slots=True)
class SessionFailure:
    """Why an MCP request has no result. A session call gives this or a result.

    `message` is written by this code, never copied from a server. `code` is
    the JSON-RPC error code of a `protocol_error`. `detail` is for logs only:
    a server's own error text, cut to 200 characters, or the last of a local
    server's standard error. `exit_status` is a local server's, when it
    ended and gave one. `retry_after_s` is the wait a `throttled` answer
    asked for, when it gave one in seconds. `supported` holds the versions
    an unsupported-version error names. A `left_alone` call looked first and
    changed nothing, and its `message` says why, in words you can read.
    """

    kind: FailureKind
    message: str
    code: int | None = None
    detail: str = ""
    exit_status: int | None = None
    retry_after_s: int | None = None
    supported: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Reply:
    """A reply to one of our requests: its id, and its result or its error."""

    id: int | str
    result: dict[str, Any] | None
    error: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class ServerRequest:
    """A request the server sent us, which only a legacy server may send."""

    id: int | str
    method: str


@dataclass(frozen=True, slots=True)
class Notification:
    """A message that wants no answer, such as progress or a log line."""

    method: str


type Incoming = Reply | ServerRequest | Notification


class RequestIds:
    """Whole numbers from 1, one counter a session, never given twice."""

    def __init__(self) -> None:
        """Start before 1."""
        self._last = 0

    def next(self) -> int:
        """Give the next id."""
        self._last += 1
        return self._last


def request(request_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
    """Build a request."""
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}


def notification(method: str, params: dict[str, Any]) -> dict[str, Any]:
    """Build a notification, which has no id and gets no reply."""
    return {"jsonrpc": "2.0", "method": method, "params": params}


def answer(request_id: int | str, result: dict[str, Any]) -> dict[str, Any]:
    """Build the result of a request the server sent."""
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def refusal(request_id: int | str) -> dict[str, Any]:
    """Build the error answer to a server request this client does not take."""
    error = {"code": METHOD_NOT_FOUND, "message": "not supported by this client"}
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def encoded(message: dict[str, Any]) -> bytes:
    """Write a message as compact UTF-8 JSON.

    JSON escapes a line break inside a text, so the bytes never hold one,
    as the stdio transport needs.
    """
    text = json.dumps(message, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


def parsed(text: str | bytes | bytearray) -> object:
    """Parse the JSON of one message from the server.

    Raises ValueError for text that is not JSON, and for JSON that holds
    NaN, an infinity or a lone surrogate. Python reads all three, a number
    too large for a float as an infinity, but none of them can be saved,
    so a server's tool text or definition with one would make a later
    save or hash raise. Raises RecursionError for JSON nested too deep.
    """
    data = json.loads(text)
    saved_json(data)
    return data


def incoming(data: object) -> Incoming | None:
    """Read one parsed message from the server, or None for one of no known shape.

    A reply holds exactly one of `result` and `error`. A message with both,
    or neither, or a `result` that is not an object, is of no known shape.
    """
    if not isinstance(data, dict):
        return None
    message = cast(dict[str, Any], data)
    if message.get("jsonrpc") != "2.0":
        return None
    method = message.get("method")
    message_id = message.get("id")
    if isinstance(method, str):
        if message_id is None:
            return Notification(method)
        return ServerRequest(message_id, method) if _is_id(message_id) else None
    if not isinstance(message_id, (int, str)) or not _is_id(message_id):
        return None
    return _reply(message_id, message)


def _reply(message_id: int | str, message: dict[str, Any]) -> Reply | None:
    has_result, has_error = "result" in message, "error" in message
    if has_result == has_error:
        return None
    if has_result:
        result = message["result"]
        if not isinstance(result, dict):
            return None
        return Reply(message_id, cast(dict[str, Any], result), None)
    error = message["error"]
    if not isinstance(error, dict):
        return None
    error = cast(dict[str, Any], error)
    if type(error.get("code")) is not int or not isinstance(error.get("message"), str):
        return None
    return Reply(message_id, None, error)


def _is_id(value: object) -> bool:
    # JSON-RPC allows a text or a number as an id. A bool is not a number
    # here, though Python counts it as one.
    return isinstance(value, str) or type(value) is int


def error_failure(error: dict[str, Any]) -> SessionFailure:
    """Turn a JSON-RPC error from the server into a `protocol_error`."""
    code = cast(int, error["code"])
    words = cast(str, error["message"])
    return SessionFailure(
        "protocol_error",
        f"The server refused the request with error {code}.",
        code=code,
        detail=words[:200],
        supported=_versions_in(error.get("data")),
    )


def _versions_in(data: object) -> tuple[str, ...]:
    # The spec's unsupported-version error lists them in `data.supported`.
    if not isinstance(data, dict):
        return ()
    listed = cast(dict[str, object], data).get("supported")
    if not isinstance(listed, list):
        return ()
    return tuple(each for each in cast(list[object], listed) if isinstance(each, str))
