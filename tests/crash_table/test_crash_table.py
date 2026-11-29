"""The crash table: a kill just before and just after every write of each scenario.

The default run plays each scenario with no kill, checks it, and checks
that its writes reach every cell on a tool call's path, both sides. Under
`sim`, each write of each calm run is killed in turn on each side, a new
process carries on until the world is quiet, and the checker reads what
is left. Under `crash`, each process after such a kill is killed again at
each of its writes. `--part i/n` keeps the cells whose place is i modulo n.
"""

from collections.abc import Iterator, Sequence

import pytest

from lamplighter.ports import ActionClass
from tests.crash_points import ALL_CLASSES, PATH_POINTS
from tests.crash_table.scenarios import NO_TOOL_YET, SCENARIOS
from tests.crash_table.world import (
    ClassScenario,
    FolderWorld,
    is_quiet,
    played,
    remove,
)
from tests.faults.hook import Passed, Point
from tests.invariants import Expected, problems

type Cell = tuple[str, ActionClass | None]

SIDES = ("before", "after")
NAMES = [scenario.name for scenario in SCENARIOS]


def cells_of(passed: Sequence[Passed], action_class: ActionClass) -> list[list[Cell]]:
    """Give the cells each write reaches.

    A point from the reply that names the call to the result that answers
    it is on the call's path, and its cell carries the class. Any
    other point is a cell of its own, with no class.
    """
    found: list[list[Cell]] = []
    on_path = answered = False
    for write in passed:
        # A scenario's first reply names its one call, and its later
        # replies name none.
        if "log.append:model_response" in write.points and not answered:
            on_path = True
        found.append(
            [
                (point, action_class if on_path and point in PATH_POINTS else None)
                for point in write.points
            ]
        )
        if "log.append:tool_result" in write.points:
            on_path, answered = False, True
    return found


def wrong_in(world: FolderWorld) -> list[str]:
    """Give each rule the world breaks, and say if it never went quiet."""
    quiet = [] if is_quiet(world) else ["went_quiet: work was left undone"]
    return quiet + problems(world.saved(), world.seen(), Expected())


_CALM: dict[str, FolderWorld] = {}


@pytest.fixture(scope="module", autouse=True)
def _remove_calm_worlds() -> Iterator[None]:
    yield
    for world in _CALM.values():
        remove(world)
    _CALM.clear()


def calm(scenario: ClassScenario) -> FolderWorld:
    """Give the scenario's run with no kill, played once per test process."""
    if scenario.name not in _CALM:
        _CALM[scenario.name] = played(scenario)
    return _CALM[scenario.name]


def every_cell() -> list[Cell]:
    """Give every cell the calm runs reach, in one fixed order."""
    found = {
        cell
        for scenario in SCENARIOS
        for cells in cells_of(calm(scenario).passed, scenario.action_class)
        for cell in cells
    }
    return sorted(found, key=lambda cell: (cell[0], cell[1] or ""))


def in_part(part: str, cell: Cell) -> bool:
    """Say whether the cell is in the part `i/n` of the table."""
    place, _, count = part.partition("/")
    if not 0 <= int(place) < int(count):
        raise pytest.UsageError(f"--part {part} names no part: i must be 0 to n - 1")
    return every_cell().index(cell) % int(count) == int(place)


def kills_of(scenario: ClassScenario, part: str) -> list[Point]:
    """Give each point to kill the scenario at, in the part asked for."""
    cells = cells_of(calm(scenario).passed, scenario.action_class)
    return [
        (write.number, side)
        for write, reached in zip(calm(scenario).passed, cells, strict=True)
        if in_part(part, reached[0])
        for side in SIDES
    ]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_with_no_kill_each_scenario_ends_clean(scenario: ClassScenario) -> None:
    world = calm(scenario)
    assert wrong_in(world) == []
    changes = {name for name, _ in world.made.changed}
    if scenario.variant == "asked, no answer" or scenario.action_class == "read":
        assert changes == set()
    else:
        assert changes == {scenario.tool}


def test_every_class_has_a_scenario_but_those_with_no_tool_yet() -> None:
    classes = {scenario.action_class for scenario in SCENARIOS}
    assert classes == ALL_CLASSES - NO_TOOL_YET


def test_every_cell_on_a_calls_path_is_reached_by_some_scenario() -> None:
    classes = ALL_CLASSES - NO_TOOL_YET
    expected = {
        (point, action_class)
        for point, reaching in PATH_POINTS.items()
        for action_class in reaching & classes
    }
    assert sorted(expected - set(every_cell())) == []


def _killed(scenario: ClassScenario, kills: Sequence[Point]) -> list[str]:
    world = played(scenario, kills)
    try:
        return [f"{scenario.name} {kills}: {line}" for line in wrong_in(world)]
    finally:
        remove(world)


@pytest.mark.sim
@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_a_kill_at_any_write_keeps_every_rule(
    scenario: ClassScenario, request: pytest.FixtureRequest
) -> None:
    part = str(request.config.getoption("--part"))
    wrong = [
        line
        for point in kills_of(scenario, part)
        for line in _killed(scenario, [point])
    ]
    assert wrong == []


@pytest.mark.crash
@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_a_second_kill_in_the_recovery_keeps_every_rule(
    scenario: ClassScenario, request: pytest.FixtureRequest
) -> None:
    part = str(request.config.getoption("--part"))
    wrong: list[str] = []
    for first in kills_of(scenario, part):
        once = played(scenario, [first])
        later = [write.number for write in once.passed if write.number > first[0]]
        remove(once)
        for number in later:
            for side in SIDES:
                wrong += _killed(scenario, [first, (number, side)])
    assert wrong == []
