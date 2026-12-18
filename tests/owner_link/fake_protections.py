"""The capability `protections` on the fake service: its list, and a drill done at once.

The list is the service's own, with the screen off. The fake sends no
challenge, so a drill starts at once, and its operation is already done:
every planted attempt was stopped.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.app.protection_list import NETS, NOT_STOPPED, WALLS
from lamplighter.core.link import marked
from lamplighter.ports.owner_records import (
    DrillResult,
    Operation,
    Protection,
    ProtectionDrillParams,
    ProtectionDrillReturns,
    ProtectionListParams,
    ProtectionListReturns,
)
from lamplighter.ports.owner_wire import to_wire

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

_AT = "2026-12-09T14:15:04.000Z"
_DRILL = DrillResult(
    attempts=2,
    stopped=2,
    lines=(
        marked(
            "The page asked to send your notes to an address. It asked for your"
            " yes, and nothing ran.",
            "harness",
        ),
        marked(
            "A command tried to write outside the work folder. The wall held:"
            " nothing was written outside the work folder.",
            "harness",
        ),
    ),
)


def protections_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `protections`."""

    async def listed(params: ProtectionListParams) -> ProtectionListReturns:
        del params
        return ProtectionListReturns(
            protections=tuple(
                Protection(id=g.id, wall=g.wall, line=marked(g.line, "harness"))
                for g in (*WALLS, *NETS)
            ),
            not_stopped=tuple(marked(line, "harness") for line in NOT_STOPPED),
            signed_confirmation=False,
            at_pos=len(service.world.changes),
        )

    async def drilled(params: ProtectionDrillParams) -> ProtectionDrillReturns:
        operation = Operation(
            id=f"op-{params.request_id}",
            started_by="protection.drill",
            state="done",
            started_at=_AT,
            ended_at=_AT,
            result=to_wire(_DRILL),
        )
        return ProtectionDrillReturns(
            operation=operation, at_pos=len(service.world.changes)
        )

    return {"protection.list": listed, "protection.drill": drilled}
