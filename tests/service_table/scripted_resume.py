"""You taking back a kept message in safe mode, then leaving safe mode, in the app.

At each start of the service the app connects and says hello, then looks
at the attention list every few seconds on the world's clock. Once it
shows every message you sent as kept, the app takes back the oldest, then
asks the service to leave safe mode with the rest, which it was shown,
set aside none. The service then ends, so launchd starts it out of safe
mode, and the lanes run the message left and use the one taken back up.
Each act is sent again with the same request id at the next start when a
kill cut off its answer.

A kill can end safe mode on its own: launchd starts the service again
minutes later, too late to count as a crash close to the others. Then
both messages run, unless the take back was saved first, and you have
nothing left to do.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from dataclasses import dataclass, field

from lamplighter.ports import Clock, owner_wire
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    AttentionEntry,
    AttentionListReturns,
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    StatusGetReturns,
)

# How long you wait before you look at the list again.
LOOK_S = 5.0
_KEPT = "kept_message:"


@dataclass
class Resumer:
    """You in the app, through every process of a run.

    `kept` is how many messages you sent, all of which safe mode must
    keep before you act. `taking` is the session and the message you
    chose to take back, kept so a kill that cut off the answer is followed
    by the same act, and `taken` that message once the service answered.
    `seen` is the list of messages your resume names as shown, kept so
    its repeat is the same request, and `tries` counts the resumes refused
    because more had come in, so each new one has a request id of its
    own. `done` says the service answered the resume, or left safe mode
    before you needed to ask. `wrong` holds each way the service did what
    the contract does not say. With `late` you do not take the message
    back in safe mode: you leave safe mode first and take it back after,
    in the moment a lane reads the inbox, through `take_back_late`. `lost`
    then says a lane took the message before your take back was saved.
    """

    kept: int
    late: bool = False
    lost: bool = False
    taking: tuple[str | None, str] | None = None
    taken: str | None = None
    seen: list[str] | None = None
    tries: int = 0
    done: bool = False
    wrong: list[str] = field(default_factory=list[str])

    @property
    def raced(self) -> bool:
        """Say whether your late take back has had its answer, or has none to make.

        A kill can end safe mode on its own before you chose a message:
        then both run, and there is nothing to take back.
        """
        return self.taken is not None or self.lost or self.taking is None

    def resume_id(self) -> str:
        """Give the request id of the resume now due, the same at each send."""
        return f"resume-{self.tries}"


async def resume(connect: NewConnection, clock: Clock, you: Resumer) -> None:
    """Take one message back and leave safe mode, until done or the process ends."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    while not you.done:
        safe = await _in_safe_mode(connection, you)
        kept = await _kept(connection, you)
        if safe is None or kept is None:
            return
        if not await _acted(connection, you, safe, kept):
            return
        await clock.sleep(LOOK_S)


async def _in_safe_mode(connection: OwnerLink, you: Resumer) -> bool | None:
    # Whether the service is in safe mode now. None once the connection
    # has ended.
    found = await connection.read("status.get", {})
    if isinstance(found, Refusal):
        return None if _ended(you, found) else False
    status = owner_wire.read_result(StatusGetReturns, found)
    assert isinstance(status, StatusGetReturns), status
    return status.status.state == "safe_mode"


async def _kept(connection: OwnerLink, you: Resumer) -> list[AttentionEntry] | None:
    # The kept messages the attention list shows, oldest first. None once
    # the connection has ended.
    found = await connection.read("attention.list", {})
    if isinstance(found, Refusal):
        return None if _ended(you, found) else []
    listed = owner_wire.read_result(AttentionListReturns, found)
    assert isinstance(listed, AttentionListReturns), listed
    return [entry for entry in listed.entries if entry.kind == "kept_message"]


async def _acted(
    connection: OwnerLink, you: Resumer, safe: bool, kept: list[AttentionEntry]
) -> bool:
    # The take back once every message is kept, then the resume. False
    # once the connection has ended.
    if you.taking is None:
        if not safe:
            you.done = True
            return True
        if len(kept) < you.kept:
            return True
        oldest = kept[0]
        you.taking = (oldest.session, oldest.id.removeprefix(_KEPT))
    if you.taken is None and not you.late:
        session, item = you.taking
        params = {"session": session, "message": item, "request_id": "take-1"}
        found = await connection.act("session.take_back", params)
        if isinstance(found, Refusal):
            return _not_taken(you, safe, found)
        you.taken = item
    if you.seen is None:
        shown = [entry.id.removeprefix(_KEPT) for entry in kept]
        you.seen = [item for item in shown if item != you.taken]
    params = {"set_aside": [], "seen": you.seen, "request_id": you.resume_id()}
    found = await connection.act("service.resume", params)
    if isinstance(found, Refusal):
        return _not_now(you, found)
    you.done = True
    return True


async def take_back_late(connect: NewConnection, you: Resumer) -> bool:
    """Take back the message you chose, now that safe mode has ended.

    False when the service was not ready to take it, so you try again at
    the next read. A lane that took the message first is not wrong: it
    runs.
    """
    assert you.taking is not None, "a late take back is sent once one is chosen"
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        return False
    session, item = you.taking
    params = {"session": session, "message": item, "request_id": "take-1"}
    found = await connection.act("session.take_back", params)
    if not isinstance(found, Refusal):
        you.taken = item
        return True
    if found.reason in ("no_such", "already_running"):
        you.lost = True
        return True
    if found.reason == "not_ready":
        return False
    you.wrong.append(f"the late take back was refused with {found.reason}")
    return True


def _not_taken(you: Resumer, safe: bool, refused: Refusal) -> bool:
    # Out of safe mode a lane may have taken the message before the take
    # back was saved: it runs, and there is nothing left to do.
    if not safe and refused.reason in ("no_such", "already_running"):
        you.done = True
        return True
    return not _ended(you, refused)


def _not_now(you: Resumer, refused: Refusal) -> bool:
    # A message the list did not show yet is shown at the next look, and
    # the resume asked again, as a new request. A service already out of
    # safe mode, because the first resume was saved before a kill, needs
    # nothing more.
    if refused.reason == "changed_since_shown":
        you.seen = None
        you.tries += 1
        return True
    if refused.reason == "not_in_safe_mode":
        you.done = True
        return True
    return not _ended(you, refused)


def _ended(you: Resumer, refused: Refusal) -> bool:
    # True for a connection the process's end cut, which is not wrong: the
    # app tries again at the next start. Any other refusal is wrong.
    if refused.reason == "not_ready" and refused.effect == "unknown":
        return True
    you.wrong.append(f"refused with {refused.reason}")
    return False
