"""Whether a model below the top of its ladder has used its share of the run. Pure."""

from lamplighter.core.model_choice import has_model_above
from lamplighter.core.route_step import is_private, profiles
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView


def share_used(view: RunView, spec: RunSpec) -> bool:
    """Say whether the run's model, below the top of its ladder, has used its share.

    A model below the top may use `ladder_share_permille` of the steps,
    and of the seconds, that the run had left when it was chosen. A run
    moves up on a failure, and a model that keeps working without
    finishing makes none, so without a share it would use the whole run
    and the model above would never be tried. A model at the top, or one
    the veto leaves with nothing above, has no share: it may use the rest.
    """
    route = view.route
    if route is None:
        return False
    private = is_private(view, spec)
    if not has_model_above(spec.routes, profiles(spec), private, route.position):
        return False
    share = spec.ladder_share_permille
    steps = max(1, (spec.max_steps - route.step) * share // 1_000)
    left_ms = spec.max_seconds * 1_000 - route.used_ms
    ms = max(1, left_ms * share // 1_000)
    return view.step - route.step >= steps or view.used_ms - route.used_ms >= ms
