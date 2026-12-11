"""The port a client on the Mac uses to read, act on and watch the service."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports import owner_records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    ErrorData,
    LinkHelloParams,
    LinkHelloReturns,
    MarkedText,
    WatchCaughtUpParams,
    WatchChangesParams,
    WatchOpenReturns,
    WatchSignalParams,
)
from lamplighter.ports.owner_wire import Unfit

# The sizes a client must keep to, given in `link.hello`. They are the
# contract's examples taken as first values, not measured ones.
# The longest line, in bytes, either side may send, not counting its line feed.
FRAME_BYTES = 1_048_576
# The most records a list gives in one page.
PAGE = 200
# The longest text, in characters, sent whole. A longer one is cut.
TEXT_CHARS = 16_000

# A refusal carries the fields of the contract's `ErrorData`: a kind, whether
# anything changed, a fixed reason, a message for the owner, and maybe a wait,
# a challenge and more facts. It is the contract's record, so the two cannot
# drift. It is never a store's `Failure`, whose detail must not reach a client.
Refusal = ErrorData

# One message on an open watch: the changes of one saved event, the news that
# the stream has caught up, or a live signal.
type StreamMessage = WatchChangesParams | WatchCaughtUpParams | WatchSignalParams


class WatchStream(Protocol):
    """What follows a watch's snapshot, one message at a time.

    Callers can rely on this:

    - `next` gives changes in the order of their `pos`, never skipping one and
      never giving one twice, then `caught_up` once the stream reaches the
      newest saved event, then live changes and signals as they happen.
    - `next` gives None once the stream has ended, for good. It ends when
      `close` is called, when its connection ends, or when the client is so
      slow that a change could not be queued. The client then opens a new
      watch from the newest `pos` it applied and misses nothing.
    - `close` may be called more than once.
    """

    async def next(self) -> StreamMessage | None:
        """Give the next message, waiting for one, or None once the stream ended."""
        ...

    async def close(self) -> None:
        """End the stream. A message already given stays given."""
        ...


@dataclass(frozen=True, slots=True)
class Watch:
    """An open watch: what is true now, and the stream of what changes after."""

    snapshot: WatchOpenReturns
    stream: WatchStream


class OwnerLink(Protocol):
    """One client's connection to the service, the owner link.

    The contract, in nine clauses:

    - Parties: clients on the Mac call it, such as the app, the terminal chat
      and test scripts. The service answers. It never calls a client except
      through the watch stream.
    - Takes in: calls named in `owner_records.CALLS`, each with its params as
      plain JSON. The first call is `hello`. A call before it is refused with
      `bad_request`, and the connection ends there.
    - Gives out: records for reads, a result for an act, and for the watch a
      snapshot and then a stream of changes, each with its `pos`, and signals.
    - Errors: a `Refusal` with the failure's kind, whether anything changed, a
      fixed reason from `owner_records.REASONS`, and a message for the owner.
      An act that needs a confirmation is refused with `confirmation_needed`
      and a challenge.
    - Ordering: changes in `pos` order, never skipped and never repeated. Acts
      of one connection are done and answered in the order they were sent.
    - Idempotency: every act carries a `request_id` the client made. A repeat
      with the same id gives the first result and does nothing again. A repeat
      with other params is refused with `same_request_differs`.
    - Durability: an act returns only once what it did is saved, also through
      a power cut.
    - Versioning: `hello` settles the major version and lists the capabilities.
      A newer service only adds fields, values, cases and capabilities. A
      client reads results leniently and the service reads requests strictly
      (`owner_wire`).
    - Owns: nothing. The record stays in the service's stores. A client may
      keep a copy, and the store is always right.

    What else callers can rely on:

    - A method never raises for anything a client sent. An unknown call, an
      unknown field or value, or a call before `hello` is a `Refusal`. An
      exception is a bug or a failed store.
    - `read` changes nothing in any store. Its result holds `at_pos`, the
      newest `pos` before the data was read.
    - `act`'s result holds `at_pos`, the newest `pos` once the act was saved,
      so a client that has applied that `pos` has seen the act's changes.
    - A connection has at most one watch open at a time.
    - Once a connection has ended, by either side, every call on it gives
      `connection_ended()`. A client opens a new connection, and repeats an
      act with the same `request_id`, since the act may have been saved.
    """

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        """Settle the protocol version and say what this service can do."""
        ...

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Answer a read with its result as plain JSON, or refuse it."""
        ...

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Do an act and give its result once it is saved, or refuse it."""
        ...

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        """Open this connection's one watch, after the place the client holds."""
        ...


# One implementer serves many clients. Each connection gets an `OwnerLink` of
# its own, which holds whether `hello` came, the open watch and the order of
# acts. A server calls this once for each connection it accepts.
type NewConnection = Callable[[], OwnerLink]


def refusal(reason: str, message: str) -> Refusal:
    """Give a refusal of a reason in the contract's list, with nothing changed."""
    return Refusal(
        kind=owner_records.REASONS[reason].kind,
        effect="none",
        reason=reason,
        message=MarkedText(text=message, source="harness", unseen=(), cut=False),
    )


def not_offered(call: str) -> Refusal:
    """Give the refusal of a call this link does not offer."""
    return refusal("not_offered", f"This service does not offer {call}.")


def bad_request(unfit: Unfit) -> Refusal:
    """Give the refusal of params that do not fit their call, naming where."""
    where = unfit.where or "the params"
    return refusal("bad_request", f"{where}: {unfit.problem}.")


def connection_ended() -> Refusal:
    """Give the refusal of a call on a connection that has ended.

    Nothing says whether the call reached the service, so its effect is
    unknown. The reason is the one a service gives while it cannot act yet,
    because the client's next step is the same: try again on a new
    connection, which also says whether the service is starting.
    """
    return Refusal(
        kind="unavailable",
        effect="unknown",
        reason="not_ready",
        message=MarkedText(
            text="The connection to the service has ended. It may be stopping "
            "or starting.",
            source="harness",
            unseen=(),
            cut=False,
        ),
    )
