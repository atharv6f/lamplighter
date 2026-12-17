"""You pairing a second phone from the app, then unpairing it, then a secret taken.

Once your chat has its reply, the app opens a pairing, confirmed with
Touch ID, and the new phone sends its code to the bot. Once the app reads
that a phone was paired, it unpairs it, then says the made-up key was put
in the Keychain. Each act is sent once, and again with the same request
id at the next start when a kill cut off its answer. A pairing lives only
in the process that opened it, so after a kill the app opens a new one.
Between steps it looks again every few seconds on the clock, as the
app's settings page reads the phone while it is open.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from lamplighter.ports import Clock, owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    Phone,
    PhoneGetReturns,
    PhonePairReturns,
)

# A made-up account: the second phone.
NEW_PHONE_ID = 5_550_456
# The secret you say you put in the Keychain.
TAKEN = "anthropic"
_TOUCH: JsonObject = {"kind": "presence", "by": "touch_id"}
# How often, on the clock, the app looks again while it waits.
LOOK_AGAIN_S = 5.0


@dataclass
class PhoneChanger:
    """You in the app, through every process of a run.

    `pairs` counts the pairings the service answered, which names the
    next one's request. `sent` holds each code the new phone sent.
    `unpairing` says the unpairing was asked, `unpaired` and `took` that
    the service answered it and the secret taken. `wrong` holds each way
    the service did what the contract does not say.
    """

    pairs: int = 0
    sent: list[str] = field(default_factory=list[str])
    unpairing: bool = False
    unpaired: bool = False
    took: bool = False
    wrong: list[str] = field(default_factory=list[str])

    @property
    def done(self) -> bool:
        """Say whether every act was answered."""
        return self.unpaired and self.took


async def change_phone(
    connect: NewConnection,
    clock: Clock,
    you: PhoneChanger,
    ready: Callable[[], bool],
    send_code: Callable[[str], None],
) -> None:
    """Pair, unpair and take the secret, until done or the process ends.

    `ready` says your chat has its reply, and `send_code` sends a code to
    the bot from the new phone.
    """
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    while not you.done:
        if ready():
            went_on = await _step(connection, you, send_code)
            if went_on is None:
                return
            if went_on:
                continue
        await clock.sleep(LOOK_AGAIN_S)


async def _step(
    connection: OwnerLink, you: PhoneChanger, send_code: Callable[[str], None]
) -> bool | None:
    # One act, or the new phone sending a code. True to go on at once,
    # False to wait for a change, None once the connection has ended.
    if you.unpairing and not you.unpaired:
        return await _unpaired(connection, you)
    if you.unpaired:
        return await _took(connection, you)
    phone = await _phone(connection, you)
    if phone is None:
        return None
    if phone.paired and phone.since is not None:
        you.unpairing = True
        return True
    code = phone.pairing_code
    if code is None:
        return await _paired(connection, you)
    if code not in you.sent:
        you.sent.append(code)
        send_code(code)
    return False


async def _phone(connection: OwnerLink, you: PhoneChanger) -> Phone | None:
    found = await connection.read("phone.get", {})
    if isinstance(found, Refusal):
        _ended(you, found)
        return None
    read = owner_wire.read_result(PhoneGetReturns, found)
    assert isinstance(read, PhoneGetReturns), read
    return read.phone


async def _paired(connection: OwnerLink, you: PhoneChanger) -> bool | None:
    # Asked, challenged, and confirmed with Touch ID. A challenge a kill
    # took with its process is asked for again.
    params: JsonObject = {"request_id": f"pair-{you.pairs}"}
    asked = await connection.act("phone.pair", params)
    if isinstance(asked, Refusal):
        if asked.challenge is None:
            return _ended(you, asked)
        confirm: JsonObject = {"challenge": asked.challenge.id, "proof": _TOUCH}
        asked = await connection.act("phone.pair", {**params, "confirm": confirm})
        if isinstance(asked, Refusal):
            return True if asked.reason == "challenge_gone" else _ended(you, asked)
    opened = owner_wire.read_result(PhonePairReturns, asked)
    assert isinstance(opened, PhonePairReturns), opened
    you.pairs += 1
    return True


async def _unpaired(connection: OwnerLink, you: PhoneChanger) -> bool | None:
    # The contract counts the request itself as the press.
    found = await connection.act("phone.unpair", {"request_id": "unpair"})
    if isinstance(found, Refusal):
        return _ended(you, found)
    you.unpaired = True
    return True


async def _took(connection: OwnerLink, you: PhoneChanger) -> bool | None:
    params: JsonObject = {"name": TAKEN, "request_id": "took"}
    found = await connection.act("secret.took", params)
    if isinstance(found, Refusal):
        return _ended(you, found)
    you.took = True
    return True


def _ended(you: PhoneChanger, refused: Refusal) -> None:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"refused with {refused.reason}")
