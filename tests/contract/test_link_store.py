"""The promises of LinkStore, against every store of links.

A link is written with the event that makes it, so each test saves events
through the act store, as the service does.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog, SqliteLinkStore
from lamplighter.adapters.sqlite.link_store import set_links
from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    USER_MESSAGE,
    AboutThing,
    ActChange,
    ActStore,
    Failure,
    LinksSet,
    LinkStore,
    NewEvent,
    SavedAct,
    SentLink,
    SideLogEvents,
    ThingLink,
    ThingName,
    inbound_event_id,
)
from lamplighter.ports.json_value import JsonValue
from tests.deleted_kit import session_delete
from tests.fake_clock import FakeClock
from tests.run_history import inbound
from tests.sqlite.helpers import AT, failure_of, opened, run

GARDEN = ThingName("folder", "fold-1")
TRIPS = ThingName("folder", "fold-2")


@dataclass
class World:
    """The act store that saves events, and the store that reads links."""

    acts: ActStore
    links: LinkStore
    connection: sqlite3.Connection

    def file(self, chat: str, **payload: JsonValue) -> None:
        """Save a `session_named` of the chat."""
        saved = run(
            self.acts.save(None, ActChange(side_logs=(named(chat, **payload),)))
        )
        assert not isinstance(saved, Failure), saved

    def into(self, thing: ThingName) -> list[str]:
        """Give the id of each thing linked to this one, in order."""
        found = run(self.links.linked_to(thing))
        assert not isinstance(found, Failure), found
        return [link.source.id for link in found]


def named(chat: str, **payload: JsonValue) -> SideLogEvents:
    version = READ_VERSION[SESSION_NAMED]
    event = NewEvent(SESSION_NAMED, version, {"session": chat, **payload}, AT)
    return SideLogEvents(chat, (event,))


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000),
        SqliteLinkStore(connection),
        connection,
    )
    connection.close()


def test_a_chat_filed_in_a_folder_is_linked_to_it(world: World) -> None:
    world.file("sess-a", folder="fold-1")
    link = ThingLink(ThingName("chat", "sess-a"), "in", GARDEN, AT)
    assert run(world.links.linked_to(GARDEN)) == (link,)
    assert world.into(TRIPS) == []


def test_new_links_take_the_place_of_the_ones_there_were(world: World) -> None:
    world.file("sess-b", folder="fold-1")
    world.file("sess-a", folder="fold-1")
    # Named with no folder, a chat stays where it is.
    world.file("sess-b", name="Beans")
    assert world.into(GARDEN) == ["sess-b", "sess-a"]
    world.file("sess-b", folder="fold-2")
    world.file("sess-a", folder=None)
    assert (world.into(GARDEN), world.into(TRIPS)) == ([], ["sess-b"])


def test_links_on_one_part_leave_those_on_another(world: World) -> None:
    first, second = (ThingName("chat", "sess-a", part=part) for part in ("1", "2"))
    # A link leads to a chat as it was, and so to the chat.
    then = ThingName("chat", "sess-b", at=7)
    for links in (
        LinksSet(first, "in", (then,), AT),
        LinksSet(second, "in", (then,), AT),
        LinksSet(first, "in", (GARDEN,), AT),
    ):
        set_links(world.connection, links)
    found = run(world.links.linked_to(ThingName("chat", "sess-b")))
    assert found == (ThingLink(second, "in", then, AT),)
    assert world.into(GARDEN) == ["sess-a"]


def test_a_message_leads_to_what_it_links_and_what_it_is_about(world: World) -> None:
    linked = (
        SentLink("chat", "sess-b", "Beans", "Made up.", False, at=7),
        SentLink("fact", "m-0123456789ab", "Tea", "Tea is green.", False),
    )
    message = replace(
        inbound("m1", "And now?", "sess-a"),
        links=linked,
        about=AboutThing("job", "notes"),
    )
    log = SqliteEventLog(world.connection, {}, 2_000)
    first = NewEvent("note", 1, {"text": "made up"}, AT)
    version = READ_VERSION[USER_MESSAGE]
    payload = user_message_payload(message)
    own_id = inbound_event_id(message.channel, message.native_id)
    said = NewEvent(USER_MESSAGE, version, payload, AT, event_id=own_id)
    assert not isinstance(run(log.append("sess-a", [first, said], 0)), Failure)
    source = ThingName("chat", "sess-a", part="2")
    chat, fact = ThingName("chat", "sess-b", at=7), ThingName("fact", linked[1].id)
    job = ThingName("job", "notes")
    assert run(world.links.linked_to(chat)) == (ThingLink(source, "used", chat, AT),)
    assert run(world.links.linked_to(fact)) == (ThingLink(source, "used", fact, AT),)
    assert run(world.links.linked_to(job)) == (ThingLink(source, "about", job, AT),)


def test_a_save_that_fails_leaves_no_link(world: World) -> None:
    act = SavedAct("req-1", "session.file", "a" * 64, {}, AT)
    assert isinstance(run(world.acts.save(act, ActChange())), int)
    other = SavedAct("req-1", "session.file", "b" * 64, {}, AT)
    change = ActChange(side_logs=(named("sess-a", folder="fold-1"),))
    assert failure_of(run(world.acts.save(other, change))).kind == "conflict"
    missing = ActChange(
        side_logs=(named("sess-a", folder="fold-1"),),
        restore=(ThingName("folder", "fold-9"),),
    )
    assert failure_of(run(world.acts.save(None, missing))).kind == "conflict"
    assert world.into(GARDEN) == []


def test_a_deleted_chat_has_no_links_and_those_to_it_stay(world: World) -> None:
    log = SqliteEventLog(world.connection, {}, 2_000)
    run(log.append("sess-a", [NewEvent("note", 1, {"text": "made up"}, AT)], 0))
    world.file("sess-a", folder="fold-1")
    world.file("sess-b", folder="fold-2")
    gone = ThingName("chat", "sess-a")
    set_links(
        world.connection,
        LinksSet(ThingName("chat", "sess-b", part="1"), "in", (gone,), AT),
    )
    delete = ActChange(delete=session_delete("sess-a"))
    assert not isinstance(run(world.acts.save(None, delete)), Failure)
    assert (world.into(GARDEN), world.into(gone)) == ([], ["sess-b"])


def test_the_links_that_lead_away_from_a_thing_are_its_own(world: World) -> None:
    world.file("sess-a", folder="fold-1")
    world.file("sess-b", folder="fold-2")
    # A message's link leads away from that message, not from its whole chat.
    message = ThingName("chat", "sess-a", part="1")
    set_links(
        world.connection,
        LinksSet(message, "used", (ThingName("chat", "sess-b"),), AT),
    )
    link = ThingLink(ThingName("chat", "sess-a"), "in", GARDEN, AT)
    assert run(world.links.linked_from(ThingName("chat", "sess-a"))) == (link,)
    assert run(world.links.linked_from(GARDEN)) == ()
