"""Contract tests for ChangesMade: what was changed in your accounts, newest first.

The SQLite adapter is the only one. Effects are written through the effect
ledger, as a run writes them, and the chats' events through the log.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteChangesMade,
    SqliteEffectLedger,
    SqliteEventLog,
)
from lamplighter.core.event_types import PRIVACY_CHANGED, READ_VERSION
from lamplighter.ports import (
    RUN_STARTED,
    ActChange,
    ActionClass,
    Begun,
    ChangesMade,
    EffectLedger,
    EffectResult,
    EventLog,
    Failure,
    JsonObject,
    MadeChange,
    NewEvent,
    Outcome,
    SideLogEvents,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, made_error, opened, run
from tests.store_samples import (
    DID_NOT_HAPPEN,
    DONE,
    FAILED,
    HAPPENED,
    TIMED_OUT,
    action,
)

LIMIT = 64 * 1024
DRAFT = "gmail2__create_draft"


@dataclass
class World:
    """The ledger, the log and the read of changes on one file."""

    ledger: EffectLedger
    log: EventLog
    acts: SqliteActStore
    changes: ChangesMade
    made: int = 0

    def change(
        self,
        tool: str = DRAFT,
        result: EffectResult | None = DONE,
        outcome: Outcome | None = None,
        session: str = "sess-a",
        action_class: ActionClass = "compensable",
    ) -> MadeChange:
        """Write one change of its own, as far as it got."""
        self.made += 1
        args: JsonObject = {"to": f"person-{self.made}@larkspur.example"}
        asked = replace(
            action(session, reply_seq=self.made),
            tool=tool,
            args=args,
            action_class=action_class,
        )
        begun = run(self.ledger.begin(asked, None, None))
        assert isinstance(begun, Begun), begun
        effect = begun.effect.effect_id
        if result is not None:
            assert run(self.ledger.finish(effect, result)) is None
        if outcome is not None:
            assert run(self.ledger.resolve(effect, outcome)) is None
        return MadeChange(tool, args)

    def ran(self, session: str, private: bool) -> None:
        """Save that a run of the session started, private or not."""
        held = run(self.log.read(session, 0))
        assert not isinstance(held, Failure), held
        event = NewEvent(
            RUN_STARTED, READ_VERSION[RUN_STARTED], {"private": private}, AT
        )
        assert not isinstance(
            run(self.log.append(session, [event], len(held))), Failure
        )

    def set_private(self, session: str, to: bool) -> None:
        """Save your turning Private on or off in the session's side log."""
        payload: JsonObject = {"session": session, "to": to, "client": "Made-up"}
        event = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], payload, AT)
        change = ActChange(side_logs=(SideLogEvents(session, (event,)),))
        assert not isinstance(run(self.acts.save(None, change)), Failure)

    def newest(
        self, *accounts: str, private: bool = False, limit: int = 50
    ) -> tuple[MadeChange, ...]:
        found = run(self.changes.newest(accounts, private, limit))
        assert not isinstance(found, Failure), found
        return found


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    yield World(
        SqliteEffectLedger(connection, clock, LIMIT),
        SqliteEventLog(connection, {}, LIMIT),
        SqliteActStore(connection, clock, LIMIT),
        SqliteChangesMade(connection),
    )
    connection.close()


def test_changes_come_newest_first_up_to_the_limit(world: World) -> None:
    first, second, third = world.change(), world.change(), world.change()
    assert world.newest("gmail2") == (third, second, first)
    assert world.newest("gmail2", limit=2) == (third, second)


def test_only_the_accounts_asked_for_are_read(world: World) -> None:
    work = world.change("gmail2__create_draft")
    home = world.change("gmail__create_draft")
    world.change("gmail20__create_draft")
    world.change("write_file")
    assert world.newest("gmail2") == (work,)
    assert world.newest("gmail", "gmail2") == (home, work)
    assert world.newest("slack") == ()


def test_only_a_change_known_to_be_made_is_given(world: World) -> None:
    world.change(result=None)
    world.change(result=FAILED)
    world.change(result=TIMED_OUT, outcome=DID_NOT_HAPPEN)
    world.change("gmail2__search_threads", action_class="read")
    settled = world.change(result=TIMED_OUT, outcome=HAPPENED)
    assert world.newest("gmail2") == (settled,)


def test_a_change_put_back_is_left_out(world: World) -> None:
    kept, back = world.change(), world.change()
    effects = run(world.ledger.effects_of("sess-a"))
    assert not isinstance(effects, Failure)
    first, second = effects
    assert run(world.ledger.mark_undone(second.effect_id, first.effect_id)) is None
    assert back not in world.newest("gmail2")
    assert world.newest("gmail2") == (kept,)


def test_a_private_chat_s_change_is_given_to_private_ones_alone(world: World) -> None:
    for session, was in (("sess-a", True), ("sess-b", False), ("sess-c", False)):
        world.ran(session, was)
    in_private = world.change(session="sess-a")
    open_one = world.change(session="sess-b")
    turned = world.change(session="sess-c")
    # Private once is private here for good, and so is one you made private since.
    world.set_private("sess-a", False)
    world.set_private("sess-c", True)
    assert world.newest("gmail2") == (open_one,)
    assert world.newest("gmail2", private=True) == (turned, open_one, in_private)


class _Unread:
    """A connection to a disk that gives nothing back."""

    in_transaction = False

    def execute(self, sql: str, parameters: object = ()) -> sqlite3.Cursor:
        del sql, parameters
        code, name = sqlite3.SQLITE_IOERR, "SQLITE_IOERR"
        raise made_error(sqlite3.OperationalError, code, name, "disk I/O error")


def test_a_store_that_cannot_be_read_is_a_failure() -> None:
    broken = SqliteChangesMade(cast(sqlite3.Connection, _Unread()))
    found = run(broken.newest(["gmail"], False, 5))
    assert isinstance(found, Failure)
