"""A launch you say yes to hours later, with a kill at every port call.

The first process asks. The next one starts after the yes is late: the
launch waits for the model to look, the model makes the same call again,
and it runs on that yes. Each process from the second is killed in turn at
each point, and later processes finish the chat. A kill before the question
is asked makes no late yes, and the question's own kill tests cover it.
"""

import dataclasses

from lamplighter.core.late_yes import LATE_AFTER
from tests.approval_kit import ASKED, PROCESSES, chat_wrong, launch, of, world_for
from tests.kill_kit import (
    INTERRUPTED_ANSWERS,
    Point,
    Scenario,
    World,
    call,
    ended,
    points,
    run_process,
)
from tests.kill_scenarios import calls, text

LAUNCH = "Launch the rocket."


def late_launch() -> Scenario:
    """The launch of the approval kit, made again after a yes that came late."""
    return dataclasses.replace(
        launch(dataclasses.replace(ASKED, approval_ms=72 * 60 * 60 * 1000)),
        script={
            LAUNCH: (
                calls(call("c1", "launch", what="rocket")),
                calls(call("c2", "note", n=1)),
                calls(call("c3", "launch", what="rocket")),
                text("Launched."),
            )
        },
    )


def played(kill: tuple[int, Point] | None = None) -> tuple[World, list[int]]:
    """Run the chat over its processes, and give the port calls each made."""
    scenario = late_launch()
    world = world_for(scenario, "yes")
    counts: list[int] = []
    for number in range(1, PROCESSES + 1):
        if number == 2:
            world.clock.seconds += LATE_AFTER.total_seconds()
        at = kill[1] if kill is not None and kill[0] == number else None
        counts.append(run_process(world, scenario, at).calls)
    return world, counts


def wrong_in(world: World) -> list[str]:
    stores = ended(world)
    wrong = chat_wrong(world, 1)
    answers = [e.payload.get("harness") for e in of(stores.events, "tool_result")]
    # A kill as the launch begins may leave it not made. The model is then
    # told that it was cut off, and it is never made twice.
    launched = 0 if answers[-1] in INTERRUPTED_ANSWERS else 1
    if len(world.made.launched) not in (launched, 1):
        wrong.append(f"launched {len(world.made.launched)} times, answers {answers}")
    if stores.run_ends != ["done"]:
        wrong.append(f"the run ended {stores.run_ends}")
    if len(of(stores.events, "approval_asked")) != 1:
        wrong.append("you were asked again")
    return wrong


def test_with_no_kill_the_launch_waits_for_the_look_and_runs_once() -> None:
    world, _ = played()
    assert wrong_in(world) == []
    answers = [e.payload.get("harness") for e in of(ended(world).events, "tool_result")]
    assert answers == ["late_yes", None, None]


def test_a_kill_at_any_port_call_after_the_late_yes_launches_once_on_one_yes() -> None:
    _, counts = played()
    assert counts[1] > 10
    wrong: list[str] = []
    for number, count in enumerate(counts[1:], start=2):
        for point in points(count):
            world, _ = played((number, point))
            wrong += [f"{number} {point}: {w}" for w in wrong_in(world)]
    assert wrong == []
