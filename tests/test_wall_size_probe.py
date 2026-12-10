"""Probe, not for merging: which counts of frozen files the wall starts with."""

import time

import pytest

from lamplighter.ports import FrozenPath
from scripts.measure.coding_wall_rules import made_folders, shell

pytestmark = pytest.mark.sandbox


def test_probe_sizes() -> None:
    seen = []
    for count in (1_000, 2_000, 4_000, 6_000, 8_000, 10_000, 15_000, 20_000):
        with made_folders(f"probe-{count}") as folders:
            tests = folders.work / "tests"
            tests.mkdir()
            frozen = (FrozenPath("kept", str(tests)),) + tuple(
                FrozenPath("file", str(tests / f"test_{n:05d}.py")) for n in range(count)
            )
            wall = folders.wall(frozen)
            started = time.monotonic()
            said = shell(wall, folders, "true")
            took = time.monotonic() - started
            seen.append(f"{count}: {said!r} in {took:.2f}s")
    raise AssertionError(" | ".join(seen))
