"""The capability `self_tests`: the connection points, and the tests run from the app.

The runs are long work: each starts an operation that gives a `TestRun`.
Both run on the trial copy, and are refused when it is not set up.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.connection_points import POINTS, Point, count_tests, point_named
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.wire_self_tests import SelfTestParts
from lamplighter.app.self_test_runs import (
    NO_TRIAL,
    OWNER_POINTS,
    SelfTestRuns,
    StopAsked,
    run_kill_tests,
    run_part_tests,
)
from lamplighter.core.link import marked
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_wire import to_wire

NO_POINT = "No connection point has that name."
NO_MODULE = "part: give the full path of a Python module, a file ending in .py."

# One run of the tests, once its parts are known, given how to tell that
# you asked to stop it. It gives None once stopped.
type _Tests = Callable[[StopAsked], Awaitable[records.TestRun | Refusal | None]]


async def selftest_points(
    context: LinkContext, params: records.SelftestPointsParams
) -> records.SelftestPointsReturns | Refusal | Failure:
    """Give every connection point, with the part that fills it and its test count."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    contract = context.own.get(SelfTestParts).contract
    points = tuple(_shown(point, contract) for point in POINTS)
    return records.SelftestPointsReturns(points=points, at_pos=at_pos)


def _shown(point: Point, contract: Path | None) -> records.ConnectionPoint:
    return records.ConnectionPoint(
        name=point.name,
        line=marked(point.line, "harness"),
        part=", ".join(point.parts),
        tests=0 if contract is None else count_tests(point, contract),
    )


async def selftest_kill(
    context: LinkContext, params: records.SelftestKillParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to start today's part of the kill tests on the trial copy."""
    del params, client
    runs = _runs(context, "selftest.kill")
    if isinstance(runs, Refusal):
        return runs
    return Plan(
        way=Started(_Run(lambda stop: run_kill_tests(runs, stop)).work), state=""
    )


async def selftest_part(
    context: LinkContext, params: records.SelftestPartParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to run a point's contract tests on the owner's module, on the trial copy."""
    del client
    point = point_named(params.point)
    if point is None:
        return refusal("no_such", NO_POINT)
    if point.name not in OWNER_POINTS:
        return refusal("not_offered", _not_offered(point))
    part = Path(params.part)
    if not part.is_absolute() or part.suffix != ".py" or not part.is_file():
        return refusal("bad_request", NO_MODULE)
    runs = _runs(context, "selftest.part")
    if isinstance(runs, Refusal):
        return runs
    return Plan(
        way=Started(_Run(lambda stop: run_part_tests(runs, point, part, stop)).work),
        state="",
    )


def _runs(context: LinkContext, call: str) -> SelfTestRuns | Refusal:
    runs = context.own.get(SelfTestParts).runs
    if runs is None:
        return refusal("not_offered", f"This service does not offer {call}.")
    # Looked at again when the run starts: this answers at once when the
    # trial copy is plainly not there.
    if runs.trial() is None:
        return refusal("no_trial_copy", NO_TRIAL)
    return runs


def _not_offered(point: Point) -> str:
    offered = ", ".join(sorted(OWNER_POINTS))
    return (
        f"{point.name}'s tests build their parts with test settings of their own, so"
        f" a part of yours can be tested only at {offered}."
    )


@dataclass(frozen=True)
class _Run:
    """One run of the tests, as long work."""

    tests: _Tests

    async def work(self, progress: Progress) -> JsonValue | Refusal | Failure:
        await progress.step(None, None, "Running the tests on the trial copy.")
        found = await self.tests(lambda: progress.cancel_asked)
        if found is None or isinstance(found, Refusal):
            return found
        return to_wire(found)


READS: Mapping[str, ReadHandler] = {"selftest.points": selftest_points}

ACTS: Mapping[str, ActRow] = {
    "selftest.kill": ActRow(handler=selftest_kill),
    "selftest.part": ActRow(handler=selftest_part),
}
