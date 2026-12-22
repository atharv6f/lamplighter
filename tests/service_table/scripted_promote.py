"""You promoting the candidate in share in the app, with your presence.

At each start of the service the app connects, says hello, and first
sends again a promotion whose answer a kill cut off, with the same
request id, as the app keeps it on disk. Then it reads the candidate.
While it is not in use, the app asks to promote it as you saw it, and the
service asks for your presence: the app sends the same act again with
Touch ID's word as its proof. The request id is named by the candidate as
you saw it, so a candidate that moved since is a new request. A
confirmation the service no longer knows, as after a kill, and a
candidate that moved since you saw it, both make the app read the
candidate again and start over, as the app shows you the page again.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from dataclasses import dataclass, field

from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    Candidate,
    CandidateGetReturns,
    CandidatePromoteReturns,
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
)

# How many times one connection may start over before the app gives up,
# as a service that keeps moving the candidate would never let you finish.
MOST_TRIES = 5

# The refusals after which the app reads the candidate again and starts
# over: the confirmation ran out with the process, or the candidate moved.
_START_OVER = ("challenge_gone", "changed_since_shown")


@dataclass
class Promoter:
    """You in the app, through every process of a run.

    `candidate` is the config you promote. `sent` is the candidate's rev
    of a promotion sent and not yet answered, `promoted` says the app has
    seen the candidate in use, `asked` counts the times the service asked
    for your presence, and `wrong` holds each way the service did what
    the contract does not say.
    """

    candidate: str
    sent: str | None = None
    promoted: bool = False
    asked: int = 0
    wrong: list[str] = field(default_factory=list[str])


async def promote_in_the_app(connect: NewConnection, you: Promoter) -> None:
    """Promote the candidate until it is in use, or the process ends."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    for _ in range(MOST_TRIES):
        rev = you.sent
        if rev is None:
            seen = await _read(connection, you)
            if seen is None or seen.stage == "promoted":
                return
            rev = seen.candidate_rev
        if not await _promoted(connection, you, rev):
            return
    you.wrong.append(f"the promotion did not end in {MOST_TRIES} tries")


async def _read(connection: OwnerLink, you: Promoter) -> Candidate | None:
    # The candidate as the page shows it, noting when it is in use. None
    # once the connection has ended.
    found = await connection.read("candidate.get", {"candidate": you.candidate})
    if isinstance(found, Refusal):
        _ended(you, found)
        return None
    read = owner_wire.read_result(CandidateGetReturns, found)
    assert isinstance(read, CandidateGetReturns), read
    if read.candidate.stage == "promoted":
        you.promoted = True
    return read.candidate


async def _promoted(connection: OwnerLink, you: Promoter, rev: str) -> bool:
    # Ask to promote the candidate as seen at `rev`, and give your
    # presence when asked. True when the app should read the candidate
    # again: it is in use, or it must start over. False once the
    # connection has ended, with the promotion kept to send again.
    asked: JsonObject = {
        "candidate": you.candidate,
        "candidate_rev": rev,
        "not_measured": False,
        "request_id": f"promote-{rev}",
    }
    you.sent = rev
    found = await connection.act("candidate.promote", asked)
    if isinstance(found, Refusal) and found.reason == "confirmation_needed":
        assert found.challenge is not None, found
        you.asked += 1
        proof = {"kind": "presence", "by": "touch_id"}
        confirm = {"challenge": found.challenge.id, "proof": proof}
        found = await connection.act("candidate.promote", {**asked, "confirm": confirm})
    if isinstance(found, Refusal) and not _answered(found):
        return False
    you.sent = None
    if isinstance(found, Refusal):
        if found.reason not in _START_OVER:
            you.wrong.append(f"refused with {found.reason}")
        return True
    done = owner_wire.read_result(CandidatePromoteReturns, found)
    assert isinstance(done, CandidatePromoteReturns), done
    if done.active != you.candidate:
        you.wrong.append(f"the promotion put {done.active} in use")
    return True


def _answered(refused: Refusal) -> bool:
    # A refusal that is the service's answer, not the process's end
    # cutting the connection.
    return refused.reason != "not_ready" or refused.effect != "unknown"


def _ended(you: Promoter, refused: Refusal) -> None:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if _answered(refused):
        you.wrong.append(f"refused with {refused.reason}")


def promote_wrong(you: Promoter) -> list[str]:
    """Each way the promotion broke the contract, a promotion with no presence too."""
    unasked = (
        ["promoted with no presence asked"] if you.promoted and not you.asked else []
    )
    return you.wrong + unasked
