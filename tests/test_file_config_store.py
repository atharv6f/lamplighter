"""Configs in files: a damaged file is never read, and a kill leaves each whole."""

import asyncio
import json
import multiprocessing
import os
import random
import signal
import stat
import time
from datetime import UTC, datetime
from multiprocessing.queues import Queue
from pathlib import Path

import pytest

from lamplighter.adapters import file_config_store
from lamplighter.ports import Failure, JsonObject, canonical_json, config_record_id
from tests.config_kit import (
    changed,
    file_store,
    made_up_record,
    put_each,
    put_forever,
    stored_ids,
)

PROCESSES = 2


def records(tmp_path: Path, count: int, tag: str) -> list[JsonObject]:
    base = made_up_record(tmp_path / f"settings-{tag}")
    return [
        changed(base, "instructions", to=f"Made-up instruction {tag}-{number}.\n")
        for number in range(count)
    ]


def put(folder: Path, record: JsonObject) -> str:
    found = asyncio.run(file_store(folder).put(record))
    assert isinstance(found, str), found
    return found


def test_each_config_is_its_canonical_text_in_a_file_named_by_its_id(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "configs"
    record = made_up_record(tmp_path)
    config_id = put(folder, record)
    path = folder / f"{config_id}.json"
    assert path.read_text(encoding="utf-8") == canonical_json(record)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert sorted(os.listdir(folder)) == [f"{config_id}.json"]


def test_the_first_put_makes_each_missing_folder_above_it_private(
    tmp_path: Path,
) -> None:
    store = tmp_path / "store"
    folder = store / "loop" / "configs"
    put(folder, made_up_record(tmp_path))
    assert [stat.S_IMODE(each.stat().st_mode) for each in (store, folder.parent)] == [
        0o700,
        0o700,
    ]


def test_a_file_changed_by_one_byte_is_unavailable_and_a_put_mends_it(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "configs"
    record = made_up_record(tmp_path)
    config_id = put(folder, record)
    path = folder / f"{config_id}.json"
    data = bytearray(path.read_bytes())
    data[10] ^= 1
    path.write_bytes(bytes(data))
    found = asyncio.run(file_store(folder).get(config_id))
    assert isinstance(found, Failure)
    assert found.kind == "unavailable"
    assert str(path) in found.message
    assert put(folder, record) == config_id
    assert path.read_text(encoding="utf-8") == canonical_json(record)


def test_a_file_left_by_a_cut_write_is_never_read(tmp_path: Path) -> None:
    folder = tmp_path / "configs"
    record = made_up_record(tmp_path)
    config_id = put(folder, record)
    other = changed(record, "instructions", to="Made-up.\n")
    other_id = config_record_id(other)
    cut = canonical_json(other).encode()[:40]
    (folder / f"{other_id}.json.k123-0001.tmp").write_bytes(cut)
    store = file_store(folder)
    assert asyncio.run(store.ids()) == (config_id,)
    found = asyncio.run(store.get(other_id))
    assert isinstance(found, Failure)
    assert found.kind == "invalid_input"
    assert put(folder, other) == other_id


def test_only_a_cut_write_older_than_the_time_given_is_removed(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "configs"
    record = made_up_record(tmp_path)
    config_id = put(folder, record)
    old = folder / f"{config_id}.json.k123-0001.tmp"
    new = folder / f"{config_id}.json.k123-0002.tmp"
    for cut in (old, new):
        cut.write_bytes(b"{")
    os.utime(old, (1_000_000_000, 1_000_000_000))
    os.utime(new, (1_000_000_200, 1_000_000_200))
    before = datetime.fromtimestamp(1_000_000_100, UTC)
    assert asyncio.run(file_store(folder).remove_cut_writes(before)) == 1
    assert sorted(path.name for path in folder.iterdir()) == [
        f"{config_id}.json",
        new.name,
    ]


def test_removing_cut_writes_from_no_folder_removes_none(tmp_path: Path) -> None:
    store = file_store(tmp_path / "configs")
    assert asyncio.run(store.remove_cut_writes(datetime.now(UTC))) == 0
    assert not (tmp_path / "configs").exists()


def test_a_name_that_is_not_an_id_never_reaches_a_file(tmp_path: Path) -> None:
    # Only a name of 64 hex characters is looked up, so neither another
    # file in the folder nor one outside it is opened by a get.
    folder = tmp_path / "configs"
    put(folder, made_up_record(tmp_path))
    (folder / "notes.json").write_text("{}")
    (tmp_path / "outside.json").write_text("{}")
    store = file_store(folder)
    for name in ("notes", "../outside"):
        found = asyncio.run(store.get(name))
        assert isinstance(found, Failure)
        assert found.kind == "invalid_input"
        assert "No config of the id" in found.message


def test_a_folder_that_cannot_be_written_is_unavailable(tmp_path: Path) -> None:
    folder = tmp_path / "configs"
    folder.write_text("a file where the folder should be")
    store = file_store(folder)
    for answer in (
        asyncio.run(store.put(made_up_record(tmp_path))),
        asyncio.run(store.ids()),
    ):
        assert isinstance(answer, Failure)
        assert answer.kind == "unavailable"


def test_a_kill_during_puts_leaves_every_config_whole(tmp_path: Path) -> None:
    folder = tmp_path / "configs"
    source = tmp_path / "record.json"
    source.write_text(json.dumps(made_up_record(tmp_path)), encoding="utf-8")
    spawn = multiprocessing.get_context("spawn")
    draw = random.Random(14)
    for _ in range(12):
        before = len(os.listdir(folder)) if folder.exists() else 0
        writer = spawn.Process(target=put_forever, args=(str(source), str(folder)))
        writer.start()
        # Each put writes a new config, so a kill lands in some write.
        while (len(os.listdir(folder)) if folder.exists() else 0) <= before:
            assert writer.is_alive()
            time.sleep(0.005)
        time.sleep(draw.uniform(0.0, 0.05))
        assert writer.pid is not None
        os.kill(writer.pid, signal.SIGKILL)
        writer.join()
        store = file_store(folder)
        for config_id in stored_ids(store):
            found = asyncio.run(store.get(config_id))
            assert not isinstance(found, Failure), found
            assert config_record_id(found) == config_id


class _Killed(BaseException):
    """Stands for the process dying at one step of a write."""


@pytest.mark.parametrize("step", ["while the new file is written", "before the rename"])
def test_a_put_cut_at_any_step_leaves_the_config_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    folder = tmp_path / "configs"
    record = made_up_record(tmp_path)
    written = file_config_store.write_flushed

    def half_written(path: Path, data: bytes) -> None:
        written(path, data[: len(data) // 2])
        raise _Killed

    def never_renamed(source: object, target: object) -> None:
        raise _Killed

    if step == "before the rename":
        monkeypatch.setattr(file_config_store.os, "rename", never_renamed)
    else:
        monkeypatch.setattr(file_config_store, "write_flushed", half_written)
    with pytest.raises(_Killed):
        asyncio.run(file_store(folder).put(record))
    monkeypatch.undo()
    # The next process takes ids of its own, as every id source gives.
    store = file_store(folder, "after")
    assert stored_ids(store) == []
    found = asyncio.run(store.get(config_record_id(record)))
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert asyncio.run(store.put(record)) == config_record_id(record)
    assert asyncio.run(store.get(config_record_id(record))) == record


def test_processes_that_put_at_once_each_get_the_right_id(tmp_path: Path) -> None:
    # Fifty records each, ten of them the same in both processes.
    folder = tmp_path / "configs"
    shared = records(tmp_path, 10, "shared")
    sources: list[Path] = []
    for tag in ("one", "two"):
        mine = [*records(tmp_path, 40, tag), *shared]
        source = tmp_path / f"{tag}.json"
        source.write_text(json.dumps(mine), encoding="utf-8")
        sources.append(source)
    spawn = multiprocessing.get_context("spawn")
    barrier = spawn.Barrier(PROCESSES)
    answers: Queue[list[str]] = spawn.Queue()
    workers = [
        spawn.Process(
            target=put_each, args=(str(source), str(folder), barrier, answers)
        )
        for source in sources
    ]
    for worker in workers:
        worker.start()
    found = [answers.get(timeout=600) for _ in workers]
    for worker in workers:
        worker.join()
        assert worker.exitcode == 0
    expected = [
        [config_record_id(r) for r in json.loads(s.read_text())] for s in sources
    ]
    assert sorted(found) == sorted(expected)
    assert len(stored_ids(file_store(folder))) == 90


def test_each_put_forces_the_file_and_the_folder_to_the_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "configs"
    forced: list[str] = []

    def write_flushed(path: Path, data: bytes) -> None:
        path.write_bytes(data)
        forced.append("file")

    def flush_folder(where: Path) -> None:
        assert where == folder
        forced.append("folder")

    module = "lamplighter.adapters.file_config_store"
    monkeypatch.setattr(f"{module}.write_flushed", write_flushed)
    monkeypatch.setattr(f"{module}.flush_folder", flush_folder)
    record = made_up_record(tmp_path)
    put(folder, record)
    assert forced == ["file", "folder"]
    put(folder, record)
    # A stored record is written once, and its name forced again, since a
    # writer killed after its rename may not have forced it.
    assert forced == ["file", "folder", "folder"]
