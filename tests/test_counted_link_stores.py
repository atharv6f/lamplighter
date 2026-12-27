"""The counting wrappers of the owner link's stores count every call by a known name.

A kill test can land only at a call the counter names and `points_of`
knows, so each method of each new store is called once here.
"""

from pathlib import Path

from lamplighter.adapters import FakeProofs, StoreKeyFolder, made_up_signature
from lamplighter.adapters.in_memory import InMemoryKeyFile
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteFolderStore,
    SqliteMissedRunSearch,
    SqliteOperationStore,
    SqlitePutOffStore,
    SqliteSessionSearch,
)
from lamplighter.ports import (
    ActChange,
    ActStore,
    Anchor,
    FolderStore,
    KeyFile,
    MissedRunSearch,
    OperationEnd,
    OperationStart,
    OperationStore,
    ProofCheck,
    PutOffStore,
    SavedAct,
    SessionSearch,
)
from tests.crash_points import points_of
from tests.fake_clock import FakeClock
from tests.port_counter import (
    CountedActs,
    CountedAnchor,
    CountedFolders,
    CountedKeyFile,
    CountedMissedRunSearch,
    CountedOperations,
    CountedProofs,
    CountedPutOff,
    CountedSessionSearch,
    Counter,
)
from tests.sqlite.helpers import AT, opened, run

LATER = "2026-11-26T07:40:00.000Z"


def test_each_call_of_the_link_s_stores_is_counted_by_its_point(
    tmp_path: Path,
) -> None:
    connection = opened(tmp_path / "state.db")
    counter = Counter()
    acts: ActStore = CountedActs(
        SqliteActStore(connection, FakeClock(), 2_000), counter
    )
    operations: OperationStore = CountedOperations(
        SqliteOperationStore(connection, 2_000), counter
    )
    folders: FolderStore = CountedFolders(SqliteFolderStore(connection), counter)
    put_off: PutOffStore = CountedPutOff(SqlitePutOffStore(connection), counter)
    proofs: ProofCheck = CountedProofs(FakeProofs("key"), counter)
    search: SessionSearch = CountedSessionSearch(
        SqliteSessionSearch(connection), counter
    )
    missed: MissedRunSearch = CountedMissedRunSearch(
        SqliteMissedRunSearch(connection), counter
    )
    anchor: Anchor = CountedAnchor(StoreKeyFolder(tmp_path), counter)
    key_file: KeyFile = CountedKeyFile(InMemoryKeyFile(), counter)
    act = SavedAct("req-1", "memory.test", "a" * 64, {}, AT)
    start = OperationStart("op-1", "memory.test", AT, {})
    assert isinstance(run(acts.save(act, ActChange(operations=(start,)))), int)
    assert isinstance(
        run(acts.note(SavedAct("req-2", "job.pause", "b" * 64, {}, AT))), int
    )
    assert run(acts.find("req-1")) == act
    assert run(acts.drop_before(AT)) == 0
    assert run(operations.progress("op-1", 1, 2, "Half way.")) is None
    assert (
        run(operations.end("op-1", OperationEnd("done", LATER, {"ok": True}))) is None
    )
    assert run(operations.fail_running(LATER)) == 0
    assert run(operations.get("op-1")) is not None
    assert run(operations.all()) != ()
    assert run(operations.drop_ended_before(AT)) == 0
    assert run(folders.all()) == ()
    assert run(put_off.after(AT)) == ()
    assert proofs.signed("key", made_up_signature("key", "yes"), "yes")
    assert run(search.names(["trip"], 1)) == ()
    assert run(search.texts(["trip"], 1)) == ()
    assert run(search.open_texts(["trip"], 1)) == ()
    assert run(missed.missed(["trip"], 1)) == ()
    assert anchor.kind == "store"
    assert run(anchor.read()).keys == ()
    assert run(key_file.write(())) is None
    assert run(key_file.read()) == ()
    connection.close()
    assert {name: points_of(name) for name in counter.names} == {
        "acts.save": ("acts.save",),
        "acts.note": ("acts.note",),
        "acts.find": (),
        "acts.drop_before": ("acts.drop_before",),
        "operations.progress": ("operations.progress",),
        "operations.end": ("operations.end",),
        "operations.fail_running": ("operations.fail_running",),
        "operations.drop_ended_before": ("operations.drop_ended_before",),
        "operations.get": (),
        "operations.all": (),
        "folders.all": (),
        "put_off.after": (),
        "proofs.signed": (),
        "search.names": (),
        "search.texts": (),
        "search.open_texts": (),
        "missed.missed": (),
        "anchor.read": (),
        "keys.write": ("keys.write",),
        "keys.read": (),
    }
