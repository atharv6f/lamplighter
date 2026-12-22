"""The owner link's measurement, run here on a store the service table left."""

import re
import shutil
from pathlib import Path

import pytest

from scripts.measure.owner_link_numbers import measure, slowest_tenth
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


def test_on_a_store_the_service_left_every_answer_is_the_link_s(
    left_store: Path, short_tmp: Path
) -> None:
    before = sorted(path.name for path in left_store.iterdir())
    numbers = measure(left_store, short_tmp)
    # The times depend on this machine's load; only the Mac's are judged.
    assert numbers.problems == [], numbers.lines
    said = "\n".join(numbers.lines)
    assert "Line of 1048576 bytes: answered. One byte more: refused." in said
    assert "Every act of the contract (" in said
    assert "No saved file changed" in said
    assert "The service does not answer" in said
    # A search reads the saved messages, and a word in none of them finds none.
    held = re.search(r"The copy holds (\d+) messages and replies.", said)
    assert held is not None and int(held[1]) > 0
    assert "search.find through the reader for 'the', " in said
    assert "search.find through the reader for 'zqxjvkwph', 0 hits:" in said
    # The store copied from is left as it was.
    assert sorted(path.name for path in left_store.iterdir()) == before


def test_nine_in_ten_are_faster_than_the_slowest_tenth() -> None:
    assert slowest_tenth([float(n) for n in range(1, 101)]) == 91.0
