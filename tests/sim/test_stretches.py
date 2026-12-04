"""The drawn stretches of many seeds, and the saved plans every run plays again."""

from pathlib import Path

import pytest

from tests.sim.found import FOUND
from tests.sim.seeds import saved_failures, seed_failure


def _seeds(config: pytest.Config) -> range:
    # `--seed` plays one seed again, as a failure's report says to.
    one = config.getoption("--seed")
    if one is not None:
        return range(int(one), int(one) + 1)
    start, end = str(config.getoption("--seeds")).split(":")
    return range(int(start), int(end))


def test_the_saved_plans_break_no_rule(request: pytest.FixtureRequest) -> None:
    plan = request.config.getoption("--plan")
    paths = [Path(str(plan))] if plan is not None else list(FOUND.glob("*.json"))
    assert saved_failures(paths) == []


@pytest.mark.sim
def test_the_drawn_stretches_break_no_rule(request: pytest.FixtureRequest) -> None:
    # Each failing seed's report holds its shrunk plan and the commands that
    # play it again, so every seed runs before the test fails.
    reports = [seed_failure(seed) for seed in _seeds(request.config)]
    failed = [report for report in reports if report is not None]
    assert not failed, "\n\n".join(failed)
