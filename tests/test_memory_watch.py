"""The memory watch keeps the peaks, paces its reads, and counts the reads that fail."""

import asyncio
import os
import socket
import subprocess
import sys

import pytest

from lamplighter.app.memory_watch import (
    Gone,
    MemoryPeaks,
    MemoryWatch,
    child_pids,
    free_memory_percent,
    pressure_level,
    process_footprint,
    server_footprint,
    tree_footprint,
)
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock

GB = 1_000_000_000


class Readings:
    """Gives the values of a list in turn, and the last one after that."""

    def __init__(self, *values: int | None) -> None:
        self.values = list(values)
        self.asked = 0

    def __call__(self) -> int | None:
        self.asked += 1
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def test_the_peaks_are_kept_and_a_failed_read_is_counted() -> None:
    clock = FakeClock()
    footprint = Readings(20 * GB, 23 * GB, None, 21 * GB)
    pressure = Readings(1, 2, 4, 1)
    watch = MemoryWatch(footprint, pressure, clock)
    for gap in (0.0, 1.0, 1.5, 1.0):
        clock.seconds += gap
        watch.read_once()
    # The third read lost the footprint, so its pressure is not kept either.
    assert watch.peaks() == MemoryPeaks(
        footprint_bytes=23 * GB,
        pressure_level=2,
        reads=4,
        unread=1,
        longest_gap_ms=1_500,
    )


def test_nothing_read_gives_zero_peaks() -> None:
    watch = MemoryWatch(Readings(None), Readings(1), FakeClock())
    assert watch.peaks() == MemoryPeaks(0, 0, 0, 0, 0)


class YieldingClock(FakeClock):
    """A fake clock whose sleep also lets other tasks run, as a real one does."""

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(0)


def test_the_watch_reads_once_a_second_until_cancelled() -> None:
    clock = YieldingClock()
    footprint = Readings(GB)

    class SlowPressure(Readings):
        def __call__(self) -> int | None:
            # Each read takes 0.3 seconds, so the watch waits only 0.7 more.
            clock.seconds += 0.3
            return super().__call__()

    watch = MemoryWatch(footprint, SlowPressure(1), clock)

    async def run_for_a_while() -> None:
        task = asyncio.create_task(watch.watch())
        for _ in range(20):
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run_for_a_while())
    assert footprint.asked >= 3
    assert clock.slept[:3] == pytest.approx([0.7, 0.7, 0.7])
    assert watch.peaks().longest_gap_ms == 1_000


# A made-up server: 10 listens, and runs its model in 11, which has a
# helper 12 of its own.
TREE = {10: [11], 11: [12], 12: []}
SIZES: dict[int, int | Gone | None] = {10: 4 * GB, 11: 30 * GB, 12: GB}


def test_the_server_and_every_process_under_it_are_added_up() -> None:
    assert tree_footprint(10, SIZES.__getitem__, TREE.__getitem__) == 35 * GB


def test_a_child_that_ended_before_its_read_counts_nothing() -> None:
    sizes: dict[int, int | Gone | None] = {**SIZES, 12: "gone"}
    assert tree_footprint(10, sizes.__getitem__, TREE.__getitem__) == 34 * GB


@pytest.mark.parametrize(
    ("sizes", "tree"),
    [
        ({**SIZES, 10: "gone"}, TREE),
        ({**SIZES, 11: None}, TREE),
        (SIZES, {**TREE, 11: None}),
    ],
    ids=["server_ended", "child_unread", "children_unlisted"],
)
def test_a_tree_with_a_part_unread_gives_no_total(
    sizes: dict[int, int | Gone | None],
    tree: dict[int, list[int] | None],
) -> None:
    assert tree_footprint(10, sizes.__getitem__, tree.__getitem__) is None


@pytest.mark.mac
def test_this_process_s_footprint_and_the_pressure_can_be_read() -> None:
    assert sys.platform == "darwin"
    footprint = process_footprint(os.getpid())
    assert isinstance(footprint, int) and footprint > 1_000_000
    assert pressure_level() in (1, 2, 4)
    free = free_memory_percent()
    assert free is not None and 0 < free <= 100


@pytest.mark.mac
def test_a_child_s_memory_is_in_its_parent_s_tree() -> None:
    assert sys.platform == "darwin"
    holding = 300 * 1_000_000
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            f"import sys; b = bytearray({holding}); print(1, flush=True);"
            " sys.stdin.read()",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert child.stdout is not None and child.stdout.readline() == b"1\n"
        assert child.pid in (child_pids(os.getpid()) or [])
        own = process_footprint(os.getpid())
        tree = tree_footprint(os.getpid(), process_footprint, child_pids)
        assert isinstance(own, int) and tree is not None
        assert tree >= own + holding
    finally:
        child.kill()
        child.wait()
    assert process_footprint(child.pid) == "gone"


@pytest.mark.mac
def test_the_footprint_of_the_server_on_a_port_is_read() -> None:
    assert sys.platform == "darwin"
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        port = listening.getsockname()[1]
        reader = server_footprint(port)
        assert not isinstance(reader, Failure), reader
        footprint = reader()
        assert footprint is not None and footprint > 1_000_000
    nobody = server_footprint(port)
    assert isinstance(nobody, Failure)
    assert f"Nothing listens on 127.0.0.1:{port}." == nobody.message
