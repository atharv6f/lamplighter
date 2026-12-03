"""Tests that a chat and the service carry on an undo cut off after your yes."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import FakeCompensator
from lamplighter.adapters.sqlite import open_read_only
from lamplighter.app.chat import Connectors
from lamplighter.app.service import run_service
from lamplighter.ports import Failure
from tests.pending_undo_kit import (
    DELETE_NOTE,
    OLD,
    pending_connector_undo,
    pending_undo,
)
from tests.service_kit import ended, served, stop_politely, until
from tests.terminal_kit import typed
from tests.test_chat_command import chat_with, config_in
from tests.tooling_kit import with_connectors

SESSION = "sess-a"


def types_in_log(store: Path) -> list[str]:
    """Give the types of the session's events, read straight from the store file.

    It reads with SQL, not the event log, so the service's test can look
    from inside its own event loop.
    """
    connection = open_read_only(store / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    try:
        rows = connection.execute(
            "SELECT type FROM events WHERE session_id = ? ORDER BY seq", (SESSION,)
        ).fetchall()
    finally:
        connection.close()
    return [str(row[0]) for row in rows]


def test_a_chat_on_the_session_carries_the_undo_on(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    path = pending_undo(config, SESSION)

    code, _, errors = chat_with(tmp_path, typed(b""), session=SESSION)

    assert (code, errors) == (0, "")
    assert path.read_bytes() == OLD
    assert types_in_log(Path(config.store.dir))[-1] == "effects_undone"


def test_the_service_carries_the_undo_on_at_its_start(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = pending_undo(made.config, SESSION)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: path.read_bytes() == OLD, "put a.txt back")
        await until(
            lambda: "effects_undone" in types_in_log(made.folder), "save the end"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert types_in_log(made.folder)[-1] == "effects_undone"


def test_a_chat_makes_up_for_a_connector_change_through_its_connectors(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    pending_connector_undo(config, SESSION)
    fake = FakeCompensator({"notes": ["delete_note"]})

    code, _, errors = chat_with(
        tmp_path, typed(b""), session=SESSION, connectors=Connectors(compensator=fake)
    )

    assert (code, errors) == (0, "")
    assert fake.calls == [DELETE_NOTE]
    assert types_in_log(Path(config.store.dir))[-1] == "effects_undone"


def test_the_service_makes_up_for_a_connector_change_at_its_start(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    pending_connector_undo(made.config, SESSION)
    fake = FakeCompensator({"notes": ["delete_note"]})
    tooling = with_connectors(made.parts.tooling, Connectors(compensator=fake))
    parts = dataclasses.replace(made.parts, tooling=tooling)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until(
            lambda: "effects_undone" in types_in_log(made.folder), "save the end"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert fake.calls == [DELETE_NOTE]
