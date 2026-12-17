"""Running a repository's tests behind a wall, with a recorder of the lines they ran."""

from lamplighter.adapters.test_runner.runner import (
    RECORDER,
    SCRATCH_PREFIX,
    TestsWalls,
    WallTestRunner,
)

__all__ = ["RECORDER", "SCRATCH_PREFIX", "TestsWalls", "WallTestRunner"]
