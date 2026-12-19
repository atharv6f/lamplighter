"""The fold and catch-up measurement, run here on a store the service table left."""

import shutil
from pathlib import Path

import pytest

from scripts.measure.fold_numbers import measure
from tests.service_table.scenarios import TIGHTENED
from tests.service_table.world import played, remove


@pytest.fixture
def left_store(tmp_path: Path) -> Path:
    """Give a store a service left, after a chat with a helper."""
    world = played(TIGHTENED)
    try:
        shutil.copytree(world.store, tmp_path / "store")
    finally:
        remove(world)
    return tmp_path / "store"


def test_on_a_store_the_service_left_both_are_timed(
    left_store: Path, short_tmp: Path
) -> None:
    before = sorted(path.name for path in left_store.iterdir())
    numbers = measure(left_store, short_tmp)
    # The times depend on this machine's load; only the Mac's are judged.
    assert numbers.problems == [], numbers.lines
    said = "\n".join(numbers.lines)
    assert "Folding the longest session (" in said
    assert "of 5 calls." in said
    assert "caught up in" in said
    # The service table's store is far smaller than the watch's reach back.
    assert "The store holds fewer than 10000 events: all were caught up." in said
    # The store copied from is left as it was.
    assert sorted(path.name for path in left_store.iterdir()) == before
