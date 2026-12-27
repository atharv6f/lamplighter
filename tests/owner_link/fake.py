"""An in-memory model of the service's side of the owner link, for tests and the app.

It keeps the link's rules with none of the service's parts: the gates every
call passes, the records each call gives, and a small world a test moves by
hand ("the phone stopped"). The same laws run against it and against the
real link, so the two cannot drift.

A capability is listed only when the fake answers every one of its calls
and every capability it needs first is listed too, as the service does.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from lamplighter.core.link import built, listed
from lamplighter.ports import owner_records, owner_wire
from lamplighter.ports.clock import utc_text
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    FRAME_BYTES,
    PAGE,
    TEXT_CHARS,
    OwnerLink,
    Refusal,
    Watch,
    bad_request,
    connection_ended,
    not_offered,
    refusal,
)
from lamplighter.ports.owner_records import (
    DayUse,
    HeartbeatFacts,
    LinkHelloParams,
    LinkHelloReturns,
    LinkLimits,
    LinkRole,
    MarkedText,
    OwnerFacts,
    PhoneFacts,
    SafeModeFacts,
    Status,
    StatusGetParams,
    StatusGetReturns,
)
from tests.fake_clock import FakeClock
from tests.owner_link.fakes import FAKE_CALLS

PROTOCOL = 1
# A made-up revision of the service's code.
CODE_REVISION = "0a1b2c3"

type Handler = Callable[[Any], Awaitable[Any]]


def harness_text(text: str) -> MarkedText:
    """Give text the service itself wrote, with nothing unseen in it."""
    return MarkedText(text=text, source="harness", unseen=(), cut=False)


@dataclass
class FakeWorld:
    """What the service holds, as plain values a test can set."""

    clock: FakeClock = field(default_factory=FakeClock)
    # A trial copy of the service answers with "trial", so the app can tell
    # it apart.
    role: LinkRole = "service"
    zone: str | None = None
    phone_paired: bool = False
    phone_problem: MarkedText | None = None
    safe: bool = False
    # Every saved change, in `pos` order. Its length is the newest `pos`.
    changes: list[JsonObject] = field(default_factory=list[JsonObject])

    def phone_stopped(self, problem: str) -> None:
        """The world did this: the phone's channel takes nothing any more."""
        self.phone_problem = harness_text(problem)

    def safe_mode_began(self) -> None:
        """The world did this: the service started in safe mode."""
        self.safe = True


class FakeService:
    """The service side: one world, and a connection for each client."""

    def __init__(self, world: FakeWorld | None = None) -> None:
        self.world = world or FakeWorld()
        self.started = self.world.clock.now()
        # Each call's handler: the base's own, then each capability's.
        self.handlers: dict[str, Handler] = {"status.get": self._status_get}
        for calls in FAKE_CALLS:
            self.handlers.update(calls(self))

    def connect(self) -> OwnerLink:
        """Give a new client's connection."""
        return FakeConnection(self)

    def listed(self) -> tuple[str, ...]:
        """Give the capabilities this fake lists, by the service's own rule."""
        capabilities = owner_records.CAPABILITIES.values()
        calls_of = {row.name: row.calls for row in capabilities}
        needs_of = {row.name: row.after for row in capabilities}
        return listed(needs_of, built(calls_of, {"link.hello", *self.handlers}))

    def hello(self) -> LinkHelloReturns:
        """Give the answer to `link.hello` once the version is settled."""
        return LinkHelloReturns(
            protocol=PROTOCOL,
            minor=owner_records.MINOR,
            role=self.world.role,
            capabilities=self.listed(),
            limits=LinkLimits(
                frame_bytes=FRAME_BYTES, page=PAGE, text_chars=TEXT_CHARS
            ),
            owner=OwnerFacts(
                zone=self.world.zone, phone_paired=self.world.phone_paired
            ),
            proofs=("presence", "code"),
            code_revision=CODE_REVISION,
        )

    def status(self) -> Status:
        """Give the status at this moment, from the world."""
        now = self.world.clock.now()
        return Status(
            state="safe_mode" if self.world.safe else "serving",
            now=utc_text(now),
            up_since=utc_text(self.started),
            safe_mode=self._safe_mode(),
            working=(),
            asking=(),
            today=DayUse(
                day=now.date().isoformat(),
                resets_at=utc_text(now.replace(hour=23, minute=59, second=59)),
                spent=0,
                cap=5_000_000,
                unpriced_calls=0,
                runs=0,
                cap_runs=50,
            ),
            phone=PhoneFacts(
                set_up=self.world.phone_paired,
                stopped=self.world.phone_problem,
                from_others=0,
            ),
            heartbeat=HeartbeatFacts(set_up=False),
            programs=(),
            next_jobs=(),
            results_waiting=0,
            keep_here=False,
        )

    def _safe_mode(self) -> SafeModeFacts | None:
        if not self.world.safe:
            return None
        # Safe mode is chosen at the start, so it began when the service did.
        return SafeModeFacts(since=utc_text(self.started), kept_messages=0)

    async def _status_get(self, params: StatusGetParams) -> StatusGetReturns:
        return StatusGetReturns(
            status=self.status(), revs={}, at_pos=len(self.world.changes)
        )


class FakeConnection:
    """One client's connection: the gates, then the fake's handler."""

    def __init__(self, service: FakeService) -> None:
        self.service = service
        self.greeted = False
        # A call before `link.hello` ends the connection, as the socket does.
        self.ended = False

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        if self.ended:
            return connection_ended()
        if PROTOCOL not in params.protocols:
            return refusal(
                "version_not_spoken",
                "The service speaks another version of the link. Update the client.",
            )
        self.greeted = True
        return self.service.hello()

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        return await self._call("read", call, params)

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        return await self._call("act", call, params)

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        return self._gate("watch", "watch.open") or not_offered("watch.open")

    def _gate(self, kind: str, call: str) -> Refusal | None:
        if self.ended:
            return connection_ended()
        if not self.greeted:
            self.ended = True
            return refusal(
                "bad_request", "The first call on a connection is link.hello."
            )
        row = owner_records.CALLS.get(call)
        if (
            row is None
            or row.kind != kind
            or row.capability not in self.service.listed()
        ):
            return not_offered(call)
        return None

    async def _call(
        self, kind: str, call: str, params: JsonObject
    ) -> JsonObject | Refusal:
        refused = self._gate(kind, call)
        if refused is not None:
            return refused
        row = owner_records.CALLS[call]
        read = owner_wire.read_request(row.params, params)
        if isinstance(read, owner_wire.Unfit):
            return bad_request(read)
        handler = self.service.handlers[call]
        return owner_wire.to_wire(await handler(read))
