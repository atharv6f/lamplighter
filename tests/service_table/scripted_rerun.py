"""You asking the model again, or running again, from the app, at a step of your run.

Once your chat's run has ended, the app sends `rerun.ask_again` for its
first step, or `rerun.from_step` for the step you chose. A paid model may
be asked, so the first send is challenged and the second, with the
challenge and your presence, starts the work.
Like the app, it keeps its request across the service's kills: a request
whose answer a kill cut off is sent again at the next start, and a
challenge the kill took with its process is asked for again. Then it
looks at the work until it has ended.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

import dataclasses
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.core.event_types import MODEL_REQUEST, MODEL_RESPONSE, SPEND_NOTED
from lamplighter.ports import Clock, Event, ModelRequest, owner_wire
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    AskedAgain,
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    Rehearsal,
)
from tests.invariants import Saved

ASK = "rerun.ask_again"
FROM_STEP = "rerun.from_step"
REQUEST = "ask-the-first-step-again"
LOOK_S = 30.0
_TOUCH: JsonObject = {"kind": "presence", "by": "touch_id"}


@dataclass
class Rerunner:
    """You in the app, through every process of a run.

    `call` is what you ask for, at the run's `step`. `operation` is the id
    of the work, once the service has answered your request, and `state`
    its state when you last looked. `answer` is what asking again gave, and
    `rehearsal` what a re-run gave, when the work ended done. `asked` holds
    the statement of each challenge you were shown, and `wrong` each way
    the service did what the contract does not say.
    """

    call: str = ASK
    step: int = 1
    operation: str | None = None
    state: str | None = None
    answer: AskedAgain | None = None
    rehearsal: Rehearsal | None = None
    asked: list[list[str]] = field(default_factory=list[list[str]])
    wrong: list[str] = field(default_factory=list[str])

    @property
    def done(self) -> bool:
        """Say whether the work you started has ended, whichever way."""
        return self.state is not None and self.state != "running"


async def ask_again(
    connect: NewConnection,
    clock: Clock,
    you: Rerunner,
    ended_run: Callable[[], str | None],
) -> None:
    """Ask once your chat's run has ended, then look until the work has ended.

    `ended_run` gives the id of your chat's run once it has ended.
    """
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    while not you.done:
        run_id = ended_run()
        if run_id is not None:
            went_on = await _step(connection, you, run_id)
            if not went_on:
                return
            if you.done:
                return
        await clock.sleep(LOOK_S)


async def _step(connection: OwnerLink, you: Rerunner, run_id: str) -> bool:
    # Send the request until it is answered, then look at the work once.
    # False once the connection has ended.
    if you.operation is None and not await _asked(connection, you, run_id):
        return False
    return await _looked(connection, you)


async def _asked(connection: OwnerLink, you: Rerunner, run_id: str) -> bool:
    params: JsonObject = {"run": run_id, "step": you.step, "request_id": REQUEST}
    found = await connection.act(you.call, params)
    if isinstance(found, Refusal):
        if found.challenge is None:
            return _ended(you, found)
        you.asked.append([line.text for line in found.challenge.statement])
        confirm: JsonObject = {"challenge": found.challenge.id, "proof": _TOUCH}
        found = await connection.act(you.call, {**params, "confirm": confirm})
        if isinstance(found, Refusal):
            # A challenge gone with a killed process is asked for again.
            return found.reason == "challenge_gone" or _ended(you, found)
    operation = found["operation"]
    assert isinstance(operation, dict)
    operation_id = operation["id"]
    assert isinstance(operation_id, str)
    you.operation = operation_id
    return True


async def _looked(connection: OwnerLink, you: Rerunner) -> bool:
    found = await connection.read("operation.get", {"operation": you.operation})
    if isinstance(found, Refusal):
        return _ended(you, found)
    operation = found["operation"]
    assert isinstance(operation, dict)
    state = operation["state"]
    assert isinstance(state, str)
    you.state = state
    if state == "done":
        _read_result(you, operation.get("result"))
    return True


def _read_result(you: Rerunner, result: JsonValue) -> None:
    if you.call == ASK:
        answer = owner_wire.read_result(AskedAgain, result)
        if isinstance(answer, AskedAgain):
            you.answer = answer
            return
    else:
        rehearsal = owner_wire.read_result(Rehearsal, result)
        if isinstance(rehearsal, Rehearsal):
            you.rehearsal = rehearsal
            return
    you.wrong.append(f"the work's result is not what {you.call} gives: {result}")


def _ended(you: Rerunner, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"refused with {refused.reason}: {refused.message}")
    return False


def asked_again_wrong(
    you: Rerunner, saved: Saved, requests: Sequence[ModelRequest], store: Path
) -> list[str]:
    """Each rule asking again breaks: it writes the operation's rows, and nothing else.

    Its start and its row are saved together, and no row runs once the
    run is quiet. Nothing of the call is saved in any chat. What a paid
    call spent is noted at most once, and exactly once when the work ended
    done, as the cost it gave. The answer is the same as the saved one
    when the step has one: a kill during the run's call leaves it none.
    Each request the model got is the run's own, sent again whole.
    """
    states, calls = _operation_rows(store)
    wrong = [f"{state} operation is left" for state in states if state == "running"]
    if len(states) != calls.count(ASK) or len(states) > 1:
        wrong.append(f"operations {states} for starts {calls}")
    if _saved_after_the_run(saved):
        wrong.append("a model call was saved in a chat after its run ended")
    notes = [
        e.payload
        for e in saved.every_event()
        if e.type == SPEND_NOTED and e.payload.get("by") == ASK
    ]
    if len(notes) > 1:
        wrong.append(f"the call's spend was noted {len(notes)} times")
    if you.state == "done":
        noted = [note.get("micro_dollars") for note in notes]
        wrong += _answer_wrong(you, noted, _first_answered(saved))
    first, *again = requests
    whole = [dataclasses.replace(r, retries=first.retries) == first for r in again]
    if not all(whole):
        wrong.append("a request the model got again was not the run's own")
    return wrong


def _saved_after_the_run(saved: Saved) -> bool:
    # You ask only once the run has ended, so a call asked again and saved
    # would follow the chat's last run end.
    for events in saved.events.values():
        ends = [place for place, e in enumerate(events) if e.type == "run_end"]
        later: Sequence[Event] = events[ends[-1] :] if ends else []
        if any(e.type in (MODEL_REQUEST, MODEL_RESPONSE) for e in later):
            return True
    return False


def _first_answered(saved: Saved) -> bool:
    # Whether the run's first call has its reply saved, which names the
    # request as its cause.
    every = saved.every_event()
    first = next(e for e in every if e.type == MODEL_REQUEST)
    return any(e.type == MODEL_RESPONSE and e.cause == first.event_id for e in every)


def _answer_wrong(you: Rerunner, noted: Sequence[object], answered: bool) -> list[str]:
    # The made-up model answers the same request the same way, with no call.
    answer = you.answer
    if answer is None:
        return ["the work ended done with no answer"]
    wrong: list[str] = []
    if answer.same != answered or answer.calls != ():
        wrong.append(f"the answer differs from the run's: {answer}")
    if list(noted) != [answer.cost]:
        wrong.append(f"the spend noted is {noted}, not the cost {answer.cost}")
    return wrong


def _operation_rows(store: Path) -> tuple[list[str], list[str]]:
    # The state of each operation, and the call of each act saved.
    path = (store / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        states = connection.execute("SELECT state FROM operations").fetchall()
        calls = connection.execute("SELECT call FROM act_requests").fetchall()
    finally:
        connection.close()
    return [state for (state,) in states], [call for (call,) in calls]


def re_run_wrong(you: Rerunner, saved: Saved, store: Path) -> list[str]:
    """Each rule a re-run from a step breaks: it changes nothing but its own session.

    Its start and its row are saved together, and no row runs once the
    run is quiet. The first run's session gets no model call after its run
    ended: the re-run saves only in a session of its own, which holds one
    run, ended when the work ended done, with every change it asked for
    skipped. What a change did is checked as the scenario's changes are.
    """
    states, calls = _operation_rows(store)
    wrong = [f"{state} operation is left" for state in states if state == "running"]
    if len(states) != calls.count(FROM_STEP) or len(states) > 1:
        wrong.append(f"operations {states} for starts {calls}")
    if _saved_after_the_run(_first_runs(saved)):
        wrong.append("a model call was saved in the first run's session after it ended")
    rehearsal = you.rehearsal
    if you.state == "done" and rehearsal is None:
        wrong.append("the work ended done with no rehearsal")
    if rehearsal is not None:
        wrong += _rehearsal_wrong(rehearsal, saved)
    return wrong


def _first_runs(saved: Saved) -> Saved:
    # The saved stores with the re-run's own session left out.
    shadow = {
        session_id
        for session_id, events in saved.events.items()
        if any(e.type == "user_message" and "occurrence" in e.payload for e in events)
    }
    kept = {key: value for key, value in saved.events.items() if key not in shadow}
    return dataclasses.replace(saved, events=kept)


def _rehearsal_wrong(rehearsal: Rehearsal, saved: Saved) -> list[str]:
    own = saved.events.get(rehearsal.session, ())
    starts = [e for e in own if e.type == "run_started"]
    wrong: list[str] = []
    if len(starts) != 1 or starts[0].payload.get("trigger") != "shadow":
        wrong.append(
            f"the re-run's session holds {len(starts)} runs, not one rehearsal"
        )
    if not any(e.type == "run_end" for e in own):
        wrong.append("the re-run's work ended before its run")
    changed = [e for e in own if e.type == "tool_intent"]
    if changed:
        wrong.append(f"the re-run began {len(changed)} changes")
    return wrong
