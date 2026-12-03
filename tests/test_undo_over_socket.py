"""Tests of the undo command's side of the socket, against a scripted service.

The service runs in a thread of its own, as a second process would, and
answers each frame as the script says. The command runs on the main
thread, as it does from a terminal, where it may take the signals that
end it.
"""

import asyncio
import json
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app.undo import ENDED_EARLY
from lamplighter.ports import JsonValue
from tests.run_history import SESSION
from tests.test_undo_command import Command, command

type Frame = dict[str, JsonValue]
SHOWN: Frame = {"type": "undo_shown", "text": "Made-up plan.", "plan_hash": "ab" * 32}


@dataclass
class Script:
    """What the service sends: each step's frames, then it reads one more or closes."""

    steps: Sequence[Sequence[Frame]]
    read: list[Frame] = field(default_factory=lambda: list[Frame]())

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            for frames in self.steps:
                line = await reader.readline()
                if not line:
                    return
                self.read.append(json.loads(line))
                for frame in frames:
                    writer.write(json.dumps(frame).encode() + b"\n")
                await writer.drain()
        finally:
            writer.close()


def ran(short_tmp: Path, script: Script, *words: str) -> tuple[Command, int]:
    """Run the command against the scripted service. Give it and its exit code."""
    made = command(short_tmp, "yes")
    made.store_dir.mkdir()
    loop = asyncio.new_event_loop()
    listening = threading.Event()

    def serve() -> None:
        path = made.store_dir / SOCKET_FILE
        server = loop.run_until_complete(asyncio.start_unix_server(script.serve, path))
        listening.set()
        loop.run_forever()
        server.close()
        loop.run_until_complete(server.wait_closed())
        loop.close()

    service = threading.Thread(target=serve)
    service.start()
    listening.wait()
    try:
        return made, made.ran(*words)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        service.join()


def test_the_ask_names_the_scope_and_a_yes_carries_the_shown_hash(
    short_tmp: Path,
) -> None:
    done: Frame = {"type": "undo_done", "text": "Made-up end."}
    script = Script([[SHOWN], [done]])

    made, code = ran(short_tmp, script, SESSION, "2", "--and-later", "--all")

    assert code == 0
    assert script.read == [
        {
            "v": 1,
            "type": "undo_plan",
            "session": SESSION,
            "run": 2,
            "and_later": True,
            "effect": None,
            "all": True,
        },
        {"type": "undo_go", "plan_hash": SHOWN["plan_hash"]},
    ]
    assert made.out.getvalue() == "Made-up plan.\nMade-up end.\n"
    # The service holds the store, so the command never opens it.
    assert made.opened == 0


def test_a_service_that_goes_after_your_yes_is_said_to_have_ended_early(
    short_tmp: Path,
) -> None:
    # It reads your yes, then closes with nothing said.
    script = Script([[SHOWN], []])
    made, code = ran(short_tmp, script, SESSION, "1")

    assert code == 1
    assert script.read[-1] == {"type": "undo_go", "plan_hash": SHOWN["plan_hash"]}
    assert made.errors.getvalue() == ENDED_EARLY + "\n"
    assert made.opened == 0


def test_a_frame_the_command_does_not_know_ends_it_early(short_tmp: Path) -> None:
    made, code = ran(short_tmp, Script([[{"type": "dance"}]]), SESSION, "1")

    assert code == 1
    assert made.errors.getvalue() == ENDED_EARLY + "\n"


def test_a_refusal_is_written_to_errors(short_tmp: Path) -> None:
    refused: Frame = {"type": "refused", "text": "Made-up refusal."}
    made, code = ran(short_tmp, Script([[refused]]), SESSION, "1")

    assert code == 1
    assert made.errors.getvalue() == "Made-up refusal.\n"
    assert made.opened == 0


def test_a_service_that_closes_with_no_answer_leaves_the_command_to_the_lock(
    short_tmp: Path,
) -> None:
    made, code = ran(short_tmp, Script([[]]), SESSION, "1")

    # The command took the store's lock and undid the run alone.
    assert code == 0
    assert made.opened == 1
    assert "Undo finished" in made.out.getvalue()
