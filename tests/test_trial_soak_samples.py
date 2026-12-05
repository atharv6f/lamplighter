"""The soak's samples, and what it reads from ioreg, pmset, ps, lsof and footprint."""

import json
import os
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from lamplighter.app.launchd import Ran
from scripts.trial import soak_samples
from scripts.trial.macos import (
    armed_wakes,
    footprint_file,
    idle_seconds,
    open_files_in,
    rss_in,
)
from scripts.trial.soak_samples import (
    Sample,
    Sampled,
    Sizes,
    footprint_in,
    footprint_of,
    sample_line,
    sizes_of,
    take_sample,
)

PID = 4242
FIELD = "total footprint"
AT = datetime(2026, 12, 5, 2, 10, tzinfo=UTC)
# Made-up answers in the shapes the Mac gives.
IOREG = """+-o Root  <class IORegistryEntry>
  +-o IOHIDSystem  <class IOHIDSystem>
    | {
    |   "HIDIdleTimeDelta" = 7
    |   "HIDIdleTime" = 615000000000
    | }
"""
SCHED = """Scheduled power events:
 [0]  wake at 12/06/26 01:44:12 by 'pmset'
 [1]  wake at 12/07/2026 03:05:09 by 'pmset'
 [2]  wakepoweron at 12/08/26 06:00:00 by 'pmset'
"""
LSOF = """COMMAND   PID  USER   FD   TYPE DEVICE SIZE/OFF NODE NAME
Python   4242 made   cwd    DIR   1,16      640    2 /made/up
Python   4242 made   txt    REG   1,16    51744    3 /made/up/python
Python   4242 made    3u   unix 0x0001      0t0      /made/up/lamplighter.sock
"""


class MadeUpMac:
    """Answers each command the soak's sample runs, and keeps the lines it ran."""

    def __init__(self) -> None:
        self.ran: list[list[str]] = []
        self.footprint: str | None = json.dumps({FIELD: 52_428_800, "processes": []})
        self.rss = "  51200\n"
        self.lsof = LSOF

    def run(self, line: Sequence[str], _seconds: float) -> Ran:
        self.ran.append(list(line))
        if line[0] == "footprint":
            return self._footprint(line)
        if list(line) == ["ps", "-o", "rss=", "-p", str(PID)]:
            return Ran(0 if self.rss.strip() else 1, self.rss)
        if list(line) == ["lsof", "-w", "-n", "-P", "-p", str(PID)]:
            return Ran(0, self.lsof)
        return Ran(1, "made-up failure")

    def _footprint(self, line: Sequence[str]) -> Ran:
        assert line[:6] == ["footprint", "-p", str(PID), "-f", "bytes", "-j"], line
        if self.footprint is None:
            return Ran(1, "")
        Path(line[6]).write_text(self.footprint)
        return Ran(0, "")


def _store(tmp_path: Path) -> tuple[Path, Path]:
    store, logs = tmp_path / "store", tmp_path / "logs"
    (store / "blobs" / "ab").mkdir(parents=True)
    (store / "state.db").write_bytes(b"d" * 4096)
    (store / "state.db-wal").write_bytes(b"w" * 512)
    (store / "blobs" / "ab" / "one").write_bytes(b"b" * 100)
    (store / "blobs" / "two").write_bytes(b"b" * 20)
    logs.mkdir()
    (logs / "service.log").write_bytes(b"l" * 300)
    (logs / "service.log.1").write_bytes(b"l" * 70)
    return store, logs


def test_the_idle_time_is_read_in_seconds() -> None:
    assert idle_seconds(IOREG) == 615.0
    assert idle_seconds("+-o Root  <class IORegistryEntry>\n") is None


def test_each_wake_armed_is_read_with_either_year_and_no_power_on() -> None:
    assert armed_wakes(SCHED) == [
        datetime(2026, 12, 6, 1, 44, 12),
        datetime(2026, 12, 7, 3, 5, 9),
    ]
    assert armed_wakes("Scheduled power events:\n") == []


def test_the_resident_size_is_read_in_kib() -> None:
    assert rss_in("  51200\n") == 51200
    assert rss_in("") is None


def test_the_open_files_are_the_process_s_lines_below_the_column_names() -> None:
    assert open_files_in(LSOF, PID) == 3
    assert open_files_in(LSOF.splitlines()[0] + "\n", PID) == 0
    assert open_files_in("", PID) is None
    assert open_files_in("lsof: no process ID specified\n", PID) is None


def test_a_warning_after_the_listing_is_not_an_open_file() -> None:
    warned = (
        LSOF
        + "lsof: WARNING: can't stat() smbfs file system /Volumes/made-up\n"
        + "      Output information may be incomplete.\n"
        + "Python   4243 made    4u   unix 0x0002      0t0      /made/up/other\n"
    )
    assert open_files_in(warned, PID) == 3


def test_footprint_s_field_is_read_only_as_a_whole_number() -> None:
    assert footprint_in({FIELD: 52_428_800}, FIELD) == 52_428_800
    assert footprint_in({FIELD: "52428800"}, FIELD) is None
    assert footprint_in({FIELD: True}, FIELD) is None
    assert footprint_in({FIELD: 1.5}, FIELD) is None
    assert footprint_in({"other": 1}, FIELD) is None
    assert footprint_in([{FIELD: 1}], FIELD) is None


def test_footprint_is_read_from_the_file_it_writes() -> None:
    mac = MadeUpMac()
    assert footprint_of(mac.run, PID, FIELD) == 52_428_800
    mac.footprint = "not json"
    assert footprint_of(mac.run, PID, FIELD) is None
    mac.footprint = None
    assert footprint_file(mac.run, PID) is None
    assert footprint_of(mac.run, PID, FIELD) is None


def test_the_sizes_add_up_each_folder_and_count_what_is_missing_as_zero(
    tmp_path: Path,
) -> None:
    store, logs = _store(tmp_path)
    assert sizes_of(store, logs) == Sizes(4096, 512, 120, 370)
    assert sizes_of(tmp_path / "gone", tmp_path / "gone too") == Sizes(None, 0, 0, 0)
    (store / "state.db-wal").unlink()
    assert sizes_of(store, logs) == Sizes(4096, 0, 120, 370)


def test_a_file_gone_during_the_walk_counts_as_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, logs = _store(tmp_path)
    listed = list(os.walk(logs))
    # The log rotated between the listing and the size of each file.
    gone = [
        (parent, folders, [*names, "service.log.2"])
        for parent, folders, names in listed
    ]

    def walk(_folder: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        return iter(gone)

    monkeypatch.setattr(soak_samples.os, "walk", walk)
    assert sizes_of(store, logs).logs == 370


def test_a_sample_reads_the_process_and_the_store(tmp_path: Path) -> None:
    store, logs = _store(tmp_path)
    mac = MadeUpMac()
    sample = take_sample(Sampled(mac.run, store, logs, FIELD), PID, AT, slept=True)
    assert sample == Sample(
        AT, PID, 52_428_800, 51200, 3, Sizes(4096, 512, 120, 370), True
    )


def test_a_process_gone_leaves_its_numbers_out(tmp_path: Path) -> None:
    store, logs = _store(tmp_path)
    mac = MadeUpMac()
    mac.rss, mac.lsof, mac.footprint = "", "", None
    sample = take_sample(Sampled(mac.run, store, logs, FIELD), PID, AT, slept=False)
    assert (sample.footprint, sample.rss_kib, sample.open_files) == (None, None, None)
    assert sample.sizes == Sizes(4096, 512, 120, 370)


def test_with_no_process_nothing_is_asked_of_the_mac(tmp_path: Path) -> None:
    store, logs = _store(tmp_path)
    mac = MadeUpMac()
    sample = take_sample(Sampled(mac.run, store, logs, FIELD), None, AT, slept=False)
    assert mac.ran == []
    assert sample == Sample(AT, None, None, None, None, sizes_of(store, logs), False)


def test_a_sample_s_time_is_in_utc(tmp_path: Path) -> None:
    store, logs = _store(tmp_path)
    where = Sampled(MadeUpMac().run, store, logs, FIELD)
    for at in (AT.replace(tzinfo=None), AT.astimezone(timezone(timedelta(hours=-8)))):
        with pytest.raises(ValueError, match="UTC"):
            take_sample(where, PID, at, slept=False)


@pytest.fixture
def machine_not_in_utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Put the machine in a zone other than UTC, so a time made local shows."""
    monkeypatch.setenv("TZ", "Etc/GMT+8")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.usefixtures("machine_not_in_utc")
def test_a_sample_s_line_holds_its_numbers_and_time() -> None:
    sample = Sample(AT, PID, 7, 8, 9, Sizes(1, 2, 3, 4), True)
    line = sample_line(sample)
    assert line == {
        "kind": "sample",
        "at": "2026-12-05T02:10:00+00:00",
        "pid": PID,
        "footprint": 7,
        "rss_kib": 8,
        "open_files": 9,
        "database": 1,
        "wal": 2,
        "blobs": 3,
        "logs": 4,
        "slept": True,
    }
    assert json.loads(json.dumps(line)) == line
