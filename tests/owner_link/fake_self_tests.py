"""The capability `self_tests` on the fake service: the points, and runs done at once.

The points are the service's own, each with a made-up test count. The
fake sends no challenge, so a run starts at once, and its operation is
already done: the kill tests all passed, and a part's tests found one
broken promise.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.app.connection_points import POINTS
from lamplighter.core.link import marked
from lamplighter.ports.owner_records import (
    ConnectionPoint,
    Operation,
    SelftestKillParams,
    SelftestKillReturns,
    SelftestPartParams,
    SelftestPartReturns,
    SelftestPointsParams,
    SelftestPointsReturns,
    TestRun,
)
from lamplighter.ports.owner_wire import to_wire

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

_AT = "2026-12-09T14:15:04.000Z"
_KILLED = TestRun(ran=6, passed=6, first_failure=None, seconds=412.5)
_PART = TestRun(
    ran=29,
    passed=28,
    first_failure=marked(
        "a row breaking a rule is refused (yours): assert None is not None",
        "harness",
    ),
    seconds=1.25,
)


def self_tests_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `self_tests`."""

    async def points(params: SelftestPointsParams) -> SelftestPointsReturns:
        del params
        return SelftestPointsReturns(
            points=tuple(
                ConnectionPoint(
                    name=p.name,
                    line=marked(p.line, "harness"),
                    part=", ".join(p.parts),
                    tests=len(p.name),
                )
                for p in POINTS
            ),
            at_pos=len(service.world.changes),
        )

    def done(request_id: str, call: str, run: TestRun) -> Operation:
        return Operation(
            id=f"op-{request_id}",
            started_by=call,
            state="done",
            started_at=_AT,
            ended_at=_AT,
            result=to_wire(run),
        )

    async def killed(params: SelftestKillParams) -> SelftestKillReturns:
        operation = done(params.request_id, "selftest.kill", _KILLED)
        return SelftestKillReturns(
            operation=operation, at_pos=len(service.world.changes)
        )

    async def parted(params: SelftestPartParams) -> SelftestPartReturns:
        operation = done(params.request_id, "selftest.part", _PART)
        return SelftestPartReturns(
            operation=operation, at_pos=len(service.world.changes)
        )

    return {"selftest.points": points, "selftest.kill": killed, "selftest.part": parted}
