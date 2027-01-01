"""Tests of `lamplighter undo` through a running service, over the owner link.

A made-up service runs in a thread of its own, as a second process would,
and answers each call as the test says. The command runs on the main
thread, as it does from a terminal, where it may take the signals that
end it.
"""

import asyncio
import dataclasses
import json
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.link_undo import (
    ENDED_EARLY,
    LEFT_ITEM,
    NOTHING_UNDONE,
    TAKES_A_TOUCH,
    UNDONE,
)
from lamplighter.core.link import marked
from lamplighter.ports import owner_records as records
from lamplighter.ports import owner_wire
from tests.played_service import Frame
from tests.run_history import SESSION
from tests.test_link_status import HELLOED, refused
from tests.test_undo_command import Command, command

HASH = "ab" * 32
FILE = records.PathState(path_kind="file", hash="1" * 64)
OTHER = records.PathState(path_kind="file", hash="2" * 64)


def line(effect: int, **changed: object) -> records.UndoLine:
    """A line that puts back the one file a made-up edit changed."""
    made = records.UndoLine(
        effect=effect,
        tool="edit_file",
        target=marked("notes.txt", "model"),
        heading="will_undo",
        paths=(records.PathChange(path="notes.txt", before=FILE, after=OTHER),),
        makes_up=False,
        unsure=False,
    )
    return dataclasses.replace(made, **changed)  # pyright: ignore[reportArgumentType]


def planned(*lines: records.UndoLine, plan_hash: str = HASH) -> Frame:
    plan = records.UndoPlan(session=SESSION, plan_hash=plan_hash, lines=lines)
    returns = records.UndoPlanReturns(plan=plan, at_pos=0)
    return {"result": owner_wire.to_wire(returns)}


def undone(undone: Sequence[int], *left: records.UndoLine) -> Frame:
    returns = records.UndoApplyReturns(undone=tuple(undone), left=left, at_pos=0)
    return {"result": owner_wire.to_wire(returns)}


def plan_params(**scope: int | bool) -> object:
    """The params of the `undo.plan` the command sends, as wire."""
    params = records.UndoPlanParams(session=SESSION, **scope)  # pyright: ignore[reportArgumentType]
    return owner_wire.to_wire(params)


def apply_params(plan_hash: str, request_id: str) -> object:
    """The params of the `undo.apply` the command sends, as wire."""
    params = records.UndoApplyParams(
        session=SESSION, plan_hash=plan_hash, request_id=request_id
    )
    return owner_wire.to_wire(params)


@dataclass
class Service:
    """A made-up service: each call takes the next answer its method has.

    A method with no answer left ends the connection, as a service that
    goes does.
    """

    answers: Mapping[str, list[Frame]]
    heard: list[Frame] = field(default_factory=lambda: list[Frame]())

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            while line := await reader.readline():
                call: Frame = json.loads(line)
                self.heard.append(call)
                method = call.get("method")
                waiting = self.answers.get(method) if isinstance(method, str) else None
                if not waiting:
                    return
                answer = {"jsonrpc": "2.0", "id": call.get("id"), **waiting.pop(0)}
                writer.write(json.dumps(answer).encode() + b"\n")
                await writer.drain()
        finally:
            writer.close()

    def params(self, method: str) -> list[object]:
        return [
            call.get("params") for call in self.heard if call.get("method") == method
        ]


def answering(**answers: list[Frame]) -> Service:
    """A service that greets each connection, then answers as given."""
    hellos = [HELLOED["link.hello"]] * 3
    return Service({"link.hello": hellos, **answers})


def ran(
    short_tmp: Path, service: Service, *words: str, typed: Sequence[str] = ("yes\n",)
) -> tuple[Command, int]:
    """Run the command against the service, typing `typed`. Give it and its code."""
    short_tmp.mkdir(exist_ok=True)
    made = command(short_tmp, *typed)
    made.store_dir.mkdir()
    loop = asyncio.new_event_loop()
    listening = threading.Event()

    def serve() -> None:
        path = made.store_dir / SOCKET_FILE
        server = loop.run_until_complete(asyncio.start_unix_server(service.serve, path))
        listening.set()
        loop.run_forever()
        server.close()
        loop.run_until_complete(server.wait_closed())
        loop.close()

    thread = threading.Thread(target=serve)
    thread.start()
    listening.wait()
    try:
        return made, made.ran(*words)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join()


PLAN_TEXT = (
    f"Undo of run 2 and every run after it of session {SESSION}: 1 effect.\n"
    "\n"
    "Will undo (1):\n"
    "  edit_file notes.txt: put back\n"
    "\n"
    "Type yes to undo the 1, or anything else to leave it."
)


def test_the_plan_is_asked_by_the_run_s_number_and_a_yes_carries_its_hash(
    short_tmp: Path,
) -> None:
    service = answering(
        **{"undo.plan": [planned(line(4))], "undo.apply": [undone([4])]}
    )
    made, code = ran(short_tmp, service, SESSION, "2", "--and-later", "--all")

    assert code == 0
    # --all lists every path: the call's `all` would undo every run.
    assert service.params("undo.plan") == [plan_params(run_number=2, and_later=True)]
    assert service.params("undo.apply") == [apply_params(HASH, "undo-0001")]
    assert made.out.getvalue() == (f"{PLAN_TEXT}\n{UNDONE.format(undone=1, left=0)}\n")
    # The service holds the store, so the command never opens it.
    assert made.opened == 0


def test_an_effect_alone_is_asked_for_by_its_id(short_tmp: Path) -> None:
    service = answering(**{"undo.plan": [planned()]})
    made, code = ran(short_tmp, service, SESSION, "--effect", "7")

    assert code == 0
    assert service.params("undo.plan") == [plan_params(effect=7)]
    # Nothing to put back, so nothing is asked.
    assert made.out.getvalue().endswith("Nothing can be undone.\n")
    assert made.typed.asked == 0


def test_anything_but_yes_undoes_nothing(short_tmp: Path) -> None:
    service = answering(**{"undo.plan": [planned(line(4))]})
    made, code = ran(short_tmp, service, SESSION, "1", typed=["yes please\n"])

    assert code == 0
    assert made.out.getvalue().endswith(f"{NOTHING_UNDONE}\n")
    assert service.params("undo.apply") == []


def test_a_plan_that_changed_since_you_read_it_is_shown_again(
    short_tmp: Path,
) -> None:
    changed = refused("changed_since_shown", "Made-up change.")
    service = answering(
        **{
            "undo.plan": [planned(line(4)), planned(line(5), plan_hash="cd" * 32)],
            "undo.apply": [changed, undone([5])],
        }
    )
    made, code = ran(short_tmp, service, SESSION, "1", typed=["yes\n", "yes\n"])

    assert code == 0
    # The second yes is a new act, for the plan shown second.
    assert service.params("undo.apply") == [
        apply_params(HASH, "undo-0001"),
        apply_params("cd" * 32, "undo-0002"),
    ]
    assert made.out.getvalue().count("Type yes to undo the 1") == 2
    assert made.typed.asked == 2


def challenged(level: records.ConfirmLevel) -> Frame:
    """What the service answers to an undo that takes a yes of this level."""
    challenge = records.Challenge(
        id="made-up-challenge",
        level=level,
        statement=(marked("Made-up change back.", "harness"),),
        accepts=(),
        expires_at="2026-11-26T07:37:12.345Z",
    )
    frame = refused("confirmation_needed", "Made-up ask.")
    error = cast(dict[str, Any], frame["error"])
    error["data"]["challenge"] = owner_wire.to_wire(challenge)
    return frame


def test_the_yes_you_typed_is_the_press_an_undo_asks_for(short_tmp: Path) -> None:
    service = answering(
        **{
            "undo.plan": [planned(line(4))],
            "undo.apply": [challenged("press"), undone([4])],
        }
    )
    made, code = ran(short_tmp, service, SESSION, "1")

    assert code == 0
    first, second = service.params("undo.apply")
    assert first == apply_params(HASH, "undo-0001")
    assert isinstance(second, dict)
    assert second["confirm"] == {"challenge": "made-up-challenge", "proof": None}
    assert made.typed.asked == 1


def test_an_undo_that_takes_your_touch_is_left_to_the_app(short_tmp: Path) -> None:
    service = answering(
        **{"undo.plan": [planned(line(4))], "undo.apply": [challenged("strong")]}
    )
    made, code = ran(short_tmp, service, SESSION, "1")

    assert code == 1
    assert made.errors.getvalue() == f"{TAKES_A_TOUCH}\n"
    assert len(service.params("undo.apply")) == 1


def test_a_turn_going_on_is_waited_for_by_asking_again(short_tmp: Path) -> None:
    busy = refused("work_going_on", "Made-up turn.")
    service = answering(
        **{
            "undo.plan": [busy, planned(line(4))],
            "undo.apply": [busy, busy, undone([4])],
        }
    )
    made, code = ran(short_tmp, service, SESSION, "1")

    assert code == 0
    applied = service.params("undo.apply")
    assert len(applied) == 3 and all(each == applied[0] for each in applied)
    assert made.typed.asked == 1


def test_what_was_left_is_said_with_why(short_tmp: Path) -> None:
    why = marked("Made-up stop.\nLine.", "harness")
    service = answering(
        **{
            "undo.plan": [planned(line(4), line(5))],
            "undo.apply": [undone([4], line(5, reason=why), line(6))],
        }
    )
    made, code = ran(short_tmp, service, SESSION, "1")

    assert code == 0
    # A line left with no reason of its own is only counted.
    assert made.out.getvalue().endswith(
        UNDONE.format(undone=1, left=2)
        + "\n"
        + LEFT_ITEM.format(effect_id=5, why="Made-up stop.\\nLine.")
        + "\n"
    )


def test_a_refusal_is_written_to_errors(short_tmp: Path) -> None:
    for place, answers in enumerate(
        (
            {"undo.plan": [refused("run_open", "Made-up open run.")]},
            {
                "undo.plan": [planned(line(4))],
                "undo.apply": [refused("safe_mode", "Made-up open run.")],
            },
            {"link.hello": [refused("not_ready", "Made-up open run.")]},
        )
    ):
        service = Service({**answering().answers, **answers})
        made, code = ran(short_tmp / str(place), service, SESSION, "1")
        assert (code, made.errors.getvalue()) == (1, "Made-up open run.\n")
        assert made.opened == 0


def test_a_service_that_goes_or_answers_what_does_not_read_ends_it_early(
    short_tmp: Path,
) -> None:
    unread: Frame = {"result": {"plan": 7}}
    for place, answers in enumerate(
        (
            {"undo.plan": [planned(line(4))]},
            {"undo.plan": [unread]},
            {"undo.plan": [planned(line(4))], "undo.apply": [unread]},
        )
    ):
        made, code = ran(short_tmp / str(place), answering(**answers), SESSION, "1")
        assert (code, made.errors.getvalue()) == (1, ENDED_EARLY + "\n")
        assert made.opened == 0


def test_a_service_that_closes_with_no_greeting_leaves_the_command_to_the_lock(
    short_tmp: Path,
) -> None:
    made, code = ran(short_tmp, Service({}), SESSION, "1")

    # The command took the store's lock and undid the run alone.
    assert code == 0
    assert made.opened == 1
    assert "Undo finished" in made.out.getvalue()
