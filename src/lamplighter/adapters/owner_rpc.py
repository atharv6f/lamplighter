"""JSON-RPC 2.0 lines for the owner link: read one request, answer it through the port.

The socket server and the tests' recorded conversations both answer a line
with `answer`, so the wire the app reads is the wire the tests check.
"""

import json
from dataclasses import dataclass
from typing import cast

from lamplighter.ports import owner_records, owner_wire
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import OwnerLink, Refusal, Watch, bad_request
from lamplighter.ports.owner_records import LinkHelloParams, WatchOpenParams

# JSON-RPC's code for a line that is not a request, and the code the
# protocol gives every refusal, with the refusal itself as the error's data.
NOT_A_REQUEST = -32600
REFUSED = -32000

# A request's id is a string or a whole number. An object whose `id` is
# something else, null included, gets an error with a null id.
type RequestId = int | str | None


@dataclass(frozen=True, slots=True)
class Request:
    """One request: its id, its method and its params."""

    id: int | str
    method: str
    params: JsonObject


@dataclass(frozen=True, slots=True)
class Notification:
    """A request with no id. The link takes none, so it gets no answer."""

    method: str


@dataclass(frozen=True, slots=True)
class NotARequest:
    """A JSON object that is not a request. It gets an error; the connection stays."""

    id: RequestId
    problem: str


@dataclass(frozen=True, slots=True)
class Unreadable:
    """A line that is not a JSON object. The connection must close."""

    problem: str


@dataclass(frozen=True, slots=True)
class Answer:
    """The object of the line that answers a request, and a watch it opened."""

    message: JsonObject
    watch: Watch | None = None


def _not_json(word: str) -> object:
    # `NaN` and `Infinity` are read by Python's parser but are not JSON.
    raise ValueError(f"{word} is not JSON")


def parse(line: bytes) -> Request | Notification | NotARequest | Unreadable:
    """Read one line as a JSON-RPC request."""
    try:
        found = json.loads(line, parse_constant=_not_json)
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        # A RecursionError is a line nested too deep for the parser.
        return Unreadable(f"not JSON: {type(error).__name__}")
    if not isinstance(found, dict):
        return Unreadable("not a JSON object")
    message = cast(dict[str, JsonValue], found)
    if not _all_text_is_utf8(message):
        return Unreadable("not JSON: text that has no UTF-8 form")
    raw_id = message.get("id")
    # bool is a kind of int in Python, and never an id in JSON-RPC.
    good_id = isinstance(raw_id, (int, str)) and not isinstance(raw_id, bool)
    request_id = cast(int | str, raw_id) if good_id else None
    method, params = message.get("method"), message.get("params", {})
    if message.get("jsonrpc") != "2.0":
        return NotARequest(request_id, "`jsonrpc` is not 2.0")
    if not isinstance(method, str):
        return NotARequest(request_id, "no `method`")
    if not isinstance(params, dict):
        return NotARequest(request_id, "`params` is not an object")
    if "id" not in message:
        return Notification(method)
    if request_id is None:
        return NotARequest(None, "`id` is not a string or a whole number")
    return Request(request_id, method, params)


async def answer(link: OwnerLink, request: Request) -> Answer:
    """Call the port for one request and give the answer, with any watch it opened.

    Every call but `link.hello` reaches the link, so the link's own gates
    decide every refusal in their order. An unknown call goes to `read`,
    where the link refuses it.
    """
    row = owner_records.CALLS.get(request.method)
    kind = row.kind if row is not None else "read"
    if kind == "hello":
        return Answer(await _hello(link, request))
    if request.method == "watch.open":
        return await _watch(link, request)
    # `watch.close` is answered by the server that holds the stream. Until
    # a link lists the watch, the link's gates refuse it here.
    call = link.act if kind == "act" else link.read
    result = await call(request.method, request.params)
    if isinstance(result, Refusal):
        return Answer(error(request.id, result))
    return Answer(_result(request.id, result))


async def _hello(link: OwnerLink, request: Request) -> JsonObject:
    params = owner_wire.read_request(LinkHelloParams, request.params)
    if isinstance(params, owner_wire.Unfit):
        return error(request.id, bad_request(params))
    hello = await link.hello(params)
    if isinstance(hello, Refusal):
        return error(request.id, hello)
    return _result(request.id, owner_wire.to_wire(hello))


async def _watch(link: OwnerLink, request: Request) -> Answer:
    params = owner_wire.read_request(WatchOpenParams, request.params)
    if isinstance(params, owner_wire.Unfit):
        return Answer(error(request.id, bad_request(params)))
    watch = await link.watch(params.after_pos)
    if isinstance(watch, Refusal):
        return Answer(error(request.id, watch))
    return Answer(_result(request.id, owner_wire.to_wire(watch.snapshot)), watch)


def _result(request_id: int | str, result: JsonObject) -> JsonObject:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def error(request_id: RequestId, refusal: Refusal) -> JsonObject:
    """Give the error object of a refused request."""
    body = {"code": REFUSED, "message": refusal.message.text}
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {**body, "data": owner_wire.to_wire(refusal)},
    }


def not_a_request(found: NotARequest) -> JsonObject:
    """Give the error object of a JSON object that is not a request."""
    error_body = {"code": NOT_A_REQUEST, "message": found.problem}
    return {"jsonrpc": "2.0", "id": found.id, "error": error_body}


def line_of(message: JsonObject) -> bytes:
    """Give one message as the bytes of its line, ending in a line feed."""
    text = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
    return text.encode("utf-8") + b"\n"


def _all_text_is_utf8(found: JsonValue) -> bool:
    # An escape such as \ud800 reads as a lone surrogate, which is no
    # character: JSON text must be UTF-8 (RFC 8259, section 8.1), and the
    # service's hashes and saves would raise on it later.
    try:
        json.dumps(found, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True
