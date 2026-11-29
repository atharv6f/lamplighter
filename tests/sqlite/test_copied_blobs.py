"""The blobs a command's copy lists: kept by the sweep, copied by an export."""

import hashlib
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import (
    DeleteReport,
    hashes_in_copies,
    hashes_in_use,
    sessions_running,
)
from lamplighter.adapters.sqlite.copied_blobs import handle_of, listed_blobs
from lamplighter.ports import (
    Begun,
    BlobHandle,
    EffectResult,
    Failure,
    JsonObject,
    Plan,
    ToolResult,
)
from tests.builtin_kit import tools_on
from tests.sqlite.helpers import run
from tests.sqlite.test_retention import Store, mark
from tests.store_samples import DONE, action

OLD = b"Made-up words a command removed.\n"
OLD_HASH = hashlib.sha256(OLD).hexdigest()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "store")


def commanded(store: Store, tmp_path: Path) -> JsonObject:
    """Give the recipe of a command that removed a file, copied into the store."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.txt").write_bytes(OLD)
    tools = tools_on(work.resolve(), blobs=store.blobs, copies=True)
    plan = Plan(target=".", probe=None, undo=None)
    result = run(tools.apply("shell", {"command": "rm a.txt"}, plan))
    assert isinstance(result, ToolResult) and result.undo is not None
    return result.undo


def finished(store: Store, session_id: str, recipe: JsonObject) -> None:
    store.append(session_id, mark("run_started"), mark("run_end"))
    begun = run(store.ledger.begin(action(session_id), None, None))
    assert isinstance(begun, Begun)
    result = EffectResult("done", DONE.output, undo=recipe)
    assert run(store.ledger.finish(begun.effect.effect_id, result)) is None


def swept(store: Store) -> set[str]:
    in_use = hashes_in_use(store.connection)
    in_copies = run(hashes_in_copies(store.connection, store.blobs))
    assert not isinstance(in_use, Failure) and not isinstance(in_copies, Failure)
    store.clock.wall += timedelta(hours=2)
    assert not isinstance(store.blobs.remove_unused(in_use | in_copies), Failure)
    return {path.name for path in (store.folder / "blobs").iterdir()}


def test_the_sweep_keeps_the_files_a_saved_command_s_copy_lists(
    store: Store, tmp_path: Path
) -> None:
    finished(store, "sess-a", commanded(store, tmp_path))
    in_copies = run(hashes_in_copies(store.connection, store.blobs))
    assert in_copies == frozenset({OLD_HASH})
    assert OLD_HASH in swept(store)


def test_once_its_session_is_deleted_the_copy_s_files_go(
    store: Store, tmp_path: Path
) -> None:
    finished(store, "sess-a", commanded(store, tmp_path))
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert OLD_HASH not in swept(store)


def test_an_export_copies_the_files_a_command_s_copy_lists(
    store: Store, tmp_path: Path
) -> None:
    recipe = commanded(store, tmp_path)
    finished(store, "sess-a", recipe)
    report = store.export("sess-a", tmp_path / "out")
    assert not isinstance(report, Failure), report
    assert OLD_HASH in report.blobs
    assert (tmp_path / "out" / "blobs" / OLD_HASH).read_bytes() == OLD
    # The two manifests go too, as the recipe's row names them.
    for side in ("before", "after"):
        manifest = recipe[side]
        assert isinstance(manifest, dict)
        assert (tmp_path / "out" / "blobs" / str(manifest["sha256"])).exists()


def test_a_manifest_the_store_no_longer_has_lists_nothing(
    store: Store, tmp_path: Path
) -> None:
    recipe = commanded(store, tmp_path)
    before = recipe["before"]
    assert isinstance(before, dict)
    (store.folder / "blobs" / str(before["sha256"])).unlink()
    assert run(listed_blobs(store.blobs, recipe)) == ()
    finished(store, "sess-a", recipe)
    assert run(hashes_in_copies(store.connection, store.blobs)) == frozenset()


def test_a_recipe_of_another_kind_lists_nothing(store: Store, tmp_path: Path) -> None:
    recipe = commanded(store, tmp_path)
    assert run(listed_blobs(store.blobs, recipe)) != ()
    other: JsonObject = {**recipe, "kind": "restore_file"}
    assert run(listed_blobs(store.blobs, other)) == ()


def test_a_store_that_fails_stops_the_list(store: Store, tmp_path: Path) -> None:
    recipe = commanded(store, tmp_path)

    class Down:
        async def get(self, handle: BlobHandle) -> bytes | Failure:
            return Failure(
                kind="unavailable",
                effect="none",
                message="The made-up store is down.",
                source="test",
            )

    # Down has only the one method a list calls, so it is not a whole store.
    listed = run(listed_blobs(Down(), recipe))  # type: ignore[arg-type]
    assert isinstance(listed, Failure) and listed.kind == "unavailable"


def test_each_session_with_an_effect_begun_and_not_finished_is_named(
    store: Store,
) -> None:
    assert sessions_running(store.connection) == ()
    begun = run(store.ledger.begin(action("sess-b"), None, None))
    assert isinstance(begun, Begun)
    assert not isinstance(
        run(store.ledger.begin(action("sess-a"), None, None)), Failure
    )
    assert sessions_running(store.connection) == ("sess-a", "sess-b")
    assert run(store.ledger.finish(begun.effect.effect_id, DONE)) is None
    assert sessions_running(store.connection) == ("sess-a",)


@pytest.mark.parametrize("size", ["3", 3.0, True, None])
def test_a_value_whose_size_is_not_a_whole_number_is_no_handle(size: object) -> None:
    fields = {"sha256": OLD_HASH, "media_type": "text/plain"}
    assert handle_of({**fields, "size": 3}) == BlobHandle(OLD_HASH, 3, "text/plain")
    assert handle_of({**fields, "size": size}) is None
