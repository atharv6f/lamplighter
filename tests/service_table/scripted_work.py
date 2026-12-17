"""Long work at the owner link, as the service table makes it up.

No act of the service starts long work yet, so the table gives the
service one made up here: `check.try`, which takes a few parts of a
minute each, says how far it is after each, and gives what passed. It is
put in the service's table of acts only for a scenario that asks for it.

You start two tries at the first start, and cancel the second at once.
You keep their ids and whether your cancel was answered across the
service's kills, as the app does, and send an act whose answer a kill cut
off again with the same request id. Then you look at both every half
minute until neither runs.
"""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lamplighter.app.link import ActRow, LinkContext, Plan, Progress, Started
from lamplighter.ports import Clock
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
)

TRY = "check.try"
PARTS = 3
PART_S = 60.0
LOOK_S = 30.0
# What a try that runs to its end gives.
PASSED: JsonValue = {"passed": PARTS}


def made_up_try(clock: Callable[[], Clock]) -> ActRow:
    """Give the made-up act that starts a try, on the running process's clock."""

    async def work(progress: Progress) -> JsonValue:
        for part in range(1, PARTS + 1):
            if progress.cancel_asked:
                return None
            await clock().sleep(PART_S)
            await progress.step(part, PARTS, f"Trying case {part}.")
        return PASSED

    async def handle(context: LinkContext, params: Any, client: str) -> Plan:
        return Plan(Started(work), state="")

    return ActRow(handler=handle)


@dataclass
class WorkAsker:
    """You asking for long work, through every process of a run.

    `kept` is the id of the try you let run, and `cancelled` the one you
    cancel, once the service has answered their starts. `wrong` holds each
    way the service did what the contract does not say.
    """

    kept: str | None = None
    cancelled: str | None = None
    cancel_answered: bool = False
    wrong: list[str] = field(default_factory=list[str])


async def ask_for_work(connect: NewConnection, clock: Clock, you: WorkAsker) -> None:
    """Start both tries, cancel one, then look until neither runs."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    if not await _asked(connection, you):
        return
    while True:
        states = [await _state(connection, you, i) for i in (you.kept, you.cancelled)]
        if None in states or "running" not in states:
            return
        await clock.sleep(LOOK_S)


async def _asked(connection: OwnerLink, you: WorkAsker) -> bool:
    # False once the connection has ended with something still to ask.
    if you.kept is None:
        you.kept = await _started(connection, you, "notes-tidy", "try-kept")
        if you.kept is None:
            return False
    if you.cancelled is None:
        you.cancelled = await _started(connection, you, "notes-messy", "try-cancelled")
        if you.cancelled is None:
            return False
    if not you.cancel_answered:
        found = await connection.act(
            "operation.cancel",
            {"operation": you.cancelled, "request_id": "cancel-the-second"},
        )
        if isinstance(found, Refusal):
            return _ended(you, found)
        you.cancel_answered = True
    return True


async def _started(
    connection: OwnerLink, you: WorkAsker, check: str, request_id: str
) -> str | None:
    found = await connection.act(TRY, {"check": check, "request_id": request_id})
    if isinstance(found, Refusal):
        _ended(you, found)
        return None
    operation = found["operation"]
    assert isinstance(operation, dict)
    operation_id = operation["id"]
    assert isinstance(operation_id, str)
    return operation_id


async def _state(
    connection: OwnerLink, you: WorkAsker, operation_id: str | None
) -> str | None:
    # The state of the try, or None once the connection has ended.
    found = await connection.read("operation.get", {"operation": operation_id})
    if isinstance(found, Refusal):
        _ended(you, found)
        return None
    operation = found["operation"]
    assert isinstance(operation, dict)
    state = operation["state"]
    assert isinstance(state, str)
    return state


def _ended(you: WorkAsker, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: you try again at the
    # next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"refused with {refused.reason}")
    return False


@dataclass(frozen=True)
class WorkRow:
    """One try's row as the store holds it at the end."""

    operation_id: str
    state: str
    done: int | None
    of: int | None
    result: JsonValue
    failure_kind: str | None


def saved_work(store: Path) -> tuple[tuple[WorkRow, ...], dict[str, str]]:
    """Give every try's row, and the work each saved start named, by its request."""
    path = (store / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT operation_id, state, done, of, result, failure FROM operations"
        ).fetchall()
        starts = connection.execute(
            "SELECT request_id, result FROM act_requests WHERE call = ?", (TRY,)
        ).fetchall()
    finally:
        connection.close()
    return tuple(_row(*row) for row in rows), {
        request_id: _started_id(result) for request_id, result in starts
    }


def _row(
    operation_id: str,
    state: str,
    done: int | None,
    of: int | None,
    result: str | None,
    failure: str | None,
) -> WorkRow:
    # A row that still runs has neither a result nor a failure yet.
    kind = None if failure is None else _json(failure)["kind"]
    return WorkRow(
        operation_id, state, done, of, None if result is None else _json(result), kind
    )


def _started_id(result: str) -> str:
    return _json(result)["result"]["operation"]["id"]


def _json(text: str) -> Any:
    return json.loads(text)


def work_wrong(you: WorkAsker, store: Path) -> list[str]:
    """Each rule the tries' rows break at the end of a run.

    No row runs once the run is quiet. Each row has its start's request,
    saved in the same transaction, and each start its row. The try you let
    run ends done with what it passed, or failed as cut off by a kill; the
    one you cancelled is never done.
    """
    rows, starts = saved_work(store)
    wrong = [
        f"the try {row.operation_id} still runs"
        for row in rows
        if row.state == "running"
    ]
    by_id = {row.operation_id: row for row in rows}
    if sorted(starts.values()) != sorted(by_id):
        wrong.append(f"starts {sorted(starts.values())} but rows {sorted(by_id)}")
    kept = by_id.get(you.kept or "")
    if kept is not None and not _ended_well(kept):
        wrong.append(f"the try you let run ended as {kept}")
    cancelled = by_id.get(you.cancelled or "")
    if cancelled is not None and cancelled.state == "done":
        wrong.append(f"the try you cancelled ended as {cancelled}")
    return wrong


def _ended_well(row: WorkRow) -> bool:
    if row.state == "done":
        return (row.done, row.of, row.result) == (PARTS, PARTS, PASSED)
    return row.state == "failed" and row.failure_kind == "cancelled"


def all_ended(you: WorkAsker, store: Path) -> bool:
    """Say whether both tries were started, the cancel answered, and none runs."""
    if you.kept is None or you.cancelled is None or not you.cancel_answered:
        return False
    rows, _ = saved_work(store)
    return all(row.state != "running" for row in rows)
