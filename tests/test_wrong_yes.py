"""A yes that is not an answer to the question runs nothing.

A yes typed while an earlier call ran, before the question was asked. A yes
stamped at the moment the question closed. A `yes.` and an `ok`. And a
question whose time ran out, with a kill as it closes and a yes that
arrived just before its end: it still closes as expired.
"""

import asyncio
import dataclasses
from datetime import datetime, timedelta

import pytest

from lamplighter.ports import Failure, Inbound, utc_text
from tests.approval_kit import (
    AnsweringChannel,
    chat_wrong,
    later,
    launch,
    of,
    world_for,
)
from tests.kill_kit import (
    Point,
    Scenario,
    World,
    call,
    ended,
    new_world,
    points,
    run_process,
)
from tests.kill_scenarios import calls, text
from tests.run_history import inbound

PROCESSES = 3


def with_replies(scenario: Scenario, *said: str) -> Scenario:
    """The scenario, with a reply to each text that is not an answer."""
    extra = {text_said: (text("That was not an answer."),) for text_said in said}
    return dataclasses.replace(scenario, script={**scenario.script, **extra})


def stamped(text_said: str, at: str) -> Inbound:
    return dataclasses.replace(inbound("late", text_said), sent_at=at, received_at=at)


def accept(world: World, made: Inbound) -> None:
    accepted = asyncio.run(world.stores.inbox.accept(made))
    assert not isinstance(accepted, Failure), accepted


def finish(world: World, scenario: Scenario, start: int = 0) -> None:
    for _ in range(start, PROCESSES):
        run_process(world, scenario)


def expires_at(world: World) -> str:
    (asked,) = of(ended(world).events, "approval_asked")
    return str(asked.payload["expires_at"])


EARLY = dataclasses.replace(
    launch(),
    name="a yes typed while a note runs, before the question",
    during_tool=inbound("m2", "yes"),
    arrives_on="note",
    script={
        "Launch the rocket.": (
            calls(call("c0", "note", n=1), call("c1", "launch", what="rocket")),
            text("Launched, or not."),
        ),
        "yes": (text("I had not asked yet."),),
    },
)


def early_world(kill: Point | None) -> World:
    world = new_world(EARLY)
    world.channel = AnsweringChannel(world, None)
    run_process(world, EARLY, kill)
    finish(world, EARLY, 1)
    return world


def test_a_yes_typed_before_the_question_runs_nothing_whatever_is_killed() -> None:
    probe = new_world(EARLY)
    count = run_process(probe, EARLY).calls
    tried = 0
    for point in [None, *points(count)]:
        world = early_world(point)
        events = ended(world).events
        noted = any(name == "note" for name, _ in world.starts)
        assert world.made.launched == [], point
        assert of(events, "approval_asked", "approval_answered") == [], point
        answers = [e.payload.get("harness") for e in of(events, "tool_result")]
        assert "superseded" in answers or not noted, (point, answers)
        assert chat_wrong(world, 1 + noted) == [], point
        tried += 1
    assert tried > 20


def test_a_yes_stamped_as_the_question_closes_sets_it_aside() -> None:
    scenario = with_replies(launch(), "yes")
    world = world_for(scenario, None)
    run_process(world, scenario)
    # The clock has not reached the end, but the yes says it was sent then.
    accept(world, stamped("yes", expires_at(world)))
    finish(world, scenario, 1)
    events = ended(world).events
    assert world.made.launched == []
    assert of(events, "approval_answered") == []
    (closed,) = of(events, "approval_superseded")
    assert closed.payload["by"] == "message"
    assert chat_wrong(world, 2) == []


@pytest.mark.parametrize("said", ["yes.", "ok", "Yes!", "y"])
def test_an_answer_that_is_not_exactly_yes_or_no_sets_the_question_aside(
    said: str,
) -> None:
    scenario = with_replies(launch(), said)
    world = world_for(scenario, said)
    finish(world, scenario)
    events = ended(world).events
    assert world.made.launched == []
    assert of(events, "approval_answered") == []
    assert [e.payload.get("harness") for e in of(events, "tool_result")] == [
        "superseded"
    ]
    assert chat_wrong(world, 2) == []


def late_world(kill: Point | None) -> World:
    """A question past its end, with a yes received just before the end."""
    scenario = with_replies(launch(), "yes")
    world = world_for(scenario, None)
    run_process(world, scenario)
    until = datetime.fromisoformat(expires_at(world))
    accept(world, stamped("yes", utc_text(until - timedelta(milliseconds=1))))
    later(world)
    run_process(world, scenario, kill)
    finish(world, scenario, 2)
    return world


def test_a_question_past_its_end_expires_though_a_yes_came_just_before() -> None:
    scenario = with_replies(launch(), "yes")
    probe = world_for(scenario, None)
    run_process(probe, scenario)
    later(probe)
    count = run_process(probe, scenario).calls
    tried = 0
    for point in [None, *points(count)]:
        world = late_world(point)
        events = ended(world).events
        assert world.made.launched == [], point
        assert of(events, "approval_answered") == [], point
        assert len(of(events, "approval_expired")) == 1, point
        assert chat_wrong(world, 2) == [], point
        tried += 1
    assert tried > 10
