"""`lamplighter undo` through the running service, over the owner link.

The service works the plan out and carries it out with no turn of either
lane going on. Your yes is read here, outside both, so the lanes go on
while you read the plan.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import OwnerSocketClient
from lamplighter.app.link_hello import greeted
from lamplighter.core import UndoScope, plan_text
from lamplighter.core.question import escaped
from lamplighter.ports import owner_records as records
from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import Refusal, connection_ended

YES = "yes"
NOTHING_UNDONE = "Nothing was undone."
ENDED_EARLY = (
    "The service ended before it said how the undo ended."
    " Run undo again to see what is left."
)
UNDONE = "Undo finished: {undone} put back, {left} left as they are."
LEFT_ITEM = "  effect {effect_id}: {why}"
# The terminal can't check that it is you, as Touch ID does for the app.
TAKES_A_TOUCH = (
    "This would let Lamplighter do more than now, so it requires"
    " authentication. Undo it in the Lamplighter app. Nothing was undone."
)
# The refusals that say only that a turn went on past the service's wait.
_WAIT_AGAIN = "work_going_on"


@dataclass(frozen=True)
class UndoTalk:
    """What the undo talks through: the line you type, and where it writes.

    `request_id` gives the id of the act your yes sends.
    """

    ask: Callable[[], str]
    out: TextIO
    errors: TextIO
    request_id: Callable[[], str]


async def undo_over_link(
    path: Path,
    session_id: str,
    scope: UndoScope,
    most_paths: int | None,
    talk: UndoTalk,
) -> int | None:
    """Show the plan of the undo, carry it out at your yes, and give the exit code.

    None means no service answered, so the command may run alone. A turn
    going on past the service's wait is waited for by asking again: the
    old command waited for the turn too. A plan that changed between the
    plan you read and your yes is shown again with its own question, as
    the service carries out only the plan you read.
    """
    link = OwnerSocketClient(path)
    try:
        said = await greeted(link)
        if isinstance(said, Refusal):
            return None
        if said is not None:
            return _refused(said, talk)
        return await _undo(link, session_id, scope, most_paths, talk)
    finally:
        await link.close()


async def _undo(
    link: OwnerSocketClient,
    session_id: str,
    scope: UndoScope,
    most_paths: int | None,
    talk: UndoTalk,
) -> int:
    while True:
        plan = await _plan(link, session_id, scope)
        if isinstance(plan, str):
            return _refused(plan, talk)
        print(plan_text(plan, scope, most_paths), file=talk.out)
        if not any(line.heading == "will_undo" for line in plan.lines):
            return 0
        if talk.ask().strip() != YES:
            print(NOTHING_UNDONE, file=talk.out)
            return 0
        applied = await _apply(link, session_id, plan.plan_hash, talk.request_id())
        if isinstance(applied, records.UndoApplyReturns):
            print(_done_text(applied), file=talk.out)
            return 0
        if applied.challenge is not None:
            return _refused(TAKES_A_TOUCH, talk)
        if applied.reason != "changed_since_shown":
            return _refused(_words(applied), talk)
        # Something in the plan's scope changed since you read it: read
        # the plan again, and show it with its own question.


async def _plan(
    link: OwnerSocketClient, session_id: str, scope: UndoScope
) -> records.UndoPlan | str:
    """Give the plan, or the words that say why there is none."""
    params = records.UndoPlanParams(
        session=session_id,
        run_number=scope.run,
        and_later=scope.and_later or None,
        effect=scope.effect_id,
    )
    while True:
        found = await link.read("undo.plan", owner_wire.to_wire(params))
        if not (isinstance(found, Refusal) and found.reason == _WAIT_AGAIN):
            break
    if isinstance(found, Refusal):
        return _words(found)
    returns = owner_wire.read_result(records.UndoPlanReturns, found)
    if not isinstance(returns, records.UndoPlanReturns):
        return ENDED_EARLY
    return returns.plan


async def _apply(
    link: OwnerSocketClient, session_id: str, plan_hash: str, request_id: str
) -> records.UndoApplyReturns | Refusal:
    """Carry out the plan you read, and give what was put back, or the refusal.

    A refusal saves nothing, so the ask keeps its request's id while a
    turn goes on. The yes you typed is the press that some undos ask for.
    """
    params = records.UndoApplyParams(
        session=session_id, plan_hash=plan_hash, request_id=request_id
    )
    while True:
        found = await link.act("undo.apply", owner_wire.to_wire(params))
        asked = found.challenge if isinstance(found, Refusal) else None
        if asked is not None and asked.level == "press" and params.confirm is None:
            params = replace(params, confirm=records.Confirm(challenge=asked.id))
            continue
        if not (isinstance(found, Refusal) and found.reason == _WAIT_AGAIN):
            break
    if isinstance(found, Refusal):
        return found
    returns = owner_wire.read_result(records.UndoApplyReturns, found)
    if not isinstance(returns, records.UndoApplyReturns):
        return connection_ended()
    return returns


def _done_text(applied: records.UndoApplyReturns) -> str:
    """Say how many actions were put back, and why each one left was."""
    lines = [UNDONE.format(undone=len(applied.undone), left=len(applied.left))]
    for line in applied.left:
        if line.reason is not None:
            why = escaped(line.reason.text)
            lines.append(LEFT_ITEM.format(effect_id=line.effect, why=why))
    return "\n".join(lines)


def _words(found: Refusal) -> str:
    # A connection that ended mid-ask says nothing of what the service did.
    return ENDED_EARLY if found == connection_ended() else found.message.text


def _refused(message: str, talk: UndoTalk) -> int:
    print(message, file=talk.errors)
    return 1
