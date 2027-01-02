"""What older code saved as `private` is still kept on this Mac, in every table."""

import asyncio
import json
import sqlite3
from pathlib import Path

from lamplighter.adapters.sqlite import (
    SqliteDeletedStore,
    SqliteEventLog,
    SqliteInbox,
    SqliteSessionSearch,
)
from lamplighter.adapters.sqlite.database import LAYOUT_VERSION
from lamplighter.core import UPCASTERS
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    Accepted,
    Failure,
    JsonObject,
    NewEvent,
    ThingName,
    inbound_event_id,
    saved_json,
)
from tests.artifact_kit import ARTIFACT, open_world, text
from tests.sqlite.helpers import AT, opened, run
from tests.store_samples import inbound

OTHER = "a-000000000002"
LIMIT = 200_000


def with_the_old_columns(connection: sqlite3.Connection) -> None:
    """Take the store back to the layout before the name changed."""
    for table in ("artifacts", "deleted_things"):
        connection.execute(f"ALTER TABLE {table} RENAME COLUMN kept_here TO private")
    connection.execute(f"PRAGMA user_version = {LAYOUT_VERSION - 1}")
    connection.commit()


def test_an_older_store_keeps_what_was_private(tmp_path: Path) -> None:
    world = open_world(tmp_path)
    world.make(text(1, "Bread"))
    world.make(text(2, "Jam"), artifact_id=OTHER)
    c = world.connection
    c.execute("UPDATE artifacts SET kept_here = 1 WHERE artifact_id = ?", (ARTIFACT,))
    for name, kept in (("fold-kept", 1), ("fold-open", 0)):
        c.execute(
            "INSERT INTO deleted_things"
            " (kind, thing_id, title, kept_here, deleted_at, emptied_at, kept, v)"
            " VALUES ('folder', ?, 'Made up', ?, ?, NULL, '{}', 1)",
            (name, kept, AT),
        )
    with_the_old_columns(c)
    c.close()

    again = open_world(tmp_path)
    version = again.connection.execute("PRAGMA user_version").fetchone()
    assert version == (LAYOUT_VERSION,)
    assert again.now(ARTIFACT).head.kept_here
    assert not again.now(OTHER).head.kept_here
    # A run that isn't kept is given the other alone, as before.
    seen = run(again.library.all(False))
    assert not isinstance(seen, Failure)
    assert [head.artifact_id for head in seen] == [OTHER]
    deleted = SqliteDeletedStore(again.connection)
    for name, kept in (("fold-kept", True), ("fold-open", False)):
        thing = run(deleted.get(ThingName("folder", name)))
        assert thing is not None and not isinstance(thing, Failure)
        assert thing.kept_here is kept


def test_a_chat_of_a_run_saved_as_private_is_found_as_kept(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    log = SqliteEventLog(connection, UPCASTERS, LIMIT)
    for session, private in (("sess-kept", True), ("sess-open", False)):
        message = inbound_event_id("mac", f"n-{session}")
        said: JsonObject = {"text": f"the budget of {session}", "outside": False}
        events = [
            NewEvent(USER_MESSAGE, 4, said, AT, event_id=message),
            NewEvent(RUN_STARTED, 4, {"private": private}, AT, run_id="r-1"),
        ]
        assert run(log.append(session, events, 0)) == 2
        stream = run(log.read(session, 0))
        assert not isinstance(stream, Failure)
        assert stream[-1].payload["kept_here"] is private
    search = SqliteSessionSearch(connection)
    found = asyncio.run(search.texts(("budget",), 10))
    assert not isinstance(found, Failure)
    assert {hit.session_id: (hit.kept_here, hit.once_kept) for hit in found} == {
        "sess-kept": (True, True),
        "sess-open": (False, False),
    }


def test_a_message_waiting_since_before_is_still_kept_here(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    inbox = SqliteInbox(connection, LIMIT)
    assert isinstance(run(inbox.accept(inbound())), Accepted)
    ((saved,),) = connection.execute("SELECT inbound FROM inbox").fetchall()
    older = json.loads(saved)
    del older["kept_here"]
    older["private"] = True
    connection.execute("UPDATE inbox SET inbound = ?", (saved_json(older),))
    connection.commit()
    waiting = run(inbox.pending())
    assert not isinstance(waiting, Failure)
    assert [entry.inbound.kept_here for entry in waiting] == [True]
