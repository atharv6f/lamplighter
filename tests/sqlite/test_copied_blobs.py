"""The blobs a command's copy lists: kept by the sweep, copied by an export."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.sqlite import (
    export_session,
    hashes_in_copies,
    hashes_in_use,
    sessions_running,
)
from lamplighter.adapters.sqlite.copied_blobs import listed_blobs
from lamplighter.adapters.sqlite.saved_handle import handle_of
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


def test_the_copy_s_files_stay_while_its_session_can_come_back(
    store: Store, tmp_path: Path
) -> None:
    finished(store, "sess-a", commanded(store, tmp_path))
    assert isinstance(store.delete("sess-a"), int)
    assert OLD_HASH in swept(store)
    assert isinstance(store.empty("sess-a"), int)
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


def test_a_manifest_the_store_cannot_read_stops_the_list(
    store: Store, tmp_path: Path
) -> None:
    # A folder in its place: the store gives `fatal`, which may pass, not damage.
    recipe = commanded(store, tmp_path)
    before = recipe["before"]
    assert isinstance(before, dict)
    path = store.folder / "blobs" / str(before["sha256"])
    path.unlink()
    path.mkdir()
    listed = run(listed_blobs(store.blobs, recipe))
    assert isinstance(listed, Failure) and listed.kind == "fatal"
    finished(store, "sess-a", recipe)
    in_copies = run(hashes_in_copies(store.connection, store.blobs))
    assert isinstance(in_copies, Failure)
    exported = store.export("sess-a", tmp_path / "out")
    assert isinstance(exported, Failure) and exported.kind == "fatal"


def test_a_saved_recipe_that_is_not_json_is_damage(store: Store) -> None:
    begun = run(store.ledger.begin(action("sess-a"), None, None))
    assert isinstance(begun, Begun)
    store.connection.execute(
        "UPDATE effects SET undo = 'not json' WHERE effect_id = ?",
        (begun.effect.effect_id,),
    )
    in_copies = run(hashes_in_copies(store.connection, store.blobs))
    assert isinstance(in_copies, Failure) and in_copies.kind == "fatal"


def test_a_file_already_kept_is_renewed_by_the_next_copy(
    store: Store, tmp_path: Path
) -> None:
    # An old copy of the bytes that no row names, as a deleted session leaves.
    store.put(OLD)
    store.clock.wall += timedelta(hours=2)
    recipe = commanded(store, tmp_path)
    # The command's row is not finished, so no row names its copy yet.
    in_use = hashes_in_use(store.connection)
    assert not isinstance(in_use, Failure)
    assert not isinstance(store.blobs.remove_unused(in_use), Failure)
    assert run(listed_blobs(store.blobs, recipe)) != ()
    assert (store.folder / "blobs" / OLD_HASH).exists()


def test_an_export_leaves_out_a_listed_file_the_store_lost(
    store: Store, tmp_path: Path
) -> None:
    finished(store, "sess-a", commanded(store, tmp_path))
    (store.folder / "blobs" / OLD_HASH).unlink()
    report = store.export("sess-a", tmp_path / "out")
    assert not isinstance(report, Failure), report
    assert (report.blobs_gone, OLD_HASH in report.blobs) == ((OLD_HASH,), False)
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["blobs_gone"] == [OLD_HASH]


def test_an_export_stops_at_a_listed_file_the_store_cannot_read(
    store: Store, tmp_path: Path
) -> None:
    finished(store, "sess-a", commanded(store, tmp_path))
    path = store.folder / "blobs" / OLD_HASH
    path.unlink()
    path.mkdir()
    report = store.export("sess-a", tmp_path / "out")
    assert isinstance(report, Failure) and report.kind == "fatal"


def test_an_export_stops_when_a_copy_s_manifest_cannot_be_read_once(
    store: Store, tmp_path: Path
) -> None:
    recipe = commanded(store, tmp_path)
    finished(store, "sess-a", recipe)
    before = recipe["before"]
    assert isinstance(before, dict)

    class FailsOnce(FileBlobStore):
        """The store, whose first read of the manifest fails as a busy drive may."""

        failed = False

        async def get(self, handle: BlobHandle) -> bytes | Failure:
            if handle.sha256 == before["sha256"] and not self.failed:
                self.failed = True
                return Failure("unavailable", "none", "Made-up busy drive.", "test")
            return await super().get(handle)

    blobs = FailsOnce(store.folder / "blobs", store.clock, 16_000_000)
    exported = run(
        export_session(store.connection, blobs, "sess-a", tmp_path / "out", store.clock)
    )
    assert isinstance(exported, Failure) and exported.kind == "unavailable"
