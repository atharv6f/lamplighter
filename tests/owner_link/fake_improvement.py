"""The capability `improvement` on the fake service: the loop, its settings, candidates.

The fake's loop has a config in use, no candidate and no move yet, so a
try, a promotion or a withdrawal names no candidate, and there is no config to
go back to.
Its settings are held in memory, at what a new settings file ships with,
and a change of them moves the mark. The fake sends no challenge, so a
change is done at once.
"""

import dataclasses
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CandidateGetParams,
    CandidateListParams,
    CandidateListReturns,
    CandidatePromoteParams,
    CandidateTryParams,
    CandidateWithdrawParams,
    ImprovementGetParams,
    ImprovementGetReturns,
    ImprovementGoBackParams,
    ImprovementSetParams,
    ImprovementSetReturns,
    LoopLimits,
    WaitRule,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

# The config the fake's loop has in use: a made-up id.
ACTIVE = "c" * 64


@dataclass
class _Loop:
    # The fake loop's settings, as a change leaves them.
    limits: LoopLimits
    wait: WaitRule


def improvement_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `improvement` built so far."""
    limits = LoopLimits(
        month_cost=40_000_000,
        month_spent=0,
        held_out_uses=4,
        held_out_used=0,
        machine_hours=None,
        machine_hours_used=0,
        only_idle_on_power=False,
    )
    held = _Loop(limits, WaitRule(on=False, after_promotions=10, hours=48, streak=0))

    def mark() -> str:
        return hashlib.sha256(repr(held).encode("utf-8")).hexdigest()

    async def get(params: ImprovementGetParams) -> ImprovementGetReturns:
        del params
        return ImprovementGetReturns(
            active=ACTIVE,
            go_back_to=None,
            in_rollout=None,
            limits=held.limits,
            wait=held.wait,
            moves=(),
            rev=mark(),
            at_pos=len(service.world.changes),
        )

    async def list_candidates(params: CandidateListParams) -> CandidateListReturns:
        del params
        return CandidateListReturns(
            candidates=(), rev=mark(), at_pos=len(service.world.changes)
        )

    async def get_candidate(params: CandidateGetParams) -> Refusal:
        del params
        return refusal("no_such", "No candidate has that id.")

    async def move_candidate(
        params: CandidatePromoteParams | CandidateTryParams | CandidateWithdrawParams,
    ) -> Refusal:
        del params
        return refusal("no_such", "No candidate has that id.")

    async def go_back(params: ImprovementGoBackParams) -> Refusal:
        del params
        return refusal(
            "changed_since_shown", "It changed since you saw it. Look again."
        )

    async def set_loop(params: ImprovementSetParams) -> ImprovementSetReturns:
        given = {
            "month_cost": params.month_cost,
            "machine_hours": params.machine_hours,
            "only_idle_on_power": params.only_idle_on_power,
        }
        limits = dataclasses.replace(
            held.limits,
            **{name: value for name, value in given.items() if value is not None},
        )
        wait = held.wait
        if params.wait_on is not None:
            wait = dataclasses.replace(wait, on=params.wait_on)
        if (limits, wait) != (held.limits, held.wait):
            held.limits, held.wait = limits, wait
            service.world.changes.append({"loop_set": True})
        return ImprovementSetReturns(at_pos=len(service.world.changes))

    return {
        "improvement.get": get,
        "improvement.set": set_loop,
        "candidate.list": list_candidates,
        "candidate.get": get_candidate,
        "candidate.promote": move_candidate,
        "candidate.try": move_candidate,
        "candidate.withdraw": move_candidate,
        "improvement.go_back": go_back,
    }
