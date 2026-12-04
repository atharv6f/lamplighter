"""A run split over machines with `--split`: every test is in exactly one part."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import in_split

ROOT = Path(__file__).resolve().parent.parent
MADE_UP = [f"tests/test_made_up.py::test_a_case[{n}]" for n in range(200)]


@pytest.mark.parametrize("count", [1, 2, 4, 7])
def test_each_test_is_in_exactly_one_part(count: int) -> None:
    for test_id in MADE_UP:
        parts = [i for i in range(count) if in_split(f"{i}/{count}", test_id)]
        assert len(parts) == 1, test_id


def test_no_part_of_four_is_left_with_few_tests() -> None:
    sizes = [sum(in_split(f"{i}/4", test_id) for test_id in MADE_UP) for i in range(4)]
    assert min(sizes) >= 35


@pytest.mark.parametrize("split", ["4/4", "5/4", "0/0", "-1/4", "1", "a/b", "1/"])
def test_a_split_that_names_no_part_is_refused(split: str) -> None:
    with pytest.raises(pytest.UsageError, match="names no part"):
        in_split(split, MADE_UP[0])


def collected(*options: str, seed: str = "0") -> list[str]:
    """Give the ids pytest collects here in a process of its own, marks left aside."""
    found = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"]
        + ["-o", "addopts=", "-p", "no:cacheprovider", *options],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONHASHSEED": seed},
    )
    assert found.returncode == 0, found.stdout + found.stderr
    return [line for line in found.stdout.splitlines() if "::" in line]


def test_the_parts_of_a_real_file_are_all_of_it_and_share_no_test() -> None:
    file = "tests/test_jobs_needed.py"
    whole = collected(file)
    # Each part in a process with its own hash seed, as on its own machine.
    parts = [collected(file, "--split", f"{i}/3", seed=str(i + 1)) for i in range(3)]
    assert all(parts)
    assert sorted(test_id for part in parts for test_id in part) == sorted(whole)


def test_every_test_has_the_same_id_in_another_process() -> None:
    # A part is chosen by the id. An id that changed from one process to
    # the next, such as one made from a set's order or an object's address,
    # could put its test in no machine's part.
    first = collected(seed="1")
    assert len(first) > 10_000
    assert len(set(first)) == len(first)
    assert collected(seed="987654") == first
