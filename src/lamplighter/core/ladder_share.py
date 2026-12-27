"""Whether a model on this Mac has used its share of the run. Pure."""

from lamplighter.core.model_choice import has_model_above
from lamplighter.core.route_step import is_private, profiles
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView

# What the share is taken of in a run with no limit on its steps or its time:
# the limits the bench's trials run under, which is what the share was tried
# with.
_USUAL_STEPS = 40
_USUAL_MS = 1_200_000


def share_used(view: RunView, spec: RunSpec) -> bool:
    """Say whether the run's model, on this Mac and below the top, has used its share.

    A model on this Mac below the top of its ladder may use
    `ladder_share_permille` of the steps, and of the seconds, that the run
    had left when it was chosen. A run moves up on a failure, and a model
    that keeps working without finishing makes none, so without a share it
    would use the whole run and the model above would never be tried. In a
    run with no limit the share is of a usual run's 40 steps and 20
    minutes. A model at the top, or one the veto leaves with nothing above,
    has no share: it may use the rest.

    A model off this Mac has no share either. What stands above it is a
    backup, for when it fails, and a long run it does well stays with it.
    """
    route = view.route
    if route is None:
        return False
    private = is_private(view, spec)
    known = profiles(spec)
    if not known[route.model].stays_on_mac:
        return False
    if not has_model_above(spec.routes, known, private, route.position):
        return False
    share = spec.ladder_share_permille
    left = _USUAL_STEPS if spec.max_steps is None else spec.max_steps - route.step
    steps = max(1, left * share // 1_000)
    left_ms = (
        _USUAL_MS
        if spec.max_seconds is None
        else spec.max_seconds * 1_000 - route.used_ms
    )
    ms = max(1, left_ms * share // 1_000)
    return (
        view.counted_steps - route.step >= steps or view.used_ms - route.used_ms >= ms
    )
