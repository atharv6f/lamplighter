"""The connectors' parts as a start wires them: what was found changed is taken up."""

import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.chat import Connectors
from lamplighter.app.connector_changed import (
    LiveRead,
    changed_path,
    keep_changed,
    read_changed,
)
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.link import OwnParts
from lamplighter.app.link.wire_connectors import ConnectorParts, wire_connectors
from lamplighter.app.service import RunningService
from lamplighter.core import GrantedSet
from tests.fake_clock import START
from tests.link.test_wire_jobs import sources_on
from tests.owner_link.own_parts import no_connector_sources
from tests.test_connector_file import HTTP_FILE

# A saved time keeps milliseconds and no more.
READ_AT = START.replace(microsecond=345_000)
FOUND = LiveRead("a revision", {"list_notes": {"name": "list_notes"}}, READ_AT)


async def _built() -> None:
    return None


def _granted(server: str) -> GrantedSet:
    return GrantedSet(f"{server}.notes", "Made-up notes.", (f"{server}__find",))


def _service(connectors: Connectors) -> RunningService:
    # All the connectors' wire takes from the running service.
    parts = SimpleNamespace(
        connectors_changed=_built,
        sign_in_seen=lambda: None,
        connectors=lambda: connectors,
    )
    return cast(RunningService, parts)


SERVICE = _service(Connectors())


def _store(tmp_path: Path) -> str:
    return str(tmp_path / "store")


def _started(tmp_path: Path, service: RunningService | None) -> ConnectorParts:
    sources = sources_on(tmp_path, InMemoryJobLedger(), service)
    config = sources.config
    context = dataclasses.replace(config.context, own_dir=str(tmp_path / "own"))
    store = dataclasses.replace(config.store, dir=_store(tmp_path))
    found = wire_connectors(
        dataclasses.replace(
            sources,
            config=dataclasses.replace(config, context=context, store=store),
            built=OwnParts([no_connector_sources()]),
        )
    )
    assert found is not None
    return found


@pytest.mark.parametrize("service", [SERVICE, None], ids=["service", "reader"])
def test_a_start_takes_up_what_was_found_changed(
    tmp_path: Path, service: RunningService | None
) -> None:
    own = mapping_path(str(tmp_path / "own"), "notes")
    own.parent.mkdir(parents=True)
    own.write_text(HTTP_FILE)
    # One of a server whose file you deleted, and one of a name no server has.
    own.with_name("Not-A-Name.toml").write_text(HTTP_FILE)
    for name in ("notes", "gone", "Not-A-Name"):
        keep_changed(_store(tmp_path), name, FOUND)
    assert _started(tmp_path, service).live == {"notes": FOUND}


def test_the_service_keeps_a_change_and_the_reader_writes_nothing(
    tmp_path: Path,
) -> None:
    _started(tmp_path, None).keep("notes", FOUND)
    assert not changed_path(_store(tmp_path), "notes").exists()
    _started(tmp_path, SERVICE).keep("notes", FOUND)
    assert read_changed(_store(tmp_path), "notes") == FOUND
    _started(tmp_path, None).keep("notes", None)
    assert read_changed(_store(tmp_path), "notes") == FOUND


def test_a_run_is_given_no_tool_of_an_account_that_is_held_back(
    tmp_path: Path,
) -> None:
    held_back = HeldBackNotices()
    held_back.send_to(lambda text: None)
    both = (_granted("notes"), _granted("mail"))
    service = _service(Connectors(both, held_back=held_back))
    given = _started(tmp_path, service).given
    assert [each.server for each in given()] == ["notes", "mail"]
    # The server changed a tool while the service ran.
    held_back.say("mail", "mail is held back")
    assert [each.server for each in given()] == ["notes"]
    # The reader starts no run, so it has nothing to give one.
    assert _started(tmp_path, None).given() == ()
