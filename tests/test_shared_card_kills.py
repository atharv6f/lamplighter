"""Two launches on one card, with a kill at every port call of every process."""

import dataclasses

import pytest

from tests.approval_kit import (
    PROCESSES,
    Answer,
    Kill,
    chat_wrong,
    later,
    launch,
    of,
    world_for,
)
from tests.kill_kit import Scenario, World, call, ended, points, run_process
from tests.kill_scenarios import calls, text


def _two_launches() -> Scenario:
    both = calls(call("c1", "launch", what="rocket"), call("c2", "launch", what="kite"))
    one = launch()
    script = {**one.script, "Launch the rocket.": (both, text("Launched, or not."))}
    return dataclasses.replace(one, name="two launches on one card", script=script)


def _played(answer: Answer, kill: Kill | None = None) -> tuple[World, list[int]]:
    scenario = _two_launches()
    world = world_for(scenario, answer)
    counts: list[int] = []
    for number in range(1, PROCESSES + 1):
        if answer is None and number > 1:
            later(world)
        at = kill[1] if kill is not None and kill[0] == number else None
        counts.append(run_process(world, scenario, at).calls)
    return world, counts


def _wrong(world: World, answer: Answer) -> list[str]:
    wrong = chat_wrong(world, 2 if answer == "hello" else 1)
    events = ended(world).events
    if len(of(events, "approval_asked")) != 1:
        wrong.append("not one question")
    if len(of(events, "tool_result")) != 2:
        wrong.append("not one result for each call")
    launched = world.made.launched
    if len(set(launched)) != len(launched):
        wrong.append(f"launched {launched}")
    if answer != "yes" and launched:
        wrong.append(f"launched {launched} with no yes")
    return wrong


@pytest.mark.parametrize("answer", ["yes", "no", None, "hello"])
def test_a_kill_anywhere_closes_the_card_once_and_runs_each_change_at_most_once(
    answer: Answer,
) -> None:
    whole, counts = _played(answer)
    assert _wrong(whole, answer) == []
    assert len(whole.made.launched) == (2 if answer == "yes" else 0)
    wrong: list[str] = []
    for number, count in enumerate(counts, start=1):
        for point in points(count):
            world, _ = _played(answer, (number, point))
            wrong += [f"{number} {point}: {each}" for each in _wrong(world, answer)]
    assert wrong == []
