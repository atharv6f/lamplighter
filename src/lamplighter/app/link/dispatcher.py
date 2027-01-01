"""One client's connection to the link: the gates every call passes, then its handler.

The gates, in order: `link.hello` came first on this connection; the call
is in the contract's table, as the kind of call it was sent as; its
capability is one this link offers; its params fit the call's record.
"""

from typing import TYPE_CHECKING

from lamplighter.app.link.chat_model import A_CHAT
from lamplighter.app.link.handlers import READS
from lamplighter.app.link.stream import LinkWatch
from lamplighter.app.link.watch import open_watch
from lamplighter.ports import Failure, owner_records, owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    Refusal,
    Watch,
    bad_request,
    connection_ended,
    not_offered,
    refusal,
)
from lamplighter.ports.owner_records import (
    LinkHelloParams,
    LinkHelloReturns,
    WatchCloseReturns,
)
from lamplighter.ports.value_rules import is_native_text

# The one major version of the protocol this service speaks.
PROTOCOL = 1
# What the reader says of an act: it reads a store no service runs on.
READER_TEXT = (
    "The service is not running, so this can only be read. Start the service"
    " to change it."
)

if TYPE_CHECKING:
    # Only for the type: the service imports this file to make connections.
    from lamplighter.app.link.service import LinkService


class LinkConnection:
    """One client's connection. Satisfies OwnerLink."""

    def __init__(self, service: "LinkService") -> None:
        """Start before `link.hello`, which must be the first call."""
        self._service = service
        self._greeted = False
        # The name the client gave in `link.hello`, which a saved act names.
        self._client = ""
        # A call before `link.hello` ends the connection, as the socket does.
        self._ended = False
        # The connection's one watch, once opened.
        self._stream: LinkWatch | None = None

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        """Settle the protocol version and say what this service can do."""
        if self._ended:
            return connection_ended()
        service = self._service
        if PROTOCOL not in params.protocols:
            return refusal("version_not_spoken", service.facts.other_version)
        if not is_native_text(params.client.name):
            # A change saves the name of the client it was made with.
            return refusal("bad_request", "client.name: must be 1 to 256 long.")
        if params.client.name == A_CHAT:
            # What a chat changes is saved with this name, and may do more.
            return refusal("bad_request", "client.name: this one is taken.")
        self._greeted = True
        self._client = params.client.name
        return service.hello()

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Answer a read once it passes the gates, or refuse it.

        `watch.close` comes here too, from a server that holds the stream.
        """
        if call == "watch.close":
            return await self._close_watch(params)
        gated = self._gate("read", call, params)
        if isinstance(gated, Refusal):
            return gated
        service = self._service
        try:
            result = await READS[call](service.context, gated)
        except Exception as fault:
            # A bug in a handler: the service ends on it. A read changes
            # nothing, so the client may read again once it is back.
            return service.fault(fault, "none")
        if isinstance(result, Failure):
            return service.fault(result, "none")
        if isinstance(result, Refusal):
            return result
        return owner_wire.to_wire(result)

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Run an act once it passes the gates, or refuse it."""
        gated = self._gate("act", call, params)
        if isinstance(gated, Refusal):
            return gated
        service = self._service
        runner = service.runner
        # The gate refused every act of a link with no runner.
        assert runner is not None
        try:
            result = await runner.run(call, gated, self._client)
        except Exception as fault:
            # The act may have been saved before the bug: the client repeats
            # it with the same request id once the service is back.
            return service.fault(fault, "unknown")
        if isinstance(result, Failure):
            return service.fault(result, result.effect)
        return result

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        """Open this connection's one watch, after the place the client holds."""
        gated = self._gate("watch", "watch.open", {})
        if isinstance(gated, Refusal):
            return gated
        if self._stream is not None and not self._stream.ended:
            return refusal(
                "already_watching", "This connection already has a watch open."
            )
        service = self._service
        try:
            opened = await open_watch(service.context, after_pos, self._fault)
        except Exception as fault:
            return service.fault(fault, "none")
        if isinstance(opened, Failure):
            return service.fault(opened, "none")
        watch, self._stream = opened
        return watch

    async def _close_watch(self, params: JsonObject) -> JsonObject | Refusal:
        gated = self._gate("watch", "watch.close", params)
        if isinstance(gated, Refusal):
            return gated
        stream, self._stream = self._stream, None
        if stream is not None:
            await stream.close()
        return owner_wire.to_wire(WatchCloseReturns())

    def _fault(self, cause: Failure | Exception) -> None:
        # A watch that meets a failed store as it catches up ends the
        # service, as a handler that meets one does.
        self._service.fault(cause, "none")

    def _gate(self, kind: str, call: str, params: JsonObject) -> object:
        # The call's params read into its record, or the first gate's refusal.
        if self._ended:
            return connection_ended()
        if not self._greeted:
            self._ended = True
            return refusal(
                "bad_request", "The first call on a connection is link.hello."
            )
        if kind == "act" and self._service.runner is None:
            # The reader: nothing it serves may change a store, so every act
            # is refused before its call is looked up.
            return refusal("read_only_reader", READER_TEXT)
        row = owner_records.CALLS.get(call)
        if (
            row is None
            or row.kind != kind
            or row.capability not in self._service.offered
        ):
            return not_offered(call)
        read = owner_wire.read_request(row.params, params)
        if isinstance(read, owner_wire.Unfit):
            return bad_request(read)
        return read
