"""The rollout ledger in a file: torn lines, newer builds, kills and two processes."""

import asyncio
import json
import multiprocessing
import os
import random
import signal
import stat
import time
from collections.abc import Sequence
from multiprocessing.queues import Queue
from pathlib import Path

import pytest

from lamplighter.adapters import FileRolloutLedger
from lamplighter.ports import Failure, RolloutRow, rollout_row_text
from tests.rollout_kit import (
    FIRST,
    SECOND,
    append_each,
    append_forever,
    candidate,
    gate_passed,
    override,
    tag,
    texts,
)

PROCESSES = 2


def _ledger(tmp_path: Path) -> tuple[FileRolloutLedger, Path]:
    path = tmp_path / "loop" / "rollout.jsonl"
    return FileRolloutLedger(path), path


def _rows(ledger: FileRolloutLedger) -> Sequence[RolloutRow]:
    found = asyncio.run(ledger.rows())
    assert not isinstance(found, Failure), found
    return found


def _added(ledger: FileRolloutLedger, *rows: RolloutRow) -> None:
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None


def test_each_row_is_one_line_of_canonical_json_in_a_private_file(
    tmp_path: Path,
) -> None:
    ledger, path = _ledger(tmp_path)
    first, second = override(FIRST, None), tag()
    _added(ledger, first, second)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines == [rollout_row_text(first), rollout_row_text(second)]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_the_first_row_makes_each_missing_folder_above_it_private(
    tmp_path: Path,
) -> None:
    # The store folder above the ledger holds your messages, and a first
    # `config use` makes it.
    store = tmp_path / "store"
    path = store / "loop" / "rollout.jsonl"
    _added(FileRolloutLedger(path), override(FIRST, None))
    assert stat.S_IMODE(store.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_a_ledger_not_yet_written_reads_as_no_rows(tmp_path: Path) -> None:
    ledger, path = _ledger(tmp_path)
    assert list(_rows(ledger)) == []
    assert not path.parent.exists()


def test_a_torn_last_row_is_left_out_by_a_reader_and_cut_by_a_writer(
    tmp_path: Path,
) -> None:
    ledger, path = _ledger(tmp_path)
    first = override(FIRST, None)
    _added(ledger, first)
    torn = rollout_row_text(tag())[:30]
    with path.open("a", encoding="utf-8") as out:
        out.write(torn)
    assert list(_rows(ledger)) == [first]
    assert path.read_text(encoding="utf-8").endswith(torn)
    second = candidate(SECOND, FIRST)
    _added(ledger, second)
    assert list(_rows(ledger)) == [first, second]
    assert path.read_text(encoding="utf-8").splitlines() == texts([first, second])


@pytest.mark.parametrize(
    ("line", "words"),
    [
        ("not json", "is not a row of this ledger"),
        (
            rollout_row_text(tag()).replace('"v":1', '"v":2'),
            "was written by a newer build. Run the newer build",
        ),
        (
            rollout_row_text(gate_passed(SECOND, FIRST)).replace('"v":1', '"v":3'),
            "was written by a newer build. Run the newer build",
        ),
        (
            rollout_row_text(tag()).replace('"v":1', '"v":0'),
            "is not a row of this ledger",
        ),
    ],
)
def test_a_whole_line_that_is_not_a_row_makes_the_ledger_unavailable(
    tmp_path: Path, line: str, words: str
) -> None:
    ledger, path = _ledger(tmp_path)
    _added(ledger, override(FIRST, None))
    with path.open("a", encoding="utf-8") as out:
        out.write(line + "\n")
    before = path.read_bytes()
    for answer in (asyncio.run(ledger.rows()), asyncio.run(ledger.append(tag()))):
        assert isinstance(answer, Failure)
        assert answer.kind == "unavailable"
        assert f"Line 2 of {path} {words}." == answer.message
    assert path.read_bytes() == before


def test_a_ledger_whose_folder_cannot_be_made_is_unavailable(tmp_path: Path) -> None:
    (tmp_path / "loop").write_text("a file where the folder should be")
    ledger, _ = _ledger(tmp_path)
    for answer in (asyncio.run(ledger.append(tag())), asyncio.run(ledger.rows())):
        assert isinstance(answer, Failure)
        assert answer.kind == "unavailable"


def test_a_ledger_whose_folder_cannot_be_looked_at_is_unavailable(
    tmp_path: Path,
) -> None:
    # Not the same as a folder never made: the store is there and broken,
    # and reading it as no rows would hide which config is active.
    (tmp_path / "store").write_text("a file where the store should be")
    ledger = FileRolloutLedger(tmp_path / "store" / "loop" / "rollout.jsonl")
    answer = asyncio.run(ledger.rows())
    assert isinstance(answer, Failure)
    assert answer.kind == "unavailable"
    assert "cannot be looked at" in answer.message


def test_a_kill_during_appends_leaves_every_row_whole(tmp_path: Path) -> None:
    ledger, path = _ledger(tmp_path)
    draw = random.Random(14)
    spawn = multiprocessing.get_context("spawn")
    for number in range(12):
        size = path.stat().st_size if path.exists() else 0
        writer = spawn.Process(target=append_forever, args=(str(path),))
        writer.start()
        # Wait until it has written, then kill it at a random moment.
        while (path.stat().st_size if path.exists() else 0) <= size:
            assert writer.is_alive()
            time.sleep(0.005)
        time.sleep(draw.uniform(0.0, 0.05))
        assert writer.pid is not None
        os.kill(writer.pid, signal.SIGKILL)
        writer.join()
        before = len(_rows(ledger))
        _added(ledger, tag())
        assert len(_rows(ledger)) == before + 1, number
    assert len(_rows(ledger)) > 24


def test_two_processes_that_append_the_same_moves_let_exactly_one_in(
    tmp_path: Path,
) -> None:
    ledger, path = _ledger(tmp_path)
    _added(ledger, override(FIRST, None))
    rows_file = tmp_path / "rows.json"
    rounds = 40
    moves: list[RolloutRow] = []
    active = FIRST
    for number in range(rounds):
        config = f"{number:064x}"
        moves += [candidate(config, active), override(config, active)]
        active = config
    rows_file.write_text(json.dumps(texts(moves)), encoding="utf-8")
    spawn = multiprocessing.get_context("spawn")
    barrier = spawn.Barrier(PROCESSES)
    answers: Queue[list[str]] = spawn.Queue()
    workers = [
        spawn.Process(
            target=append_each, args=(str(rows_file), str(path), barrier, answers)
        )
        for _ in range(PROCESSES)
    ]
    for worker in workers:
        worker.start()
    found = [answers.get(timeout=600) for _ in workers]
    for worker in workers:
        worker.join()
        assert worker.exitcode == 0
    # Both processes hold the same rows, ids and all, so the second try of
    # each is refused: without the lock both would pass the check first.
    for number in range(len(moves)):
        assert sum(a[number] == "added" for a in found) == 1, number
    assert [r.row_id for r in _rows(ledger)][1:] == [m.row_id for m in moves]


def test_each_append_forces_the_ledger_to_the_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A row that is not forced down can be lost to a power cut, which no
    # test can make, so the call itself is checked.
    ledger, path = _ledger(tmp_path)
    forced: list[int] = []

    def flush(descriptor: int) -> None:
        forced.append(os.fstat(descriptor).st_ino)

    monkeypatch.setattr("lamplighter.adapters.jsonl_book.flush", flush)
    _added(ledger, override(FIRST, None), override(SECOND, FIRST))
    assert forced == [path.stat().st_ino] * 2
