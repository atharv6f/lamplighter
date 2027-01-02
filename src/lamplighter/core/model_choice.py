"""Which model a run uses, from the rule table and the run's facts. Pure."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.prompt_limit import own_output, prompt_limit
from lamplighter.core.route_table import Route
from lamplighter.ports import ModelProfile

type Signal = Literal[
    "invalid_calls",
    "repeated_call",
    "empty_reply",
    "refused",
    "model_failed",
    "too_large",
    "check_failed",
    "share_used",
]
type ChoiceReason = Literal["start", "skipped"] | Signal


@dataclass(frozen=True, slots=True)
class ModelCall:
    """What the next call of a run needs from a model.

    `size` is the session's last known prompt size in tokens, on the safe
    side, or None in a new session. `max_output` is the run's cap on one
    call's output, which each model takes down to its own most, and
    `max_prompt_tokens` the cap on every model's limit. A model fits when
    its limit holds `size`. `images` says whether the session holds an image.
    `free_only` says the day's money is used up, so only a model on this Mac
    may be called: the route stays, and each paid model on it is struck.
    """

    kept_here: bool
    size: int | None
    max_output: int
    max_prompt_tokens: int
    images: bool
    free_only: bool = False

    @property
    def stays_on_mac(self) -> bool:
        """Whether the call may go only to a model on this Mac."""
        return self.kept_here or self.free_only


@dataclass(frozen=True, slots=True)
class RouteState:
    """Where a run is on its ladder.

    `position` is the place of the run's last choice on the ladder as the
    settings write it, or None before its first. `signal` is the one standing
    since that choice, or None. `health` says for each name whether it is up;
    a name with no answer counts as up.
    """

    position: int | None
    signal: Signal | None
    health: Mapping[str, bool]


@dataclass(frozen=True, slots=True)
class Choice:
    """Use this model from now on."""

    route_id: str
    model: str
    position: int
    reason: ChoiceReason


@dataclass(frozen=True, slots=True)
class LastChoice:
    """Where a run's last choice was: its route, and its place on that ladder."""

    route_id: str
    position: int


@dataclass(frozen=True, slots=True)
class Keep:
    """Use the model of the last choice, and write nothing."""


@dataclass(frozen=True, slots=True)
class NoModel:
    """No model the rules allow is up.

    `ladder` holds the names left after the veto, or for a repair the names
    it may take, so the notice names only models that were asked.
    """

    route_id: str
    ladder: tuple[str, ...]


def route_for(routes: Sequence[Route], kept_here: bool) -> Route:
    """Give the first route whose `when` holds. The last one always holds."""
    return next(
        r for r in routes if r.when == "always" or (kept_here and r.when == "private")
    )


def allowed(
    route: Route, models: Mapping[str, ModelProfile], stays_on_mac: bool
) -> tuple[tuple[int, str], ...]:
    """Give the route's ladder after the veto, each name with its place as written.

    The veto: for a call that must stay on this Mac, as a kept one, every
    name whose calls leave it is struck. It reads no setting but the profiles.
    """
    return tuple(
        (place, name)
        for place, name in enumerate(route.models)
        if not stays_on_mac or models[name].stays_on_mac
    )


def choose(
    routes: Sequence[Route],
    models: Mapping[str, ModelProfile],
    call: ModelCall,
    state: RouteState,
) -> Choice | Keep | NoModel:
    """Give the model a run uses next.

    A run starts on the first name that is up and fits, and moves only up,
    one choice at a time, and only when a signal stands. At the start, the
    size only moves the run up the ladder: when no model that is up fits,
    the run starts on the first that is up, since the context step can make
    the history shorter. In a session with an image, it starts on the first
    of those that sees images, and on one that does not when none does: that
    model is told an image was there. No model is given only when none is up.
    """
    route = route_for(routes, call.kept_here)
    ladder = allowed(route, models, call.stays_on_mac)
    if state.position is None:
        return _start(route, ladder, models, call, state)
    if state.signal is None:
        return Keep()
    current = models[route.models[state.position]].window
    for place, name in ladder:
        if place <= state.position or not _fits(models[name], name, call, state):
            continue
        if state.signal == "too_large" and models[name].window <= current:
            continue
        return Choice(route.id, name, place, state.signal)
    return Keep()


def choose_repair(
    routes: Sequence[Route],
    models: Mapping[str, ModelProfile],
    call: ModelCall,
    repaired: LastChoice | None,
    health: Mapping[str, bool],
) -> Choice | NoModel:
    """Give a repair run's first model, from the attempt it repairs.

    `repaired` is the last choice of that attempt. After a model on this
    Mac, the repair takes the first name above it that fits, or else the
    name at its place. After a model off this Mac, what stands above is a
    backup and may be a weaker one, so the repair takes the name at its
    place first, and one above only when that does not fit. The reason is
    `check_failed`. With neither there is no model, and a name the veto
    struck is never given. On another route, or with no choice to start
    from, it starts as any run does.
    """
    route = route_for(routes, call.kept_here)
    ladder = allowed(route, models, call.stays_on_mac)
    fresh = RouteState(None, None, health)
    if repaired is None or repaired.route_id != route.id:
        return _start(route, ladder, models, call, fresh)
    above = [entry for entry in ladder if entry[0] > repaired.position]
    same = [entry for entry in ladder if entry[0] == repaired.position]
    on_this_mac = models[route.models[repaired.position]].stays_on_mac
    order = (*above, *same) if on_this_mac else (*same, *above)
    for place, name in order:
        if _fits(models[name], name, call, fresh):
            return Choice(route.id, name, place, "check_failed")
    # A name below the attempt's may be up, but a repair never moves down.
    return NoModel(route.id, tuple(name for _, name in (*same, *above)))


def _start(
    route: Route,
    ladder: Sequence[tuple[int, str]],
    models: Mapping[str, ModelProfile],
    call: ModelCall,
    state: RouteState,
) -> Choice | NoModel:
    up = [(place, name) for place, name in ladder if state.health.get(name, True)]
    fitting = [entry for entry in up if _fits(models[entry[1]], entry[1], call, state)]
    if not up:
        return NoModel(route.id, tuple(name for _, name in ladder))
    able = fitting or up
    seeing = [entry for entry in able if call.images and models[entry[1]].images]
    place, name = (seeing or able)[0]
    reason = "start" if place == ladder[0][0] else "skipped"
    return Choice(route.id, name, place, reason)


def has_model_above(
    routes: Sequence[Route],
    models: Mapping[str, ModelProfile],
    kept_here: bool,
    position: int,
) -> bool:
    """Say whether the ladder, after the veto, has a name above this place.

    Health is not read, so the answer is the same each time it is asked.
    """
    route = route_for(routes, kept_here)
    return any(place > position for place, _ in allowed(route, models, kept_here))


def _fits(profile: ModelProfile, name: str, call: ModelCall, state: RouteState) -> bool:
    output = own_output(profile, call.max_output)
    limit = prompt_limit(profile.window, output, call.max_prompt_tokens)
    return state.health.get(name, True) and limit >= (call.size or 0)
