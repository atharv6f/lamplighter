"""The same seed gives the same run in two processes with different hash seeds.

Each seed's stretch and drawn plan run in two new processes, one with
`PYTHONHASHSEED` 1 and one with 2. Two processes catch an order that
follows the hashing of text, which one process playing a seed twice
cannot. The default run checks seeds 0 to 2, and the nightly run the
seeds given by `--seeds`.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.sim.digest import first_difference
from tests.sim.made_up_stretches import new_root

# The seeds the default run checks, as one process each would take a
# minute or two.
DEFAULT_SEEDS = (0, 1, 2)
# Where `tests` is a package, for the new processes.
ROOT = Path(__file__).resolve().parents[2]


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    # One test for each seed, so a run spread over workers spreads them.
    # `--seed` checks one seed again.
    if "drawn_seed" not in metafunc.fixturenames:
        return
    config = metafunc.config
    one = config.getoption("--seed")
    if one is not None:
        seeds = range(int(one), int(one) + 1)
    else:
        start, end = str(config.getoption("--seeds")).split(":")
        seeds = range(int(start), int(end))
    metafunc.parametrize("drawn_seed", seeds)


@pytest.mark.parametrize("seed", DEFAULT_SEEDS)
def test_a_seed_gives_the_same_run_whatever_the_hash_seed(
    seed: int, tmp_path: Path
) -> None:
    _same_in_two_processes(seed, tmp_path)


@pytest.mark.sim
def test_a_drawn_seed_gives_the_same_run_whatever_the_hash_seed(
    drawn_seed: int, tmp_path: Path
) -> None:
    _same_in_two_processes(drawn_seed, tmp_path)


def _same_in_two_processes(seed: int, folder: Path) -> None:
    # One after the other, in the same folder, as its path is hashed into
    # the requests' events: two folders would give two digests.
    base = new_root()
    try:
        digests = [_digest(seed, base / "run", folder, h) for h in ("1", "2")]
    finally:
        shutil.rmtree(base)
    if digests[0] != digests[1]:
        # Split only at the line ends written, as a text may hold others.
        one, other = ((folder / f"{h}.txt").read_text().split("\n") for h in "12")
        pytest.fail(f"seed {seed}: {first_difference(one, other)}")


def _digest(seed: int, root: Path, folder: Path, hash_seed: str) -> str:
    # The run's lines go to a file named for its hash seed, for a failure.
    lines = folder / f"{hash_seed}.txt"
    run = subprocess.run(
        [sys.executable, "-m", "tests.sim.digest", str(seed), str(root), str(lines)],
        cwd=ROOT,
        env={**os.environ, "PYTHONHASHSEED": hash_seed},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()
