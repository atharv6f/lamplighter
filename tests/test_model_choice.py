"""The model choice: the worked cases, and its laws over random tables and runs."""

import dataclasses
import random
from collections.abc import Mapping

import pytest

from lamplighter.core import Route
from lamplighter.core.model_choice import (
    Choice,
    Keep,
    ModelCall,
    NoModel,
    RouteState,
    Signal,
    allowed,
    choose,
    has_model_above,
    route_for,
)
from lamplighter.core.prompt_limit import own_output, prompt_limit
from lamplighter.ports import ModelProfile

SIGNALS: tuple[Signal, ...] = (
    "invalid_calls",
    "repeated_call",
    "empty_reply",
    "refused",
    "model_failed",
    "too_large",
)


def profile(window: int, stays_on_mac: bool, images: bool) -> ModelProfile:
    return ModelProfile(
        adapter="openai_chat" if stays_on_mac else "anthropic",
        model="made-up",
        max_output=16_000,
        tool_calls=True,
        cache_hints=0,
        count_error_permille=0,
        window=window,
        concurrent_requests=1,
        stays_on_mac=stays_on_mac,
        images=images,
    )


MODELS = {
    "local": profile(65_536, True, images=False),
    "frontier": profile(1_000_000, False, images=True),
}
DEFAULT = Route("default", "always", ("local", "frontier"))
PRIVATE = Route("private", "private", ("local", "frontier"))
BACKWARDS = Route("private", "private", ("frontier", "local"))
UP = {"local": True, "frontier": True}


def call(
    kept_here: bool = False, size: int | None = None, images: bool = False
) -> ModelCall:
    return ModelCall(
        kept_here=kept_here,
        size=size,
        max_output=16_000,
        max_prompt_tokens=1_000_000,
        images=images,
    )


def state(
    position: int | None = None,
    signal: Signal | None = None,
    health: Mapping[str, bool] = UP,
) -> RouteState:
    return RouteState(position=position, signal=signal, health=health)


# The worked cases of the design, one row each.

WORKED = [
    ((DEFAULT,), call(), state(), Choice("default", "local", 0, "start")),
    (
        (DEFAULT,),
        call(),
        state(health={"local": False, "frontier": True}),
        Choice("default", "frontier", 1, "skipped"),
    ),
    (
        (DEFAULT,),
        call(size=50_000),
        state(),
        Choice("default", "frontier", 1, "skipped"),
    ),
    ((DEFAULT,), call(), state(0), Keep()),
    (
        (DEFAULT,),
        call(),
        state(0, "invalid_calls"),
        Choice("default", "frontier", 1, "invalid_calls"),
    ),
    ((DEFAULT,), call(), state(1, "refused"), Keep()),
    ((PRIVATE, DEFAULT), call(True), state(), Choice("private", "local", 0, "start")),
    ((PRIVATE, DEFAULT), call(True), state(0, "model_failed"), Keep()),
    (
        (PRIVATE, DEFAULT),
        call(True),
        state(health={"local": False, "frontier": True}),
        NoModel("private", ("local",)),
    ),
    (
        (Route("default", "always", ("frontier",)),),
        call(True),
        state(),
        NoModel("default", ()),
    ),
    ((BACKWARDS, DEFAULT), call(True), state(), Choice("private", "local", 1, "start")),
    # The local model sees no image, so a session with one starts above it,
    # but not when that one is down or the session is kept here.
    (
        (DEFAULT,),
        call(images=True),
        state(),
        Choice("default", "frontier", 1, "skipped"),
    ),
    (
        (DEFAULT,),
        call(images=True),
        state(health={"local": True, "frontier": False}),
        Choice("default", "local", 0, "start"),
    ),
    (
        (PRIVATE, DEFAULT),
        call(True, images=True),
        state(),
        Choice("private", "local", 0, "start"),
    ),
    ((DEFAULT,), call(images=True), state(0), Keep()),
]


@pytest.mark.parametrize(("routes", "asked", "where", "answer"), WORKED)
def test_each_worked_case_gives_its_answer(
    routes: tuple[Route, ...], asked: ModelCall, where: RouteState, answer: object
) -> None:
    assert choose(routes, MODELS, asked, where) == answer


def test_a_name_fits_only_with_room_for_the_whole_reply() -> None:
    just = call(size=65_536 - 16_000)
    assert choose((DEFAULT,), MODELS, just, state()) == Choice(
        "default", "local", 0, "start"
    )
    over = call(size=65_536 - 16_000 + 1)
    assert choose((DEFAULT,), MODELS, over, state()) == Choice(
        "default", "frontier", 1, "skipped"
    )


def test_room_for_the_session_goes_before_seeing_its_images() -> None:
    models = {
        "local": profile(65_536, True, images=True),
        "frontier": profile(1_000_000, False, images=False),
    }
    asked = call(size=500_000, images=True)
    assert choose((DEFAULT,), models, asked, state()) == Choice(
        "default", "frontier", 1, "skipped"
    )


def test_a_name_fits_only_when_its_limit_holds_the_size() -> None:
    # A cap of 30,000 binds under the local model's window less its output,
    # 49,536, so the limit is the cap.
    capped = dataclasses.replace(call(size=30_000), max_prompt_tokens=30_000)
    assert choose((DEFAULT,), MODELS, capped, state()) == Choice(
        "default", "local", 0, "start"
    )
    # The cap binds the frontier model too, though its window holds far more.
    # With no model that fits, the run starts on the first that is up.
    over = dataclasses.replace(capped, size=30_001)
    assert choose((DEFAULT,), MODELS, over, state()) == Choice(
        "default", "local", 0, "start"
    )


def test_a_run_starts_on_the_first_model_up_when_none_fits_by_size() -> None:
    # The context step can make the history shorter, so a size no limit
    # holds never leaves a run with no model while one is up.
    huge = call(size=2_000_000)
    assert choose((DEFAULT,), MODELS, huge, state()) == Choice(
        "default", "local", 0, "start"
    )
    local_down = state(health={"local": False, "frontier": True})
    assert choose((DEFAULT,), MODELS, huge, local_down) == Choice(
        "default", "frontier", 1, "skipped"
    )
    none_up = state(health={"local": False, "frontier": False})
    assert choose((DEFAULT,), MODELS, huge, none_up) == NoModel(
        "default", ("local", "frontier")
    )


def test_a_signal_moves_a_run_only_to_a_model_whose_limit_holds_the_size() -> None:
    # After a run started on a model too small, a signal moves it only to
    # a model that fits: here none, so it keeps its model.
    huge = call(size=2_000_000)
    assert choose((DEFAULT,), MODELS, huge, state(0, "model_failed")) == Keep()


def test_too_large_moves_only_to_a_larger_window() -> None:
    models = {**MODELS, "other": profile(65_536, True, images=False)}
    ladder = Route("default", "always", ("local", "other", "frontier"))
    answer = choose((ladder,), models, call(), state(0, "too_large"))
    assert answer == Choice("default", "frontier", 2, "too_large")
    answer = choose((ladder,), models, call(), state(0, "model_failed"))
    assert answer == Choice("default", "other", 1, "model_failed")


def test_a_model_above_that_is_down_keeps_the_run_where_it_is() -> None:
    down = {"local": True, "frontier": False}
    assert choose((DEFAULT,), MODELS, call(), state(0, "refused", down)) == Keep()


def test_a_name_with_no_health_answer_counts_as_up() -> None:
    assert choose((DEFAULT,), MODELS, call(), state(health={})) == Choice(
        "default", "local", 0, "start"
    )


def test_a_private_call_takes_the_private_route_and_others_the_default() -> None:
    assert route_for((PRIVATE, DEFAULT), True) == PRIVATE
    assert route_for((PRIVATE, DEFAULT), False) == DEFAULT


def test_the_veto_keeps_places_as_written() -> None:
    assert allowed(BACKWARDS, MODELS, True) == ((1, "local"),)
    assert allowed(BACKWARDS, MODELS, False) == ((0, "frontier"), (1, "local"))


def test_a_model_above_is_read_after_the_veto() -> None:
    assert has_model_above((DEFAULT,), MODELS, False, 0)
    assert not has_model_above((DEFAULT,), MODELS, False, 1)
    assert not has_model_above((PRIVATE, DEFAULT), MODELS, True, 0)


# The laws, over random tables and random runs with a fixed seed.

NAMES = ("tiny", "local", "big-local", "frontier", "frontier-two")


def random_models(rng: random.Random) -> dict[str, ModelProfile]:
    return {
        name: profile(
            rng.choice((8_192, 32_768, 65_536, 131_072, 1_000_000)),
            stays_on_mac=rng.random() < 0.5,
            images=rng.random() < 0.5,
        )
        for name in NAMES
    }


def _has_room(model: ModelProfile, asked: ModelCall) -> bool:
    output = own_output(model, asked.max_output)
    limit = prompt_limit(model.window, output, asked.max_prompt_tokens)
    return limit >= (asked.size or 0)


def random_table(rng: random.Random) -> tuple[Route, ...]:
    def ladder() -> tuple[str, ...]:
        return tuple(rng.sample(NAMES, rng.randint(1, len(NAMES))))

    routes: list[Route] = []
    if rng.random() < 0.7:
        routes.append(Route("private", "private", ladder()))
    routes.append(Route("default", "always", ladder()))
    return tuple(routes)


def test_the_laws_hold_over_random_tables_and_runs() -> None:
    rng = random.Random(7)
    checked = 0
    for _ in range(3_000):
        models = random_models(rng)
        routes = random_table(rng)
        kept_here = rng.random() < 0.5
        ladder = allowed(route_for(routes, kept_here), models, kept_here)
        position: int | None = None
        moves = 0
        for _ in range(rng.randint(1, 30)):
            signal = rng.choice((None, *SIGNALS)) if position is not None else None
            health = {n: rng.random() < 0.8 for n in NAMES}
            asked = ModelCall(
                kept_here,
                rng.choice((None, 1_000, 20_000, 60_000, 500_000)),
                16_000,
                rng.choice((100_000, 1_000_000)),
                rng.random() < 0.3,
            )
            where = RouteState(position, signal, health)
            answer = choose(routes, models, asked, where)
            # 1. The same inputs give the same answer.
            assert answer == choose(routes, models, asked, where)
            if isinstance(answer, NoModel):
                # 6. Only before a run's first choice, and only when no
                # name left on the ladder is up, whatever the size.
                assert position is None
                assert not any(health[name] for _, name in ladder)
                break
            if isinstance(answer, Keep):
                continue
            # 2. A kept call never names a model that leaves this Mac.
            if kept_here:
                assert models[answer.model].stays_on_mac
            # 3. A later choice is higher, so it names another model.
            if position is not None:
                assert answer.position > position
                assert answer.model != route_for(routes, kept_here).models[position]
                moves += 1
            # 5. A route of the settings, and a model that is up.
            assert answer.route_id in {r.id for r in routes}
            # 7. With an image, a run starts on a model that does not see it
            # only when none that is up and has the room does.
            if position is None and asked.images and not models[answer.model].images:
                assert not any(
                    models[n].images and health[n] and _has_room(models[n], asked)
                    for _, n in ladder
                )
            assert health[answer.model]
            position = answer.position
            checked += 1
        # 4. At most one move fewer than the names left on the ladder.
        assert moves <= max(len(ladder) - 1, 0)
    assert checked > 3_000


def test_the_veto_holds_whatever_the_private_route_lists() -> None:
    only_frontier = Route("private", "private", ("frontier",))
    for where in (state(), state(health={"local": True, "frontier": True})):
        answer = choose((only_frontier, DEFAULT), MODELS, call(True), where)
        assert answer == NoModel("private", ())


def test_a_choice_at_the_top_after_the_veto_is_kept() -> None:
    answer = choose((PRIVATE, DEFAULT), MODELS, call(True), state(0, "too_large"))
    assert answer == Keep()
