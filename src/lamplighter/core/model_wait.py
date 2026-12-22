"""A run that can call no model yet, since one it may use is being downloaded."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.ports import ModelProfile


@dataclass(frozen=True, slots=True)
class AwaitingModel:
    """A run that waits until a model it may use is on this Mac.

    Nothing was saved for the wait. `session_id` is the session that needs
    the model: the run's own, or its child's. `models` is what a request
    calls each model on its way that the run could use. The run is carried
    on again once one of them no longer is: it is here, or its download
    failed. `portable_config_id` is the stored config the run is on, so the
    worker can wake the run when that config is taken out of use.
    """

    session_id: str
    models: frozenset[str]
    portable_config_id: str | None

    def is_over(self, coming: frozenset[str]) -> bool:
        """Say whether one of the models it waits for is no longer on its way."""
        return not self.models <= coming


def awaiting(
    session_id: str,
    view: RunView,
    spec: RunSpec,
    ladder: Sequence[str],
    known: Mapping[str, ModelProfile],
    deps: Deps,
) -> AwaitingModel | None:
    """Give the wait of a run with no model up, or None when none is on its way.

    A rehearsal never waits.
    """
    if spec.kind == "shadow":
        return None
    models = deps.coming() & {known[name].model for name in ladder}
    if not models:
        return None
    return AwaitingModel(session_id, models, view.portable_config_id)
