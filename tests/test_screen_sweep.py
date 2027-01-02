"""The screen's sweep: datasets holding a session deleted or made kept here go."""

import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app import screen_sweep
from lamplighter.app.screen_sweep import OpenStore, SweptStore, sweep_datasets
from lamplighter.ports import Event, EventLog, Failure
from tests.run_history import History
from tests.test_capture_sources import saved

KEPT = "1" * 64
DOOMED = "2" * 64
STORE = "/made-up/store"


def session(name: str, kept_here: bool = False) -> History:
    history = History(name)
    history.start(
        "A made-up question.", f"m-{name}", run_id=f"run-{name}", kept_here=kept_here
    )
    return history


def dataset(
    home: Path, dataset_id: str, sessions: Sequence[str], store: str = STORE
) -> Path:
    folder = home / "datasets" / dataset_id
    folder.mkdir(parents=True)
    manifest = {
        "sessions": list(sessions),
        "bench_trials": ["made-up-loose/t:2"],
        "store": store,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    (folder / "train.jsonl").write_text("made up\n")
    return folder


def adapter(home: Path, name: str, dataset_id: str) -> Path:
    folder = home / "adapters" / name
    (folder / "adapter").mkdir(parents=True)
    manifest = {"base": "3" * 64, "dataset": dataset_id, "job": "screen-made-up"}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    return folder


def manifest_of(folder: Path) -> dict[str, object]:
    return json.loads((folder / "manifest.json").read_text())


class Opens:
    """Opens a made-up store, and notes each open and close."""

    def __init__(self, log: EventLog) -> None:
        self.log = log
        self.opened = 0
        self.closed = 0

    def __call__(self) -> SweptStore | Failure:
        self.opened += 1
        return SweptStore(self.log, STORE, self.close)

    def close(self) -> None:
        self.closed += 1


def store(*histories: History) -> Opens:
    return Opens(asyncio.run(saved(*histories)))


def swept(open_store: OpenStore, home: Path) -> Failure | None:
    return asyncio.run(sweep_datasets(open_store, home))


def test_a_dataset_whose_sessions_are_all_kept_is_kept(tmp_path: Path) -> None:
    kept = dataset(tmp_path, KEPT, ["kitchen", "hall"])
    trained = adapter(tmp_path, "a" * 64, KEPT)
    before = manifest_of(trained)
    opens = store(session("kitchen"), session("hall"))
    assert swept(opens, tmp_path) is None
    assert kept.is_dir()
    assert manifest_of(trained) == before
    # The bench's trials are no sessions of yours, so they are not read.
    assert (opens.opened, opens.closed) == (1, 1)


def test_a_session_gone_from_the_store_deletes_its_dataset_and_stales_adapters(
    tmp_path: Path,
) -> None:
    dataset(tmp_path, KEPT, ["kitchen"])
    dataset(tmp_path, DOOMED, ["kitchen", "hall"])
    trained = adapter(tmp_path, "a" * 64, DOOMED)
    other = adapter(tmp_path, "b" * 64, KEPT)
    assert swept(store(session("kitchen")), tmp_path) is None
    assert sorted(p.name for p in (tmp_path / "datasets").iterdir()) == [KEPT]
    assert manifest_of(trained) == {
        "base": "3" * 64,
        "dataset": DOOMED,
        "job": "screen-made-up",
        "stale": True,
        "stale_why": "The session hall is no longer in your store.",
    }
    assert "stale" not in manifest_of(other)
    assert sorted(p.name for p in trained.iterdir()) == ["adapter", "manifest.json"]


def test_a_session_that_is_kept_here_now_deletes_its_dataset(tmp_path: Path) -> None:
    dataset(tmp_path, DOOMED, ["kitchen"])
    trained = adapter(tmp_path, "a" * 64, DOOMED)
    kitchen = session("kitchen")
    kitchen.end()
    kitchen.start("One kept here.", "m-2", run_id="run-2", kept_here=True)
    assert swept(store(kitchen), tmp_path) is None
    assert list((tmp_path / "datasets").iterdir()) == []
    assert (
        manifest_of(trained)["stale_why"]
        == "The session kitchen is kept on this Mac now."
    )


def test_a_store_that_fails_deletes_nothing(tmp_path: Path) -> None:
    doomed = dataset(tmp_path, DOOMED, ["kitchen"])
    trained = adapter(tmp_path, "a" * 64, DOOMED)

    class Failing(InMemoryEventLog):
        async def read(
            self, session_id: str, after_seq: int
        ) -> tuple[Event, ...] | Failure:
            return Failure("unavailable", "none", "A made-up store failure.", "test")

    opens = Opens(Failing({}, 1_000_000))
    failure = swept(opens, tmp_path)
    assert isinstance(failure, Failure)
    assert failure.message == "A made-up store failure."
    assert doomed.is_dir()
    assert "stale" not in manifest_of(trained)
    assert opens.closed == 1


def test_a_store_that_cannot_open_deletes_nothing(tmp_path: Path) -> None:
    doomed = dataset(tmp_path, DOOMED, ["kitchen"])
    refused = Failure("unavailable", "none", "No store here.", "test")
    assert swept(lambda: refused, tmp_path) == refused
    assert doomed.is_dir()


def test_with_no_dataset_the_store_is_never_opened(tmp_path: Path) -> None:
    (tmp_path / "datasets").mkdir()
    (tmp_path / "datasets" / ".DS_Store").write_text("made up")

    def never() -> SweptStore | Failure:
        raise AssertionError("no dataset needs the store")

    assert swept(never, tmp_path) is None
    assert swept(never, tmp_path / "no-screen-here") is None


def test_a_kill_after_the_stale_mark_leaves_work_the_next_sweep_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset(tmp_path, DOOMED, ["hall"])
    trained = adapter(tmp_path, "a" * 64, DOOMED)

    def killed(path: Path) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(screen_sweep.shutil, "rmtree", killed)
        with pytest.raises(KeyboardInterrupt):
            swept(store(), tmp_path)
    # Stale before the dataset went: the adapter can never outlive it unmarked.
    assert manifest_of(trained)["stale"] is True
    assert [p.name for p in (tmp_path / "datasets").iterdir()] == [f"{DOOMED}.tmp"]
    assert swept(store(), tmp_path) is None
    assert list((tmp_path / "datasets").iterdir()) == []


def test_a_stale_adapter_keeps_its_first_reason(tmp_path: Path) -> None:
    dataset(tmp_path, DOOMED, ["hall"])
    trained = adapter(tmp_path, "a" * 64, DOOMED)
    marked = {**manifest_of(trained), "stale": True, "stale_why": "A made-up reason."}
    (trained / "manifest.json").write_text(json.dumps(marked))
    assert swept(store(), tmp_path) is None
    assert manifest_of(trained) == marked


def test_a_dataset_whose_manifest_cannot_be_read_is_deleted(tmp_path: Path) -> None:
    kept = dataset(tmp_path, KEPT, ["kitchen"])
    broken = dataset(tmp_path, DOOMED, [])
    (broken / "manifest.json").write_text("not json")
    trained = adapter(tmp_path, "a" * 64, DOOMED)
    (tmp_path / "adapters" / "made-by-hand").mkdir()
    assert swept(store(session("kitchen")), tmp_path) is None
    assert [p.name for p in (tmp_path / "datasets").iterdir()] == [kept.name]
    reason = manifest_of(trained)["stale_why"]
    assert reason == "The manifest of its dataset could not be read."


def test_a_dataset_read_from_another_store_stops_the_sweep(tmp_path: Path) -> None:
    other = dataset(tmp_path, KEPT, ["kitchen"], store="/made-up/other-store")
    doomed = dataset(tmp_path, DOOMED, ["hall"])
    failure = swept(store(session("kitchen")), tmp_path)
    assert isinstance(failure, Failure)
    assert failure.message == (
        f"The dataset {KEPT} was read from the store at /made-up/other-store,"
        f" not the one at {STORE} these settings name. Run the command with"
        " that store's settings."
    )
    assert other.is_dir() and doomed.is_dir()


def test_what_a_kill_left_in_tmp_and_odd_entries_are_removed(tmp_path: Path) -> None:
    rows = tmp_path / "tmp" / "fit-made-up" / "data"
    rows.mkdir(parents=True)
    (rows / "train.jsonl").write_text("made up\n")
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    (datasets / f"{DOOMED}.tmp").write_text("made up")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (datasets / f"{KEPT}.tmp").symlink_to(outside)
    (datasets / "link").symlink_to(outside)
    assert swept(store(), tmp_path) is None
    assert list((tmp_path / "tmp").iterdir()) == []
    assert [p.name for p in datasets.iterdir()] == ["link"]
    assert outside.is_dir()


def test_a_dataset_that_names_no_store_is_deleted(tmp_path: Path) -> None:
    unnamed = dataset(tmp_path, DOOMED, ["kitchen"])
    manifest = manifest_of(unnamed)
    del manifest["store"]
    (unnamed / "manifest.json").write_text(json.dumps(manifest))
    trained = adapter(tmp_path, "a" * 64, DOOMED)
    assert swept(store(session("kitchen")), tmp_path) is None
    assert not unnamed.exists()
    assert manifest_of(trained)["stale"] is True


def test_a_manifest_that_fails_to_read_stops_the_sweep(tmp_path: Path) -> None:
    doomed = dataset(tmp_path, DOOMED, ["hall"])
    odd = dataset(tmp_path, KEPT, ["kitchen"])
    # Not missing and not bad JSON: an error that may pass, as a drive's.
    (odd / "manifest.json").unlink()
    (odd / "manifest.json").mkdir()
    failure = swept(store(session("kitchen")), tmp_path)
    assert isinstance(failure, Failure)
    assert failure.message.startswith(f"The manifest in {odd} cannot be read:")
    assert doomed.is_dir()


def test_an_adapter_manifest_that_fails_to_read_stops_before_the_delete(
    tmp_path: Path,
) -> None:
    doomed = dataset(tmp_path, DOOMED, ["hall"])
    odd = adapter(tmp_path, "a" * 64, DOOMED)
    (odd / "manifest.json").unlink()
    (odd / "manifest.json").mkdir()
    failure = swept(store(), tmp_path)
    assert isinstance(failure, Failure)
    assert doomed.is_dir()
