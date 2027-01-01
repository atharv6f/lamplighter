"""You changing your jobs in the app, as the service table makes it up.

The app makes its acts in order, one at a time. Each act has its own
request id, which the app keeps across the service's kills, as the app
keeps it on disk with its params, and sends it again when a kill cut off
its answer. An act that asks for your yes is sent again with it: a press
needs none, and a strong one takes your presence. A challenge a kill
took with it is asked again from the start. The params of an act that
hangs on what you were shown are read from the service at its first
send, as the app reads what it shows you.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    Confirm,
    LinkHelloParams,
    LinkHelloReturns,
    PresenceProof,
)

# What an act's params are read from: the connection, before each send.
# None when the connection ended while they were read.
type Params = Callable[[OwnerLink], Awaitable[JsonObject | None]]


@dataclass(frozen=True)
class JobAct:
    """One act the app makes: its call, its request id, and how its params are read."""

    call: str
    request_id: str
    params: Params


@dataclass
class JobsInApp:
    """You in the app, through every process of a run.

    `acts` are made in order. `results` holds the answer of each one the
    service answered, by its place in `acts`. `wrong` holds each way the
    service did what the contract does not say.
    """

    acts: tuple[JobAct, ...]
    results: dict[int, JsonObject] = field(default_factory=dict[int, JsonObject])
    wrong: list[str] = field(default_factory=list[str])

    @property
    def finished(self) -> bool:
        """Say whether the service answered every act."""
        return len(self.results) == len(self.acts)


async def change_jobs(connect: NewConnection, you: JobsInApp) -> None:
    """Make each act not yet answered, in order, until all are or the process ends."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    for place, act in enumerate(you.acts):
        if place in you.results:
            continue
        found = await _answered(connection, you, act)
        if found is None:
            return
        you.results[place] = found


async def _answered(
    connection: OwnerLink, you: JobsInApp, act: JobAct
) -> JsonObject | None:
    # The act's answer, after your yes when it asks for one. None once the
    # connection has ended, or the service refused it as it should not.
    while True:
        params = await act.params(connection)
        if params is None:
            return None
        sent = {**params, "request_id": act.request_id}
        found = await connection.act(act.call, sent)
        if isinstance(found, Refusal) and found.reason == "confirmation_needed":
            found = await connection.act(act.call, {**sent, "confirm": yes_to(found)})
        if not isinstance(found, Refusal):
            return found
        # A kill between the challenge and your yes took the challenge.
        if found.reason != "challenge_gone":
            return _ended(you, act, found)


def yes_to(asked: Refusal) -> JsonObject:
    """Give your yes to the challenge.

    A press is the answer itself, and a strong one takes your presence, which macOS
    confirmed.
    """
    challenge = asked.challenge
    assert challenge is not None, asked
    proof = PresenceProof(by="touch_id") if challenge.level == "strong" else None
    return owner_wire.to_wire(Confirm(challenge=challenge.id, proof=proof))


def _ended(you: JobsInApp, act: JobAct, refused: Refusal) -> None:
    # A connection the process's end cut is not wrong: the app sends the act
    # again at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"{act.call} was refused with {refused.reason}")
    return None


def given(params: JsonObject) -> Params:
    """Give params that are the same at every send."""

    async def read(connection: OwnerLink) -> JsonObject | None:
        del connection
        return params

    return read


def kept(read: Params) -> Params:
    """Give params read once, at the first send, then kept for every send again.

    The app keeps an act's request on disk, so a send again after a kill
    carries what you saw, even if the service has moved on since.
    """
    first: list[JsonObject] = []

    async def read_kept(connection: OwnerLink) -> JsonObject | None:
        if not first:
            found = await read(connection)
            if found is None:
                return None
            first.append(found)
        return first[0]

    return read_kept


async def read_or_none(
    connection: OwnerLink, call: str, params: JsonObject
) -> JsonObject | None:
    """Give a read's answer, or None once the connection has ended."""
    found = await connection.read(call, params)
    return None if isinstance(found, Refusal) else found
