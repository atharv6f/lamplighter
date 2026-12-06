"""The simulated service's parts that meet the faults of a plan at a call.

A tool that lies, a stream that breaks, a model out of reach and a check
that fails. Each wraps the part it stands for and asks the run's
`CallFaults` at each call whether a fault hits it. A call no fault hits
is the inner part's.
"""

import math
from collections.abc import AsyncGenerator, Callable
from datetime import datetime

from lamplighter.ports import (
    Check,
    CheckRef,
    CheckVerdict,
    Clock,
    ErrorEvent,
    Evidence,
    Failure,
    JobResult,
    JsonObject,
    ModelEvent,
    ModelRequest,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    WakeAnswer,
)
from tests.sim.call_faults import CallFaults, CheckFault
from tests.sim.clock import START
from tests.sim.stretch import Stretch
from tests.sim.stretch_model import call_id_of

# What a tool that cannot say what it did answers.
LIE = Failure(
    kind="transient",
    effect="unknown",
    message="The made-up tool lost its answer.",
    source="sim",
)
# What a stream that broke part way gives, as a dropped connection does.
BROKEN = Failure(
    kind="transient",
    effect="none",
    message="The made-up stream broke.",
    source="sim",
)
# What a model call gives when it cannot reach its server: the network
# refuses it, or the server on the Mac is down.
UNREACHED = Failure(
    kind="unavailable",
    effect="none",
    message="The made-up model could not be reached.",
    source="sim",
)
# What a hosted model's call gives on a network that is silent, once the
# request's own time is out.
TIMED_OUT = Failure(
    kind="timeout",
    effect="none",
    message="The made-up model's request ran out of time.",
    source="sim",
)
# The script check's time limit, which a check that runs out of time takes.
CHECK_WALL_S = 60.0
# The pieces of a reply, which a break cuts after: the parts it is made of.
_PIECES = ("text", "reasoning", "tool_call")


class LyingTools:
    """Tools whose change a lie hits is made, then says unknown. Satisfies ToolProvider.

    A change lies only when the inner tool gave a result, so the change, or
    its refusal, is in the world, and the service must find out which.
    """

    def __init__(
        self,
        inner: ToolProvider,
        stretch: Stretch,
        faults: CallFaults,
        clock: Clock,
    ) -> None:
        """Lie for `inner` as `faults` says, finding each call in `stretch`."""
        self._inner = inner
        self._stretch = stretch
        self._faults = faults
        self._clock = clock

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the inner provider's tools."""
        return self._inner.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the inner provider's target."""
        return self._inner.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run a read, which never lies: it changes nothing to lie about."""
        return await self._inner.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the inner provider's plan."""
        return await self._inner.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the plan, then answer unknown if a lie hits this call."""
        result = await self._inner.apply(name, arguments, plan, confirmed)
        call_id = call_id_of(self._stretch, name, arguments)
        if isinstance(result, Failure) or call_id is None:
            return result
        # The monotonic clock counts the true seconds the faults are timed on.
        return LIE if self._faults.lies(call_id, self._clock.monotonic()) else result

    async def check(self, probe: JsonObject) -> bool | None:
        """Read the world, which holds what each lie did."""
        return await self._inner.check(probe)


async def broken(
    events: AsyncGenerator[ModelEvent], share: float
) -> AsyncGenerator[ModelEvent]:
    """Play `share` of a reply's pieces, then fail as a dropped connection does.

    Of n pieces, `floor(share * (n + 1))` come, so a break may come after
    every piece and before the reply's end.
    """
    played = [event async for event in events]
    pieces = [event for event in played if event.kind in _PIECES]
    for event in pieces[: math.floor(share * (len(pieces) + 1))]:
        yield event
    yield ErrorEvent(BROKEN, model_reported=None, skipped=0)


def local_cut_off(faults: CallFaults, clock: Clock) -> Failure | None:
    """Give how a call to the model on the Mac fails while it is down, or None.

    The Mac's network being down does not reach it.
    """
    # The monotonic clock counts the true seconds the faults are timed on.
    return UNREACHED if faults.local_model_down(clock.monotonic()) else None


async def hosted_cut_off(
    faults: CallFaults, clock: Clock, request: ModelRequest
) -> Failure | None:
    """Give how a call to a hosted model fails while the network is down, or None.

    A refused network fails it at once. A silent one gives no answer
    until the request's own time is out.
    """
    down = faults.network_down(clock.monotonic())
    if down == "silent":
        await clock.sleep(request.deadline_ms / 1000)
        return TIMED_OUT
    return UNREACHED if down == "refused" else None


class LocalHealth:
    """The Mac's model's health, down while a fault says so. Satisfies HealthCheck."""

    def __init__(self, faults: CallFaults, clock: Clock) -> None:
        """Answer as `faults` says, at the time on `clock`."""
        self._faults = faults
        self._clock = clock

    async def health(self) -> Failure | None:
        """Give the failure of a server that is down, or None when it is up."""
        down = self._faults.local_model_down(self._clock.monotonic())
        return UNREACHED if down else None


class FailingCheck:
    """A check whose run a fault hits crashes or runs out of time. Satisfies Check.

    Either way the verdict is unknown, as the script check gives, and a
    run out of time takes the check's whole time limit first. A wake test
    never fails here.
    """

    def __init__(
        self,
        inner: Check,
        faults: CallFaults,
        occurrence: Callable[[JobResult], str],
        clock: Clock,
    ) -> None:
        """Fail `inner`'s runs as `faults` says."""
        self._inner = inner
        self._faults = faults
        self._occurrence = occurrence
        self._clock = clock

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        """Give the inner check's verdict, or unknown when a fault hits this run."""
        how = self._fails(result)
        if how is None:
            return await self._inner.run(ref, result)
        if how == "timeout":
            await self._clock.sleep(CHECK_WALL_S)
            ended = f"at its time limit of {CHECK_WALL_S:.0f} seconds"
        else:
            ended = "with exit code 2"
        return CheckVerdict(
            outcome="unknown",
            strength="necessary_only",
            measured="none",
            evidence=(Evidence("note", f"The check ended {ended}."),),
            check_id=ref.name,
            check_hash=ref.hash,
            tainted=True,
        )

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        """Give the inner check's wake answer."""
        return await self._inner.wake(ref, job_id, due_at)

    def _fails(self, result: JobResult) -> CheckFault | None:
        job_id, _, due_at = self._occurrence(result).partition("@")
        due_s = (datetime.fromisoformat(due_at) - START).total_seconds()
        return self._faults.check_fails(job_id, result.attempt, due_s)
