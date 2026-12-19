"""The capability `checks` on the fake service: one made-up check, and its tries.

The fake holds one check, which its jobs name. It was never tried, so it
is worth less until a try. A try ends at once with every planted case
caught, so the app can show a check before and after. Its work is kept
as the service keeps it, done, with the check as its result.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.core.link import check_record
from lamplighter.ports import PlantedCase, owner_wire, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CheckGetParams,
    CheckGetReturns,
    CheckTryParams,
    CheckTryReturns,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

NAME = "inbox-summary"
NO_CHECK = "No check in the checks folder has that name."
_SCRIPT = (
    "#!/bin/bash\n# strength: verifies\n"
    'grep -q "made-up" summary.txt && echo "The summary is there."\n'
)
_HASH = "c" * 64
_CASES = (
    PlantedCase(case="no-summary", expect="wrong", outcome="fail"),
    PlantedCase(case="empty-summary", expect="wrong", outcome="fail"),
    PlantedCase(case="old-summary", expect="wrong", outcome="fail"),
    PlantedCase(case="summary-of-another", expect="wrong", outcome="fail"),
    PlantedCase(case="cut-short", expect="wrong", outcome="fail"),
    PlantedCase(case="right-summary", expect="right", outcome="pass"),
    PlantedCase(case="right-again", expect="right", outcome="pass"),
)


def checks_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `checks`."""
    tried: list[bool] = [False]

    def check_now() -> records.Check:
        worth: tuple[records.CheckStrength, records.CheckMeasured] = (
            ("verifies", "clean") if tried[0] else ("necessary_only", "none")
        )
        cases = _CASES if tried[0] else ()
        return check_record(NAME, _SCRIPT, _HASH, worth, cases, ())

    async def get(params: CheckGetParams) -> CheckGetReturns | Refusal:
        if params.check != NAME:
            return refusal("no_such", NO_CHECK)
        return CheckGetReturns(check=check_now(), at_pos=len(service.world.changes))

    async def try_check(params: CheckTryParams) -> CheckTryReturns | Refusal:
        if params.check != NAME:
            return refusal("no_such", NO_CHECK)
        tried[0] = True
        at = utc_text(service.world.clock.now())
        operation = records.Operation(
            id=f"try-{params.request_id}",
            started_by="check.try",
            state="done",
            started_at=at,
            ended_at=at,
            done=len(_CASES),
            of=len(_CASES),
            result=owner_wire.to_wire(check_now()),
        )
        service.world.changes.append({"check_tried": NAME})
        return CheckTryReturns(operation=operation, at_pos=len(service.world.changes))

    return {"check.get": get, "check.try": try_check}
