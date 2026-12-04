"""The folder each simulated stretch keeps its store in."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.sim.made_up_stretches import new_root


@pytest.fixture
def root() -> Iterator[Path]:
    """Give an empty folder for a stretch's store."""
    folder = new_root()
    yield folder
    shutil.rmtree(folder)
