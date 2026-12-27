"""The file store of memory on a real folder: what it reads, skips, locks and forces."""

import dataclasses
import multiprocessing
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import drive
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.memory_files.item_file import render
from lamplighter.ports import MOST_CHANGES, ByYou, Failure, MemoryItem, fact_change
from tests.memory_kit import (
    LATER,
    YOU,
    changes_of,
    failed,
    found,
    got,
    item,
    run,
    stored,
)

FISH = item("m-3f2a9c1e5b7d", "Sam is vegetarian and does not eat fish.")
SISTER = item("m-91f0e5c2b8a4", "Sam's sister is called Maya and lives in Lisbon.")


def folder_with(tmp_path: Path, *items: MemoryItem) -> Path:
    memory = tmp_path / "memory"
    store = FileMemoryStore(memory)
    assert not isinstance(run(store.items()), Failure)
    for each in items:
        assert run(store.put(each, YOU)) is None
    return memory


def test_each_item_is_one_file_named_by_its_id(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH, SISTER)
    assert sorted(os.listdir(memory / "items")) == [
        "m-3f2a9c1e5b7d.md",
        "m-91f0e5c2b8a4.md",
    ]
    assert (memory / "items" / "m-3f2a9c1e5b7d.md").read_text() == render(
        FISH, (fact_change(None, FISH, YOU),)
    )


def test_the_folders_are_0700_and_each_file_0600(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    for path in (memory, memory / "items"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700, path
    for path in (
        memory / "items" / "m-3f2a9c1e5b7d.md",
        memory / ".lock",
    ):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path


@pytest.mark.parametrize(
    ("name", "content", "line"),
    [
        ("m-000000000001.md", b"no header at all\n", "m-000000000001.md: no header"),
        ("notes.md", b"anything\n", "notes.md: not named by an id"),
        ("m-000000000002.md", b"\xff\xfe broken", "m-000000000002.md: not UTF-8"),
        ("m-000000000003.md", b"x" * 262_145, "m-000000000003.md: over 256 KiB"),
    ],
)
def test_a_file_that_cannot_be_read_is_skipped_with_its_line(
    tmp_path: Path, name: str, content: bytes, line: str
) -> None:
    memory = folder_with(tmp_path, FISH)
    (memory / "items" / name).write_bytes(content)
    listed = stored(run(FileMemoryStore(memory).items()))
    assert listed.items == (FISH,)
    assert listed.skipped == (line,)
    # A broken file never stops recall either.
    assert found(run(FileMemoryStore(memory).recall("fish", 5, False))) == (FISH.id,)


def test_a_file_whose_id_is_not_its_name_is_skipped(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    (memory / "items" / "m-000000000000.md").write_text(render(SISTER, ()))
    listed = stored(run(FileMemoryStore(memory).items()))
    assert listed.items == (FISH,)
    assert listed.skipped == ("m-000000000000.md: bad id",)


def test_a_link_and_a_folder_among_the_items_are_skipped(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    outside = tmp_path / "elsewhere.md"
    outside.write_text(render(SISTER, ()))
    (memory / "items" / "m-91f0e5c2b8a4.md").symlink_to(outside)
    (memory / "items" / "m-000000000004.md").mkdir()
    listed = stored(run(FileMemoryStore(memory).items()))
    assert listed.items == (FISH,)
    assert listed.skipped == (
        "m-000000000004.md: not a regular file",
        "m-91f0e5c2b8a4.md: not a regular file",
    )


def test_dot_files_and_tmp_files_are_passed_over_with_no_line(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    (memory / "items" / ".DS_Store").write_bytes(b"\0\0\0\1Bud1")
    (memory / "items" / "m-91f0e5c2b8a4.md.tmp").write_text(render(SISTER, ()))
    listed = stored(run(FileMemoryStore(memory).items()))
    assert listed == stored(run(FileMemoryStore(memory).items()))
    assert listed.items == (FISH,)
    assert listed.skipped == ()


def test_a_tmp_file_left_by_a_kill_is_gone_after_the_next_write(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    left = memory / "items" / "m-91f0e5c2b8a4.md.tmp"
    left.write_text(render(SISTER, ())[:40])
    assert run(FileMemoryStore(memory).put(SISTER, YOU)) is None
    assert not left.exists()
    assert got(run(FileMemoryStore(memory).get(SISTER.id))) == SISTER


def test_get_of_a_broken_file_is_invalid_input(tmp_path: Path) -> None:
    memory = folder_with(tmp_path)
    (memory / "items" / "m-000000000001.md").write_text("no header\n")
    assert failed(run(FileMemoryStore(memory).get("m-000000000001"))).kind == (
        "invalid_input"
    )


def test_get_of_a_name_that_is_not_an_id_is_invalid_input(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    assert failed(run(FileMemoryStore(memory).get("../../etc/x"))).kind == (
        "invalid_input"
    )


def test_put_over_a_broken_file_is_a_conflict(tmp_path: Path) -> None:
    memory = folder_with(tmp_path)
    (memory / "items" / "m-3f2a9c1e5b7d.md").write_text("hand made\n")
    assert failed(run(FileMemoryStore(memory).put(FISH, YOU))).kind == "conflict"
    assert (memory / "items" / "m-3f2a9c1e5b7d.md").read_text() == "hand made\n"


def test_a_change_of_a_broken_file_is_a_conflict(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    (memory / "items" / "m-3f2a9c1e5b7d.md").write_text("hand made\n")
    after = dataclasses.replace(FISH, status="forgotten")
    assert (
        failed(run(FileMemoryStore(memory).change(FISH, after, YOU))).kind == "conflict"
    )


@pytest.mark.parametrize("which", ["memory", "items"])
def test_a_memory_folder_that_is_a_link_is_unavailable(
    tmp_path: Path, which: str
) -> None:
    real = tmp_path / "real"
    (real / "items").mkdir(parents=True)
    memory = tmp_path / "memory"
    if which == "memory":
        memory.symlink_to(real)
    else:
        memory.mkdir()
        (memory / "items").symlink_to(real / "items")
    store = FileMemoryStore(memory)
    for result in (
        run(store.items()),
        run(store.put(FISH, YOU)),
        run(store.get(FISH.id)),
        run(store.recall("fish", 5, False)),
    ):
        refused = failed(result)
        assert refused.kind == "unavailable"
        assert "the memory folder is a link" in refused.message
    assert os.listdir(real / "items") == []


def test_a_folder_that_cannot_be_made_is_unavailable(tmp_path: Path) -> None:
    blocker = tmp_path / "memory"
    blocker.write_text("a file where the folder should be\n")
    store = FileMemoryStore(blocker)
    assert failed(run(store.items())).kind == "unavailable"
    assert failed(run(store.put(FISH, YOU))).kind == "unavailable"


def test_two_stores_on_one_folder_see_each_others_writes_at_once(
    tmp_path: Path,
) -> None:
    memory = tmp_path / "memory"
    first, second = FileMemoryStore(memory), FileMemoryStore(memory)
    assert run(first.put(FISH, YOU)) is None
    assert got(run(second.get(FISH.id))) == FISH
    gone = dataclasses.replace(FISH, status="forgotten", changed_at=LATER)
    assert run(second.change(FISH, gone, YOU)) is None
    assert stored(run(first.items())).items == (gone,)
    assert found(run(first.recall("fish", 5, False))) == ()


def test_two_stores_made_from_the_same_files_answer_the_same(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH, SISTER)
    first, second = FileMemoryStore(memory), FileMemoryStore(memory)
    assert run(first.items()) == run(second.items())
    for query in ("fish", "sister Lisbon", "Sam", "nothing here"):
        assert run(first.recall(query, 5, False)) == run(second.recall(query, 5, False))


def _put_from_another_process(folder: str) -> None:
    assert run(FileMemoryStore(Path(folder)).put(SISTER, YOU)) is None


def test_an_item_another_process_saved_is_found_by_the_next_call(
    tmp_path: Path,
) -> None:
    memory = folder_with(tmp_path, FISH)
    store = FileMemoryStore(memory)
    assert found(run(store.recall("sister", 5, False))) == ()
    child = multiprocessing.get_context("spawn").Process(
        target=_put_from_another_process, args=(str(memory),)
    )
    child.start()
    child.join(60)
    assert child.exitcode == 0
    assert got(run(store.get(SISTER.id))) == SISTER
    assert SISTER.id in [each.id for each in stored(run(store.items())).items]
    assert found(run(store.recall("sister", 5, False))) == (SISTER.id,)


def _change_many(folder: str, who: str, rounds: int, out: str, ready: Any) -> None:
    # Each change adds one to the count in the reason. With the compare, a
    # change made from a stale read is refused, so no count is lost.
    store = FileMemoryStore(Path(folder))
    applied: list[str] = []
    ready.wait()
    for _ in range(rounds):
        before = got(run(store.get(FISH.id)))
        count = int(before.reason.split()[0].removeprefix("n")) + 1
        # The writer's name makes each change's result its own, so one
        # writer's change never reads as already made by the other's.
        after = dataclasses.replace(before, reason=f"n{count} {who}")
        result = run(store.change(before, after, YOU))
        if result is None:
            applied.append(f"{who} n{count}")
        else:
            assert result.kind == "conflict", result
    Path(out).write_text("\n".join(applied))


def test_two_processes_changing_one_item_never_lose_a_change(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, dataclasses.replace(FISH, reason="n0"))
    spawn = multiprocessing.get_context("spawn")
    ready = spawn.Barrier(2)
    outs = [tmp_path / "a.txt", tmp_path / "b.txt"]
    children = [
        spawn.Process(
            target=_change_many, args=(str(memory), who, 200, str(out), ready)
        )
        for who, out in zip(("a", "b"), outs, strict=True)
    ]
    for child in children:
        child.start()
    for child in children:
        child.join(120)
        assert child.exitcode == 0
    applied = [line for out in outs for line in out.read_text().split("\n") if line]
    final = got(run(FileMemoryStore(memory).get(FISH.id)))
    assert final.reason.split()[0] == f"n{len(applied)}"
    assert len({line.split()[1] for line in applied}) == len(applied)


def flushes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def record(descriptor: int) -> None:
        mode = os.fstat(descriptor).st_mode
        seen.append("folder" if stat.S_ISDIR(mode) else "file")

    monkeypatch.setattr(drive, "flush", record)
    return seen


def test_every_write_goes_to_the_drive_through_the_full_flush(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = folder_with(tmp_path)
    seen = flushes(monkeypatch)
    store = FileMemoryStore(memory)
    assert run(store.put(FISH, YOU)) is None
    assert seen == ["file", "folder"]
    seen.clear()
    assert (
        run(store.change(FISH, dataclasses.replace(FISH, confirmed_at=LATER), YOU))
        is None
    )
    assert seen == ["file", "folder"]


def test_a_put_that_changes_nothing_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = folder_with(tmp_path, FISH)
    seen = flushes(monkeypatch)
    assert run(FileMemoryStore(memory).put(FISH, YOU)) is None
    assert seen == []


def test_an_item_and_its_change_are_saved_in_one_file(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    gone = dataclasses.replace(FISH, status="forgotten", changed_at=LATER)
    assert run(FileMemoryStore(memory).change(FISH, gone, YOU)) is None
    assert os.listdir(memory / "items") == [f"{FISH.id}.md"]
    changes = (fact_change(None, FISH, YOU), fact_change(FISH, gone, YOU))
    text = (memory / "items" / f"{FISH.id}.md").read_text()
    assert text == render(gone, changes)


def test_the_longest_list_of_changes_is_read_back(tmp_path: Path) -> None:
    memory = folder_with(tmp_path, FISH)
    store = FileMemoryStore(memory)
    # The longest name, of characters that take the most room in the file.
    longest = ByYou("\U0001f600" * 256)
    before = FISH
    for minute in range(60):
        after = dataclasses.replace(
            before, confirmed_at=f"2026-11-29T08:{minute:02}:00.000Z"
        )
        assert run(store.change(before, after, longest)) is None
        before = after
    assert got(run(store.get(FISH.id))) == before
    assert len(changes_of(run(store.changes(FISH.id)))) == MOST_CHANGES


def failing_flush(monkeypatch: pytest.MonkeyPatch, of: str) -> None:
    """Make the full flush of a folder, or of a file, fail as a drive error would."""

    def flush(descriptor: int) -> None:
        mode = os.fstat(descriptor).st_mode
        if ("folder" if stat.S_ISDIR(mode) else "file") == of:
            raise OSError(5, "made-up drive error")

    monkeypatch.setattr(drive, "flush", flush)


def test_a_write_that_fails_after_its_rename_may_have_happened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = folder_with(tmp_path, SISTER)
    failing_flush(monkeypatch, "folder")
    store = FileMemoryStore(memory)
    put = failed(run(store.put(FISH, YOU)))
    assert (put.kind, put.effect) == ("unavailable", "unknown")
    later = dataclasses.replace(SISTER, confirmed_at=LATER)
    changed = failed(run(store.change(SISTER, later, YOU)))
    assert (changed.kind, changed.effect) == ("unavailable", "unknown")
    # Readers see both writes, as the effect says they may.
    assert got(run(store.get(FISH.id))) == FISH
    assert got(run(store.get(SISTER.id))) == later


def test_a_write_that_fails_before_its_rename_did_not_happen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = folder_with(tmp_path)
    failing_flush(monkeypatch, "file")
    store = FileMemoryStore(memory)
    put = failed(run(store.put(FISH, YOU)))
    assert (put.kind, put.effect) == ("unavailable", "none")
    assert failed(run(store.get(FISH.id))).kind == "invalid_input"


def test_a_folder_another_process_made_first_is_used(tmp_path: Path) -> None:
    memory = tmp_path / "memory"
    memory.mkdir(mode=0o700)
    (memory / "items").mkdir(mode=0o700)
    assert run(FileMemoryStore(memory).put(FISH, YOU)) is None
