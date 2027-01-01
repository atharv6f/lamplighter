"""The undo's calls on a link over a real work folder, with acts saved in a store."""

import asyncio
import dataclasses
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.sqlite import SqliteActStore
from lamplighter.app.link import ActRunner, LinkContext, OwnParts, RunnerParts
from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.link.shown_plans import ShownPlans
from lamplighter.app.link.undo import ACTS
from lamplighter.app.link.undo_parts import UndoParts, nothing_put_back
from lamplighter.app.link.undo_plan import undo_plan
from lamplighter.core import UndoDeps
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import Failure, owner_wire
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.test_notices import context_of
from tests.run_history import SESSION
from tests.sqlite.helpers import opened
from tests.undo_kit import Undoing, run

OLD = b"made-up old words\n"
NEW = b"made-up new words\n"
CLIENT = "made-up client"


@dataclass
class UndoLink:
    """A session that ran once on a work folder, and the undo's calls on it."""

    undo: Undoing
    clock: FakeClock
    parts: UndoParts
    context: LinkContext
    acts: SqliteActStore
    connection: sqlite3.Connection
    safe: bool = False

    def plan(
        self, session: str = SESSION, **scope: str | int | bool
    ) -> records.UndoPlanReturns | Refusal | Failure:
        params = owner_wire.read_request(
            records.UndoPlanParams, {"session": session, **scope}
        )
        assert isinstance(params, records.UndoPlanParams), params
        return run(undo_plan(self.context, params))

    def shown(self, **scope: str | int | bool) -> records.UndoPlan:
        planned = self.plan(SESSION, **scope)
        assert isinstance(planned, records.UndoPlanReturns), planned
        return planned.plan

    def apply(
        self, plan_hash: str, request_id: str = "req-1", session: str = SESSION
    ) -> JsonObject | Refusal | Failure:
        params = records.UndoApplyParams(
            session=session, plan_hash=plan_hash, request_id=request_id
        )
        return run(self.runner().run("undo.apply", params, CLIENT))

    def runner(self) -> ActRunner:
        parts = RunnerParts(
            acts=self.acts,
            challenges=Challenges(self.clock, CountingIds("ch")),
            clock=self.clock,
            safe=self.safe,
            reading=lambda: False,
            saved=lambda: None,
            lock=asyncio.Lock(),
            ids=CountingIds("op"),
        )
        return ActRunner(self.context, parts, ACTS, LEVELS)

    def with_lanes(self, lanes: QuietLanes) -> None:
        self.context = dataclasses.replace(
            self.context, own=OwnParts([self.parts, lanes])
        )

    def requests(self) -> int:
        """Count the acts the store remembers."""
        (count,) = self.connection.execute(
            "SELECT COUNT(*) FROM act_requests"
        ).fetchone()
        return int(count)

    def file(self, name: str) -> bytes:
        return (self.undo.work / name).read_bytes()


def undo_link(undo: Undoing, tmp_path: Path, service: bool = True) -> UndoLink:
    """Give the undo's calls on `undo`'s session, with no lane to wait for.

    `service` says whether the running service gives its undo parts, which
    are the session's own here, as are the parts the link built.
    """
    clock = FakeClock()
    deps = undo.undo_deps
    made: UndoDeps | None = deps if service else None
    parts = UndoParts(
        service=lambda: made,
        own=deps,
        shown=ShownPlans(clock),
        own_page_takes=nothing_put_back,
    )
    lanes = QuietLanes(workers=lambda: None, working=tuple, clock=clock)
    context = dataclasses.replace(
        context_of(undo.loop.log), own=OwnParts([parts, lanes])
    )
    connection = opened(tmp_path / "state.db")
    acts = SqliteActStore(connection, clock, 200_000)
    return UndoLink(undo, clock, parts, context, acts, connection)
