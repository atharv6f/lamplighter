"""Measures asking one step of a chat again, through the running service's link.

    uv run python -m scripts.measure.ask_again_run

The service runs on folders of its own, with the day's cap at $0.50. One
short chat is started through the link, as the app starts one, on the
model of the repo's settings. Once its run has ended, its first step is
asked again from the link: a paid model is a press, so the first send is
challenged, and the second, with the challenge, starts the work. Two
model calls in all: the chat's and the one asked again.

Rule: the chat's run ends done; the challenge says what the call cost
when it was first sent; the work ends done with what the model wrote,
no tool run, and the cost of asking; and one `spend_noted` in the
service's own session holds that cost, so the day's caps count it.
"""

import asyncio
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.core.event_types import MODEL_REQUEST, MODEL_RESPONSE, SPEND_NOTED
from lamplighter.ports import Event, service_session_id
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from scripts.measure.coding_chat import ready
from scripts.measure.memory_test_run import ENDED, capped_settings_at, linked
from scripts.measure.own_service import stop_service
from scripts.measure.own_service_built import start_built_service
from scripts.measure.own_settings import Own
from scripts.measure.store_reading import read_session
from scripts.measure.verdict import judged

CAP_DOLLARS = 0.5
MESSAGE = "Say hello in one short sentence. Use no tool."
# One reply to a short message, on the frontier model or the local one.
RUN_S = 300.0
# Asking one call again takes about as long as the call did.
ASK_S = 300.0
_LOOK_S = 2.0


@dataclass(frozen=True, slots=True)
class Asked:
    """What the link showed: the challenge's lines, and how the work ended."""

    challenge: tuple[str, ...]
    state: str
    result: JsonValue


async def _started(own: Own) -> str:
    # Starts the chat, as the app does, and gives its session.
    link = await linked(own)
    try:
        params: JsonObject = {
            "text": MESSAGE,
            "kept_here": False,
            "request_id": "measure-chat",
        }
        started = await link.act("session.start", params)
    finally:
        await link.close()
    if isinstance(started, Refusal):
        raise SystemExit(f"session.start was refused: {started}")
    session = started["session"]
    assert isinstance(session, dict)
    return str(session["id"])


def ended_run(own: Own, session: str) -> str:
    """Wait until the chat's run has ended, and give its id."""
    deadline = time.monotonic() + RUN_S
    while time.monotonic() < deadline:
        for event in read_session(own.store, session):
            if event.type == "run_end" and event.run_id is not None:
                return event.run_id
        time.sleep(_LOOK_S)
    raise SystemExit(f"The chat's run did not end in {RUN_S:.0f} seconds.")


async def _asked(own: Own, run_id: str) -> Asked:
    # Asks the run's first step again, confirms the challenge once, and
    # waits for the work to end.
    link = await linked(own)
    try:
        params: JsonObject = {"run": run_id, "step": 1, "request_id": "measure-ask"}
        found = await link.act("rerun.ask_again", params)
        lines: tuple[str, ...] = ()
        if isinstance(found, Refusal) and found.challenge is not None:
            lines = tuple(line.text for line in found.challenge.statement)
            confirm: JsonObject = {"challenge": found.challenge.id}
            found = await link.act("rerun.ask_again", {**params, "confirm": confirm})
        if isinstance(found, Refusal):
            raise SystemExit(f"rerun.ask_again was refused: {found}")
        operation = found["operation"]
        assert isinstance(operation, dict)
        state, result = await _ended(link, str(operation["id"]))
    finally:
        await link.close()
    return Asked(lines, state, result)


async def _ended(link: OwnerSocketClient, operation_id: str) -> tuple[str, JsonValue]:
    deadline = time.monotonic() + ASK_S
    while time.monotonic() < deadline:
        got = await link.read("operation.get", {"operation": operation_id})
        if isinstance(got, Refusal):
            raise SystemExit(f"operation.get was refused: {got}")
        operation = got["operation"]
        assert isinstance(operation, dict)
        state = str(operation["state"])
        print(f"Asking again is {state}.", flush=True)
        if state in ENDED:
            return state, operation.get("result")
        await asyncio.sleep(_LOOK_S)
    raise SystemExit(f"Asking again did not end in {ASK_S:.0f} seconds.")


def first_call(events: tuple[Event, ...], run_id: str) -> tuple[str, int | None]:
    """Give the model the run's first call asked, and what it cost, as saved."""
    asked = [e for e in events if e.type == MODEL_REQUEST and e.run_id == run_id]
    answered = [e for e in events if e.type == MODEL_RESPONSE and e.run_id == run_id]
    if not asked or not answered:
        raise SystemExit(f"The run {run_id} saved no whole first call.")
    cost = answered[0].payload.get("cost_micro_dollars")
    return str(asked[0].payload.get("model")), cost if isinstance(cost, int) else None


def noted(events: tuple[Event, ...]) -> list[JsonObject]:
    """Give each `spend_noted` the service's own session holds."""
    return [event.payload for event in events if event.type == SPEND_NOTED]


def judged_ask(
    ended: str, first_cost: int | None, asked: Asked, notes: list[JsonObject]
) -> tuple[str, bool]:
    """Say what the link and the store showed, and whether it holds to the rule.

    `ended` is how the chat's run ended, and `first_cost` what its first
    call cost, as saved.
    """
    result = asked.result if isinstance(asked.result, dict) else {}
    cost = result.get("cost")
    saw = (
        f"chat run {ended}, first call {_dollars(first_cost)}; challenge"
        f" {list(asked.challenge)}; work {asked.state}; result {result};"
        f" spend noted {notes}"
    )
    held = (
        ended == "done"
        and any(_dollars(first_cost) in line for line in asked.challenge)
        and asked.state == "done"
        and bool(result.get("reply"))
        and isinstance(cost, int)
        and [note.get("micro_dollars") for note in notes] == [cost]
        and cost + (first_cost or 0) <= CAP_DOLLARS * 1e6
    )
    return saw, held


def _dollars(micro_dollars: int | None) -> str:
    # As the challenge writes a cost.
    return "unknown" if micro_dollars is None else f"${micro_dollars / 1e6:.4f}"


def _run_ended(events: tuple[Event, ...], run_id: str) -> str:
    ends = [e for e in events if e.type == "run_end" and e.run_id == run_id]
    return str(ends[-1].payload.get("reason")) if ends else "open"


def main() -> int:
    """Measure asking one step again, and judge what the link and the store show."""
    with tempfile.TemporaryDirectory(prefix="ask-again-") as folder:
        own = capped_settings_at(Path(folder), CAP_DOLLARS)
        child = start_built_service(own)
        try:
            ready(own, child)
            session = asyncio.run(_started(own))
            run_id = ended_run(own, session)
            asked = asyncio.run(_asked(own, run_id))
        finally:
            print(f"The service stopped with {stop_service(child)}.")
        events = read_session(own.store, session)
        model, first_cost = first_call(events, run_id)
        print(f"The chat's first call went to {model}.")
        notes = noted(read_session(own.store, service_session_id()))
        saw, held = judged_ask(_run_ended(events, run_id), first_cost, asked, notes)
    rule = (
        "the chat's run ends done; the challenge gives what the call first"
        " cost; asking ends done with a reply and its cost; one spend_noted"
        f" holds that cost; both calls within ${CAP_DOLLARS:.2f}"
    )
    return judged("Asking one step again through the link", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
