"""A repair's first model follows from the attempt it repairs, under the same laws."""

import asyncio
import dataclasses
import random
from collections.abc import Mapping

from lamplighter.core import Route
from lamplighter.core.job_runs import Repair, repair_inbound, settle
from lamplighter.core.model_choice import (
    Choice,
    LastChoice,
    ModelCall,
    NoModel,
    allowed,
    choose_repair,
    route_for,
)
from lamplighter.core.prompt_limit import prompt_limit
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import ModelProfile
from tests.run_history import SESSION, History
from tests.test_model_choice import (
    DEFAULT,
    MODELS,
    NAMES,
    PRIVATE,
    UP,
    call,
    random_models,
    random_table,
)
from tests.test_repairs import ROW, events_of, of_type, scene, turn

TOP = LastChoice("default", 1)
BOTTOM = LastChoice("default", 0)


def test_a_repair_moves_one_model_up_from_a_model_on_this_mac() -> None:
    answer = choose_repair((DEFAULT,), MODELS, call(), BOTTOM, UP)
    assert answer == Choice("default", "frontier", 1, "check_failed")


def test_a_repair_at_the_top_keeps_its_model_and_says_why() -> None:
    answer = choose_repair((DEFAULT,), MODELS, call(), TOP, UP)
    assert answer == Choice("default", "frontier", 1, "check_failed")


def test_a_repair_stays_when_the_model_above_is_down_or_too_small() -> None:
    down = {"local": True, "frontier": False}
    answer = choose_repair((DEFAULT,), MODELS, call(), BOTTOM, down)
    assert answer == Choice("default", "local", 0, "check_failed")
    small = {**MODELS, "frontier": dataclasses.replace(MODELS["local"])}
    big = call(size=60_000)
    assert choose_repair((DEFAULT,), small, big, BOTTOM, UP) == NoModel(
        "default", ("local", "frontier")
    )


def test_a_repair_with_nothing_left_that_fits_has_no_model() -> None:
    # The model below is up, but a repair never moves down, so the notice
    # names only the one it could take.
    down = {"local": True, "frontier": False}
    answer = choose_repair((DEFAULT,), MODELS, call(), TOP, down)
    assert answer == NoModel("default", ("frontier",))


def test_a_repair_takes_the_first_model_above_and_not_the_top() -> None:
    three = Route("default", "always", ("local", "middle", "frontier"))
    models = {**MODELS, "middle": dataclasses.replace(MODELS["frontier"])}
    answer = choose_repair((three,), models, call(), BOTTOM, UP)
    assert answer == Choice("default", "middle", 1, "check_failed")


def test_a_repair_after_a_paid_model_keeps_it_and_not_its_backup() -> None:
    # The backup may be the weaker of the two, such as a model on this Mac.
    paid_first = Route("default", "always", ("frontier", "local"))
    answer = choose_repair((paid_first,), MODELS, call(), BOTTOM, UP)
    assert answer == Choice("default", "frontier", 0, "check_failed")


def test_a_repair_after_a_paid_model_that_is_down_takes_its_backup() -> None:
    paid_first = Route("default", "always", ("frontier", "local"))
    down = {"local": True, "frontier": False}
    answer = choose_repair((paid_first,), MODELS, call(), BOTTOM, down)
    assert answer == Choice("default", "local", 1, "check_failed")


def test_a_kept_repair_never_moves_to_a_model_the_veto_struck() -> None:
    kept_here = LastChoice("private", 0)
    answer = choose_repair((PRIVATE, DEFAULT), MODELS, call(True), kept_here, UP)
    assert answer == Choice("private", "local", 0, "check_failed")


def test_a_repair_on_another_route_or_with_no_choice_starts_afresh() -> None:
    # The session became private since the attempt chose on the default.
    answer = choose_repair((PRIVATE, DEFAULT), MODELS, call(True), BOTTOM, UP)
    assert answer == Choice("private", "local", 0, "start")
    answer = choose_repair((DEFAULT,), MODELS, call(), None, UP)
    assert answer == Choice("default", "local", 0, "start")


def test_the_laws_hold_for_a_repair_s_first_choice() -> None:
    rng = random.Random(11)
    checked = 0
    for _ in range(3_000):
        models = random_models(rng)
        routes = random_table(rng)
        kept_here = rng.random() < 0.5
        route = route_for(routes, kept_here)
        ladder = allowed(route, models, kept_here)
        where = rng.randrange(len(route.models))
        repaired = LastChoice(rng.choice((route.id, "other")), where)
        health = {n: rng.random() < 0.8 for n in NAMES}
        asked = call(kept_here, rng.choice((None, 1_000, 60_000, 500_000)))
        answer = choose_repair(routes, models, asked, repaired, health)
        same_route = repaired.route_id == route.id
        takes = [entry for entry in ladder if entry[0] >= where]
        if isinstance(answer, NoModel):
            if same_route:
                # Only when nothing it may take is up and fits.
                assert not any(fits(models, n, asked, health) for _, n in takes)
            else:
                # A fresh start, as any run's: only when no name is up.
                assert not any(health[n] for _, n in ladder)
            continue
        assert fits(models, answer.model, asked, health) or not same_route
        # A kept call never names a model that leaves this Mac.
        assert not kept_here or models[answer.model].stays_on_mac
        assert (answer.position, answer.model) in ladder
        assert health[answer.model]
        if repaired.route_id == route.id:
            # Never down the ladder, and the reason says it is a repair.
            assert answer.position >= where
            assert answer.reason == "check_failed"
            checked += 1
    assert checked > 500


def fits(
    models: Mapping[str, ModelProfile],
    name: str,
    asked: ModelCall,
    health: Mapping[str, bool],
) -> bool:
    limit = prompt_limit(models[name].window, asked.max_output, asked.max_prompt_tokens)
    return health[name] and limit >= (asked.size or 0)


def test_the_view_holds_the_choice_of_the_attempt_it_repairs() -> None:
    history = History(SESSION).start("Brief.", trigger="job")
    history.chose("local", 0)
    history.chose("frontier", 1, reason="model_failed")
    history.answered()
    history.end()
    # A run of yours between is attempt 0 too, but no job's.
    history.start("Mine.", "m2", "run-2")
    history.chose("local", 0)
    history.answered()
    history.end()
    history.start("Repair.", "m3", "run-3", trigger="repair", attempt=1)
    view = view_of(history.events)
    assert isinstance(view, RunView), view
    assert view.repaired_choice == LastChoice("default", 1)


def test_a_repair_saves_its_first_choice_with_the_reason() -> None:
    loop, check = scene("fail", "pass")
    turn(loop, check)
    found = settle(ROW, events_of(loop), ())
    assert isinstance(found, Repair)
    asyncio.run(loop.inbox.accept(repair_inbound(ROW, found)))
    turn(loop, check)
    first, again = of_type(loop, "route_decided")
    assert first.payload["reason"] == "start"
    # One model only, so the repair keeps it, and the log says why.
    assert (again.payload["model"], again.payload["reason"]) == (
        first.payload["model"],
        "check_failed",
    )
    assert again.payload["position"] == first.payload["position"]
