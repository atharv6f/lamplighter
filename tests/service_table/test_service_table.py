"""The crash table on the running service: a kill before and after every write.

Each scenario of the chat path's table runs here on the whole service,
over Telegram: your message waits on Telegram, the service takes it, runs
the tool call, asks for your yes when the policy says so, and shows its
reply, and the world stops it politely once all is done. The default run
plays each scenario with no kill, checks it, and checks that its writes
reach every cell on a tool call's path. Under `sim`, each write of each
calm run is killed in turn on each side, a new process starts 11 minutes
later and carries on, and the checker reads what is left. Under `crash`,
each process after such a kill is killed again at each of its writes.
`--part i/n` keeps the cells whose place is i modulo n.
"""

from collections.abc import Iterator, Sequence

import pytest

from tests.crash_points import PATH_POINTS
from tests.crash_table.cells import SIDES, Cell, cells_of, in_order, in_part
from tests.crash_table.scenarios import SCENARIOS
from tests.crash_table.world import ClassScenario
from tests.faults.hook import Point
from tests.invariants import Expected, problems
from tests.service_table.world import ServiceWorld, is_done, played, remove

NAMES = [scenario.name for scenario in SCENARIOS]


def wrong_in(world: ServiceWorld) -> list[str]:
    """Give each rule the world breaks, and say if work was left undone."""
    done = [] if is_done(world) else ["went_quiet: work was left undone"]
    return done + problems(world.saved(), world.seen(), Expected())


_CALM: dict[str, ServiceWorld] = {}


@pytest.fixture(scope="module", autouse=True)
def _remove_calm_worlds() -> Iterator[None]:
    yield
    for world in _CALM.values():
        remove(world)
    _CALM.clear()


def calm(scenario: ClassScenario) -> ServiceWorld:
    """Give the scenario's run with no kill, played once per test process."""
    if scenario.name not in _CALM:
        _CALM[scenario.name] = played(scenario)
    return _CALM[scenario.name]


def every_cell() -> list[Cell]:
    """Give every cell the calm runs reach, in one fixed order."""
    return in_order(
        {
            cell
            for scenario in SCENARIOS
            for found in cells_of(calm(scenario).passed, scenario.action_class)
            for cell in found
        }
    )


def kills_of(scenario: ClassScenario, part: str) -> list[Point]:
    """Give each point to kill the scenario at, in the part asked for."""
    passed = calm(scenario).passed
    table = every_cell()
    return [
        (write.number, side)
        for write, reached in zip(
            passed, cells_of(passed, scenario.action_class), strict=True
        )
        if in_part(part, reached[0], table)
        for side in SIDES
    ]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=NAMES)
def test_with_no_kill_each_scenario_ends_clean(scenario: ClassScenario) -> None:
    world = calm(scenario)
    assert wrong_in(world) == []
    assert world.processes == 1
    changes = {name for name, _ in world.made.changed}
    unanswered = ("asked, no answer", "asked, late yes")
    if scenario.variant in unanswered or scenario.action_class == "read":
        assert changes == set()
    else:
        assert changes == {scenario.tool}


def test_every_cell_on_a_calls_path_is_reached_by_some_scenario() -> None:
    expected = {
        (point, action_class)
        for point, reaching in PATH_POINTS.items()
        for action_class in reaching
    }
    assert sorted(expected - set(every_cell())) == []


def test_the_service_takes_telegram_s_updates_at_writes_of_its_own() -> None:
    # A kill between the poll that gives an update and its ack is what a
    # message lost or saved twice would come from, so both must be points.
    reached = {cell[0] for cell in every_cell()}
    assert {"channel.receive", "channel.ack", "conversations.set_current"} <= reached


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
