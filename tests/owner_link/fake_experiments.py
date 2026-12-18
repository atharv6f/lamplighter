"""The capability `experiments` on the fake service: a book of two made-up experiments.

The newer one is only planned; the older one was decided to keep its
candidate. An id the book does not hold is refused, as the service
refuses it.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.core.link import marked
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ChangedTask,
    Experiment,
    ExperimentGetParams,
    ExperimentGetReturns,
    ExperimentListParams,
    ExperimentListReturns,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

_WHAT = "bench/configs/made-up.toml against bench/configs/other.toml"
_BOOK = (
    Experiment(
        id="made-up-newer",
        planned_at="2026-12-02T10:00:00.000Z",
        what=marked(_WHAT, "harness"),
        set="dev",
    ),
    Experiment(
        id="made-up-older",
        planned_at="2026-12-01T10:00:00.000Z",
        what=marked(_WHAT, "harness"),
        set="dev",
        outcome="keep",
        why="better",
        up=1,
        down=0,
        same=1,
        cost=3_500,
    ),
)


def experiments_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `experiments`."""

    async def listed(params: ExperimentListParams) -> ExperimentListReturns:
        del params
        at_pos = len(service.world.changes)
        return ExperimentListReturns(experiments=_BOOK, next=None, at_pos=at_pos)

    async def got(params: ExperimentGetParams) -> ExperimentGetReturns | Refusal:
        found = next((e for e in _BOOK if e.id == params.experiment), None)
        if found is None:
            return refusal("no_such", "No experiment in the book has that id.")
        changed = (
            (ChangedTask(task="task-a", before="1 of 3 passed", after="3 of 3 passed"),)
            if found.outcome is not None
            else ()
        )
        return ExperimentGetReturns(
            experiment=found,
            rows=({"kind": "plan", "experiment": found.id},),
            changed_tasks=changed,
            at_pos=len(service.world.changes),
        )

    return {"experiment.list": listed, "experiment.get": got}
