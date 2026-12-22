"""The drawn stretches of many seeds, and the saved plans every run plays again."""

from pathlib import Path

import pytest

from tests.sim.found import FOUND
from tests.sim.seeds import saved_failures, seed_failure


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    # One test for each saved plan and for each seed, so a run spread over
    # workers spreads them: one saved plan alone can take minutes.
    config = metafunc.config
    if "saved" in metafunc.fixturenames:
        # `--plan` plays one file, as a failure's report says to.
        plan = config.getoption("--plan")
        paths = [Path(str(plan))] if plan is not None else sorted(FOUND.glob("*.json"))
        metafunc.parametrize("saved", paths, ids=[path.name for path in paths])
    if "seed" in metafunc.fixturenames:
        # `--seed` plays one seed again, as a failure's report says to.
        one = config.getoption("--seed")
        if one is not None:
            seeds = range(int(one), int(one) + 1)
        else:
            start, end = str(config.getoption("--seeds")).split(":")
            seeds = range(int(start), int(end))
        metafunc.parametrize("seed", seeds)


def test_the_saved_plan_breaks_no_rule(saved: Path) -> None:
    assert saved_failures([saved]) == []


@pytest.mark.sim
def test_the_drawn_stretch_breaks_no_rule(seed: int) -> None:
    # The report holds the shrunk plan and the commands that play it again.
    report = seed_failure(seed)
    assert report is None, report
