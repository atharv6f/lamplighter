"""The look-up as the wire builds it, on real stores: every kind has its reader."""

import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog
from lamplighter.app.link.wire_things import wire_things
from lamplighter.app.link.wiring import WIRES
from lamplighter.core import Thing
from lamplighter.ports import ActChange, FolderRow, ThingName
from tests.fake_clock import FakeClock
from tests.link.test_wire_jobs import sources_on
from tests.memory_kit import YOU, item
from tests.sqlite.helpers import AT, opened, run


def test_the_wired_look_up_reads_each_store_of_the_folder(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    fact = item()
    assert run(FileMemoryStore(tmp_path / "memory").put(fact, YOU)) is None
    acts = SqliteActStore(connection, FakeClock(), 200_000)
    change = ActChange(folders=(FolderRow("fold-1", "Trips", AT),))
    assert isinstance(run(acts.save(None, change)), int)
    sources = sources_on(tmp_path, InMemoryJobLedger(), None)
    stores = dataclasses.replace(
        sources.stores,
        connection=connection,
        log=SqliteEventLog(connection, {}, 200_000),
    )
    things = wire_things(dataclasses.replace(sources, stores=stores))
    for name, title in (
        (ThingName("fact", fact.id), fact.text),
        (ThingName("folder", "fold-1"), "Trips"),
    ):
        found = run(things.look(name, "you"))
        assert isinstance(found, Thing) and found.title == title
    for name in (ThingName("job", "gone"), ThingName("chat", "sess-gone")):
        assert run(things.look(name, "you")) is None
    connection.close()


def test_the_service_runs_the_wire_of_the_look_up() -> None:
    assert wire_things in WIRES
