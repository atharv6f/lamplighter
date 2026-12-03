"""A launch that asks for your yes, answered four ways, with a kill at every port call.

The answers are yes, no, nothing (the question closes) and a new message.
Each process is killed in turn at each point, and later processes finish
the chat, once also after the question's end. Then, with your answer saved
and the launch not yet run, a stop, new settings or a run with no time left
each end the run with nothing run.
"""

import asyncio
import dataclasses

import pytest

from lamplighter.ports import Failure
from tests.approval_kit import (
    ASKED,
    Answer,
    calls_per_process,
    chat_wrong,
    launch,
    of,
    outcome_wrong,
    played,
    world_for,
)
from tests.kill_kit import World, ended, points, run_process
from tests.run_history import stop

ANSWERS: list[Answer] = ["yes", "no", None, "hello"]
NAMES = ["yes", "no", "nothing", "a new message"]
ENDS = {"yes": ["done"], "no": ["done"], None: ["done"], "hello": ["done"]}


def messages(answer: Answer) -> int:
    # Only a message that is not an answer reaches the log as one.
    return 2 if answer == "hello" else 1


def wrong_in(world: World, answer: Answer) -> list[str]:
    return chat_wrong(world, messages(answer)) + outcome_wrong(world, answer)


@pytest.mark.parametrize("answer", ANSWERS, ids=NAMES)
def test_with_no_kill_the_chat_ends_as_its_answer_says(answer: Answer) -> None:
    world = played(answer)
    assert wrong_in(world, answer) == []
    assert ended(world).run_ends == ENDS[answer]
    assert len(world.made.launched) == (1 if answer == "yes" else 0)


@pytest.mark.parametrize("answer", ANSWERS, ids=NAMES)
def test_a_kill_at_any_port_call_of_any_process_keeps_every_rule(
    answer: Answer,
) -> None:
    counts = calls_per_process(answer)
    # The question is asked in the first process and answered in the second.
    assert counts[0] > 10 and counts[1] > 10
    wrong: list[str] = []
    tried = 0
    for number, count in enumerate(counts, start=1):
        for point in points(count):
            world = played(answer, (number, point))
            wrong += [f"{number} {point}: {w}" for w in wrong_in(world, answer)]
            tried += 1
    assert wrong == []
    assert tried > 40


def test_a_kill_in_a_set_aside_then_a_late_start_keeps_one_ending() -> None:
    # Process 2 takes your message in. Each later process starts after the
    # question's end, so a kill between the set-aside notice and its batch
    # leaves a pass that would expire the question.
    counts = calls_per_process("hello")
    wrong: list[str] = []
    endings: set[str] = set()
    for point in points(counts[1]):
        world = played("hello", (2, point), late_from=3)
        events = ended(world).events
        answers = [e.payload.get("harness") for e in of(events, "tool_result")]
        found = chat_wrong(world, messages("hello"))
        found += [] if len(answers) == 1 else [f"the call was answered {answers}"]
        found += [f"launched {len(world.made.launched)}"] if world.made.launched else []
        wrong += [f"{point}: {w}" for w in found]
        endings.update(str(answer) for answer in answers)
    assert wrong == []
    # Both endings are reached, so the kills cross the set-aside notice.
    assert endings == {"superseded", "expired"}


def answered_and_not_run(answer: str) -> World:
    """Give a world killed just after your answer was saved, with the launch not run."""
    counts = calls_per_process(answer)
    for point in points(counts[1]):
        world = world_for(launch(), answer)
        run_process(world, launch())
        run_process(world, launch(), point)
        events = ended(world).events
        if of(events, "approval_answered") and not of(events, "tool_result"):
            return world
    raise AssertionError("no kill lands between the answer and the launch")


# What comes after the answer: a stop that arrives, or the spec of every
# later process, and how the run then ends.
AFTER = {
    "a stop": (stop("s1"), ASKED, "cancelled"),
    "new settings": (None, dataclasses.replace(ASKED, config_id="d" * 64), "failed"),
    "no time left": (None, dataclasses.replace(ASKED, max_seconds=0), "limit"),
}


@pytest.mark.parametrize("after", AFTER)
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_after_your_answer_a_stop_new_settings_or_no_time_left_runs_nothing(
    answer: str, after: str
) -> None:
    arrives, spec_after, end = AFTER[after]
    world = answered_and_not_run(answer)
    if arrives is not None:
        accepted = asyncio.run(world.stores.inbox.accept(arrives))
        assert not isinstance(accepted, Failure), accepted
    scenario = dataclasses.replace(launch(), spec_after=spec_after)
    run_process(world, scenario)
    run_process(world, scenario)
    events = ended(world).events
    assert world.made.launched == []
    assert ended(world).run_ends == [end]
    assert [e.payload.get("harness") for e in of(events, "tool_result")] == ["not_run"]
    # Closed once, by the answer: the run's end adds no closing of its own.
    assert of(events, "approval_superseded") == []
    assert chat_wrong(world, 1) == []
