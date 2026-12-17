"""You adding a rule from the app, while a promotion still owes your folder a skill.

The app reads your rules once, keeps the draft's mark it was given, and
puts a rule that allows a tool, which takes your presence: the first send
is challenged, and the second, with the challenge and Touch ID, is done.
Like the app, it keeps its request, mark and all, across the service's
kills: a request whose answer a kill cut off is sent again at the next
start, and a challenge the kill took with its process is asked for
again.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from dataclasses import dataclass, field

from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    Rule,
    RuleListReturns,
    RulePutReturns,
)

# The rule you add: it allows a tool, so the service asks for your presence.
ALLOWED = Rule(id="allow_notes", decision="allow", tool="write_file", shipped=False)
REQUEST = "put-allow-notes"
_TOUCH: JsonObject = {"kind": "presence", "by": "touch_id"}


@dataclass
class RulePutter:
    """You in the app, through every process of a run.

    `shown` is the draft's mark the app read, which its request carries,
    `asked` the statement of each challenge it was shown, and `done` says
    the service answered the request. `wrong` holds each way the service
    did what the contract does not say.
    """

    shown: str | None = None
    asked: list[list[str]] = field(default_factory=list[list[str]])
    done: bool = False
    wrong: list[str] = field(default_factory=list[str])


async def put_rule(connect: NewConnection, you: RulePutter) -> None:
    """Read the rules once, then put the rule, until answered or the process ends."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    if you.shown is None and not await _listed(connection, you):
        return
    while not you.done:
        if not await _put(connection, you):
            return


async def _listed(connection: OwnerLink, you: RulePutter) -> bool:
    found = await connection.read("rule.list", {})
    if isinstance(found, Refusal):
        return _ended(you, found)
    listed = owner_wire.read_result(RuleListReturns, found)
    assert isinstance(listed, RuleListReturns), listed
    you.shown = listed.draft_hash
    return True


async def _put(connection: OwnerLink, you: RulePutter) -> bool:
    # One send, and its confirmation when challenged. False once the
    # connection has ended.
    assert you.shown is not None
    params: JsonObject = {
        "rule": owner_wire.to_wire(ALLOWED),
        "draft_hash": you.shown,
        "request_id": REQUEST,
    }
    found = await connection.act("rule.put", params)
    if isinstance(found, Refusal):
        if found.challenge is None:
            return _ended(you, found)
        you.asked.append([line.text for line in found.challenge.statement])
        confirm: JsonObject = {"challenge": found.challenge.id, "proof": _TOUCH}
        found = await connection.act("rule.put", {**params, "confirm": confirm})
        if isinstance(found, Refusal):
            # A challenge gone with a killed process is asked for again.
            return found.reason == "challenge_gone" or _ended(you, found)
    answer = owner_wire.read_result(RulePutReturns, found)
    assert isinstance(answer, RulePutReturns), answer
    you.done = True
    return True


def _ended(you: RulePutter, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"refused with {refused.reason}: {refused.message}")
    return False
