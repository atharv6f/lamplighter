"""The code command's asks about copies of the running service, over the owner link."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import OwnerSocketClient
from lamplighter.app.link_hello import greeted
from lamplighter.core import HOLDERS_UNKNOWN
from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import Refusal, connection_ended
from lamplighter.ports.owner_records import CopyDiscardParams, CopyListReturns

# How long the list waits for the service's answer.
ASK_S = 10.0
DISCARDED = "Workspace {workspace_id} is discarded."


@dataclass(frozen=True)
class Refused:
    """The service refused the ask, and said why in `text`."""

    text: str


@dataclass(frozen=True)
class Unanswered:
    """The service took the ask, then ended or gave an answer that does not read.

    For a discard, nothing says whether the copy went.
    """


async def copy_holders(path: Path) -> dict[str, str] | Refused | Unanswered | None:
    """Give each copy an open run holds, with its session, as the service says.

    None means no service could be reached, so no run is open. While the
    service has not read which runs hold the copies, as in safe mode, the
    ask is refused, since a list with no holder could be wrong. One that
    gives no answer within ten seconds gives `Unanswered`.
    """
    link = OwnerSocketClient(path)
    try:
        return await asyncio.wait_for(_holders(link), ASK_S)
    except TimeoutError:
        return Unanswered()
    finally:
        await link.close()


async def discard_copy(
    path: Path, workspace_id: str, commit: str | None, typed: str, request_id: str
) -> str | Refused | Unanswered | None:
    """Ask the service to discard a copy, and give what to show once it is gone.

    `commit` is the newest save you were shown, and `typed` the copy's id
    as you typed it again, which the service compares. None means no
    service could be reached: only the service discards a copy. A
    refusal, as of a copy an open run holds, gives the service's words. A
    service that ends before it answers gives `Unanswered`.

    The service discards only between the coding lane's turns, and refuses
    with `work_going_on` when a turn goes on past its wait. The same ask
    is sent again until the turn ends, so there is no bound on the wait:
    one turn can take an hour. Nothing is saved by a refusal, so the ask
    keeps its request's id.
    """
    link = OwnerSocketClient(path)
    try:
        said = await greeted(link)
        if isinstance(said, Refusal):
            return None
        if said is not None:
            return Refused(said)
        params = CopyDiscardParams(
            workspace=workspace_id,
            commit=commit,
            name_typed=typed,
            request_id=request_id,
        )
        while True:
            found = await link.act("copy.discard", owner_wire.to_wire(params))
            if not (isinstance(found, Refusal) and found.reason == "work_going_on"):
                break
    finally:
        await link.close()
    if isinstance(found, Refusal):
        return _refused(found)
    return DISCARDED.format(workspace_id=workspace_id)


async def _holders(
    link: OwnerSocketClient,
) -> dict[str, str] | Refused | Unanswered | None:
    said = await greeted(link)
    if isinstance(said, Refusal):
        return None
    if said is not None:
        return Refused(said)
    found = await link.read("copy.list", {})
    if isinstance(found, Refusal):
        return _refused(found)
    copies = owner_wire.read_result(CopyListReturns, found)
    if not isinstance(copies, CopyListReturns):
        return Unanswered()
    if not copies.holders_known:
        return Refused(HOLDERS_UNKNOWN)
    return {copy.id: copy.held_by for copy in copies.copies if copy.held_by is not None}


def _refused(found: Refusal) -> Refused | Unanswered:
    # A connection that ended mid-ask says nothing of what the service did.
    return Unanswered() if found == connection_ended() else Refused(found.message.text)
