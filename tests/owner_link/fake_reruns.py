"""The capability `reruns` on the fake service: its reads.

The fake's record holds one run, so a run compared with itself differs
nowhere, and a run it does not hold is refused. Its one job's check began
to fail at a made-up config, after a pass at the one before.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    RecordCompareParams,
    RecordCompareReturns,
    RecordFirstFailureParams,
    RecordFirstFailureReturns,
    RunDifference,
)
from tests.owner_link.fake_developer import RUN

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

JOB = "made-up-job"
FAILED_UNDER = "f" * 64
PASSED_UNDER = "e" * 64


def reruns_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each read of `reruns`."""

    async def compare(params: RecordCompareParams) -> RecordCompareReturns | Refusal:
        if RUN not in (params.first, params.second) or params.first != params.second:
            return refusal("no_such", "No run has that id.")
        same = RunDifference(config_differs=False, code_differs=False, parts=())
        return RecordCompareReturns(difference=same, at_pos=len(service.world.changes))

    async def first_failure(
        params: RecordFirstFailureParams,
    ) -> RecordFirstFailureReturns:
        at_pos = len(service.world.changes)
        if params.job != JOB:
            return RecordFirstFailureReturns(at_pos=at_pos)
        return RecordFirstFailureReturns(
            config=FAILED_UNDER,
            before=PASSED_UNDER,
            failed_run="made-up-failed-run",
            passed_run="made-up-passed-run",
            at_pos=at_pos,
        )

    return {"record.compare": compare, "record.first_failure": first_failure}
