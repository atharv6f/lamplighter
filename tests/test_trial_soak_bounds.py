"""The soak's bounds on memory, open files, the log and the store."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.trial.soak_bounds import (
    GIB,
    MIB,
    Judged,
    judged_line,
    log_files,
    memory,
    open_files,
    settled,
    store,
)
from scripts.trial.soak_samples import Sample, Sizes

BEGAN = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
# The last process's first sample, 48 hours in, after the last kill.
STARTED = BEGAN + timedelta(hours=48)
SIZES = Sizes(1_000_000, 4096, 0, 0)
FIRST = 300 * MIB


def _sample(
    minutes: float,
    pid: int | None = 2,
    footprint: int | None = FIRST,
    files: int | None = 40,
    sizes: Sizes = SIZES,
) -> Sample:
    at = STARTED + timedelta(minutes=minutes)
    return Sample(at, pid, footprint, 51200, files, sizes, False)


def _growing(a_day: int, files_at_end: int = 40) -> list[Sample]:
    # A sample every 45 minutes for 24 hours, the footprint growing by a
    # whole 32nd of `a_day` each time. 45 minutes is a 32nd of a day, which
    # a float holds exactly, so the fitted slope is exact.
    samples = [_sample(n * 45, footprint=FIRST + a_day * n // 32) for n in range(33)]
    samples[-1] = _sample(1440, footprint=samples[-1].footprint, files=files_at_end)
    return samples


def test_the_settled_samples_are_the_last_pid_s_from_an_hour_in() -> None:
    old = _sample(-120, pid=1)
    first, early, settling, gone = (
        _sample(0),
        _sample(50),
        _sample(60),
        _sample(70, None),
    )
    assert settled([old, first, early, settling, gone]) == [settling]
    assert settled([gone]) == []
    assert settled([]) == []


def test_memory_growing_32_mib_a_day_passes_and_more_fails() -> None:
    assert memory(_growing(32 * MIB)) == Judged("memory", 32 * MIB, 32 * MIB, True)
    grown = memory(_growing(32 * MIB + 32))
    assert grown == Judged("memory", 32 * MIB + 32, 32 * MIB, False)


def test_memory_is_judged_from_an_hour_in() -> None:
    # A process that grows fast while it settles, then not at all.
    settling = [_sample(n * 10, footprint=FIRST - (6 - n) * 50 * MIB) for n in range(6)]
    flat = [_sample(60 + n * 10) for n in range(139)]
    assert memory([*settling, *flat]) == Judged("memory", 0.0, 32 * MIB, True)


def test_memory_of_a_process_killed_before_is_left_out() -> None:
    # The process before grew by 1 GiB a day and lived past an hour; the
    # last one is flat.
    before = [
        Sample(BEGAN + timedelta(hours=n), 1, FIRST + n * GIB // 24, 1, 1, SIZES, False)
        for n in range(48)
    ]
    assert memory([*before, *_growing(0)]).value == 0.0


def test_memory_of_a_short_last_process_is_not_measured() -> None:
    # launchd started a new process 2 hours before the end: its slope over
    # an hour would be noise.
    restarted = [*_growing(0), *[_sample(1500 + n * 10, pid=3) for n in range(13)]]
    assert memory(restarted) == Judged(
        "memory", None, 32 * MIB, False, "footprints were read over only 1.0 hours"
    )
    # Two samples at one time, as after a clock set back, measure nothing.
    twice = [_sample(70), _sample(70, footprint=FIRST + GIB)]
    assert not memory(twice).passed and memory(twice).value is None


def test_memory_with_footprints_unread_fails_and_says_why() -> None:
    unread = [_sample(n * 10, footprint=None) for n in range(145)]
    assert memory(unread) == Judged(
        "memory", None, 32 * MIB, False, "footprints were not read an hour in"
    )
    assert memory([]).why == "footprints were not read an hour in"


def test_open_files_at_most_5_more_than_an_hour_in_pass() -> None:
    assert open_files(_growing(0, files_at_end=45)) == Judged("open files", 5, 5, True)
    assert open_files(_growing(0, files_at_end=46)) == Judged("open files", 6, 5, False)


def test_open_files_are_counted_from_an_hour_in_and_unread_ones_skipped() -> None:
    samples = [
        _sample(0, files=10),
        _sample(30, files=11),
        _sample(60, files=None),
        _sample(70, files=40),
        _sample(80, files=None),
        _sample(800, files=50),
        _sample(900, files=45),
    ]
    assert open_files(samples).value == 5
    # The count at exactly an hour in is the first one judged.
    exact = [_sample(0, files=10), _sample(60, files=30), _sample(900, files=33)]
    assert open_files(exact).value == 3


def test_open_files_need_the_last_count_and_12_hours() -> None:
    unread_last = [_sample(0), _sample(60), _sample(900, files=None)]
    assert open_files(unread_last) == Judged(
        "open files", None, 5, False, "the last count was not read"
    )
    short = [_sample(0), _sample(60), _sample(120)]
    assert open_files(short) == Judged(
        "open files", None, 5, False, "counts were read over only 1.0 hours"
    )
    assert open_files([]).why == "the last count was not read"


def _logs(folder: Path, sizes: list[int], out: int | None = 100) -> Path:
    folder.mkdir()
    names = ["service.log"] + [f"service.log.{n}" for n in range(1, len(sizes))]
    for name, size in zip(names, sizes, strict=True):
        (folder / name).write_bytes(b"x" * size)
    if out is not None:
        (folder / "service.out.log").write_bytes(b"x" * out)
    return folder


def test_the_log_rotated_as_it_should_passes(tmp_path: Path) -> None:
    logs = _logs(tmp_path / "logs", [10, 5 * MIB, 5 * MIB, 5 * MIB], out=MIB)
    # Files beside it that are not the log's are not counted.
    (logs / "service.log.lock").write_bytes(b"x" * 6 * MIB)
    (logs / "service.log~").write_bytes(b"x")
    (logs / "service.log.9").symlink_to(logs / "gone")
    assert log_files(logs) == [
        Judged("log files", 4, 4, True),
        Judged("largest log file", 5 * MIB, 5 * MIB, True),
        Judged("out file", MIB, MIB, True),
    ]


def test_a_log_not_rotated_fails(tmp_path: Path) -> None:
    logs = _logs(tmp_path / "logs", [5 * MIB + 1, 10, 10, 10, 10], out=MIB + 1)
    assert [judged.passed for judged in log_files(logs)] == [False, False, False]
    assert log_files(logs)[0].value == 5


def test_an_old_file_too_large_fails(tmp_path: Path) -> None:
    logs = _logs(tmp_path / "logs", [10, 10, 5 * MIB + 1])
    assert log_files(logs)[1] == Judged("largest log file", 5 * MIB + 1, 5 * MIB, False)


def test_no_out_file_is_an_empty_one(tmp_path: Path) -> None:
    logs = _logs(tmp_path / "logs", [10], out=None)
    assert log_files(logs)[2] == Judged("out file", 0, MIB, True)


def test_a_folder_without_the_log_is_not_measured(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    why = f"no service.log in {logs}"
    assert log_files(logs) == [
        Judged("log files", None, 4, False, why),
        Judged("largest log file", None, 5 * MIB, False, why),
        Judged("out file", 0, MIB, True),
    ]
    logs.mkdir()
    (logs / "service.log.1").write_bytes(b"x")
    assert log_files(logs)[0].why == why


def test_the_store_s_growth_for_a_year_is_under_10_gib() -> None:
    # 82 MiB over 3 days is about 9.75 GiB a year; 85 MiB is over 10.
    under = Sizes(1_000_000 + 80 * MIB, 4096 + MIB, MIB, 0)
    over = Sizes(1_000_000 + 83 * MIB, 4096 + MIB, MIB, 0)
    judged = store([_sample(0), _sample(4320, sizes=under)])
    assert judged.passed and judged.value == 82 * MIB * 365 / 3
    assert not store([_sample(0), _sample(4320, sizes=over)]).passed


def test_the_log_folder_is_not_the_store_s() -> None:
    grown_logs = Sizes(1_000_000, 4096, 0, 50 * GIB)
    assert store([_sample(0), _sample(4320, sizes=grown_logs)]).value == 0


def test_a_store_with_no_database_or_no_samples_fails() -> None:
    gone = Sizes(None, 0, 0, 0)
    assert store([_sample(0, sizes=gone), _sample(10)]) == Judged(
        "store", None, 10 * GIB, False, "the database was not there"
    )
    assert not store([_sample(0), _sample(10, sizes=gone)]).passed
    assert store([]).why == "no samples"


def test_a_rule_s_line_holds_its_number_bound_and_verdict() -> None:
    judged = Judged("open files", 6, 5, False, details=("pid 2: 6 more",))
    assert judged_line(judged) == {
        "kind": "rule",
        "rule": "open files",
        "value": 6,
        "bound": 5,
        "passed": False,
        "why": None,
        "details": ["pid 2: 6 more"],
    }
