"""Tests of `lamplighter undo` through the running service, over its socket.

Each test runs the whole service on a real store and socket, and runs
the command in a thread of its own, as a second process would, with
what you type given by the test.
"""

import argparse
import asyncio
import dataclasses
import io
import json
import threading
from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.adapters.sqlite import open_read_only
from lamplighter.app.chat import Stores
from lamplighter.app.config import Config
from lamplighter.app.main import undo_parts
from lamplighter.app.service import NO_UNDOER, run_service
from lamplighter.app.service_undo import NOT_SHOWN
from lamplighter.app.undo import NOTHING_UNDONE, add_undo_parts, undo_command
from lamplighter.core.undo_offer import UNDONE
from lamplighter.ports import Failure, JsonValue, NewEvent
from tests.pending_undo_kit import NEW, OLD, pending_undo, undoable, with_stores
from tests.run_history import History, inbound
from tests.service_kit import Served, ended, served, stop_politely, until
from tests.stub_tools import StubTools
from tests.test_undo_carried_on import SESSION, types_in_log
from tests.tooling_kit import tooling_for

OTHER = "sess-b"
EDITED = b"made-up words you typed\n"
RUN_WORKING = (
    "This session has a run working. Wait for it to end, or stop it, then undo."
)


class Asker:
    """The undo command, with your answers given in order, and what it printed."""

    def __init__(self, config: Config, *answers: str) -> None:
        self.answers = list(answers)
        self.out = io.StringIO()
        self.errors = io.StringIO()
        self.before_answer: Callable[[], object] = lambda: None
        self._parts = dataclasses.replace(
            undo_parts(config), ask=self._ask, out=self.out, errors=self.errors
        )

    def _ask(self) -> str:
        self.before_answer()
        return self.answers.pop(0) + "\n"

    def ran(self, *words: str) -> int:
        parser = argparse.ArgumentParser()
        add_undo_parts(parser)
        return undo_command(parser.parse_args(list(words)), self._parts)


def asked(made: Served, asker: Asker, *words: str) -> tuple[int, int]:
    """Run the command against the running service. Give both exit codes."""

    async def scene() -> tuple[int, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / SOCKET_FILE).exists(), "open its socket")
        code = await asyncio.to_thread(asker.ran, *words)
        stop_politely()
        return code, await ended(running)

    return asyncio.run(scene())


def test_the_service_shows_the_plan_and_undoes_the_run_at_your_yes(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "yes")

    assert asked(made, asker, SESSION, "1") == (0, 0)

    assert path.read_bytes() == OLD
    out = asker.out.getvalue()
    assert out.startswith(f"Undo of run 1 of session {SESSION}: 1 effect.\n")
    assert "Type yes to undo the 1" in out
    assert out.endswith(UNDONE.format(undone=1, left=0) + "\n")
    assert asker.errors.getvalue() == ""
    assert types_in_log(made.folder)[-2:] == ["undo_planned", "effects_undone"]


def test_anything_but_yes_leaves_the_folder_and_saves_nothing(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "no")

    assert asked(made, asker, SESSION, "1") == (0, 0)

    assert path.read_bytes() == NEW
    assert asker.out.getvalue().endswith(NOTHING_UNDONE + "\n")
    assert "undo_planned" not in types_in_log(made.folder)


def test_a_folder_changed_before_your_yes_shows_the_new_plan(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "yes")
    asker.before_answer = lambda: path.write_bytes(EDITED)

    assert asked(made, asker, SESSION, "1") == (0, 0)

    # Your edit is kept, and the new plan has nothing to say yes to.
    assert path.read_bytes() == EDITED
    out = asker.out.getvalue()
    assert out.count(f"Undo of run 1 of session {SESSION}") == 2
    assert out.endswith("Nothing can be undone.\n")
    assert asker.answers == []
    assert "undo_planned" not in types_in_log(made.folder)


def test_a_run_started_before_your_yes_refuses_it(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "yes")
    asker.before_answer = lambda: start_a_run(made.config)

    assert asked(made, asker, SESSION, "1") == (1, 0)

    assert path.read_bytes() == NEW
    assert asker.errors.getvalue() == RUN_WORKING + "\n"
    assert "undo_planned" not in types_in_log(made.folder)


def start_a_run(config: Config) -> None:
    """Save the start of a second run of the session, as the loop would."""
    history = History(SESSION)
    history.start().answered()
    saved = len(history.events)
    history.start(native_id="m2", run_id="run-2")

    async def step(stores: Stores) -> None:
        log = stores.log
        batch = [
            NewEvent(
                type=event.type,
                v=event.v,
                payload=event.payload,
                at=event.at,
                run_id=event.run_id,
                # A message carries the id made from its channel, as saved.
                event_id=event.event_id if event.type == "user_message" else None,
            )
            for event in history.events[saved:]
        ]
        appended = await log.append(SESSION, batch, saved)
        assert not isinstance(appended, Failure), appended

    # Your answer is read inside the command's own event loop, so the
    # store is written from a thread of its own.
    writing = threading.Thread(target=with_stores, args=(config, step))
    writing.start()
    writing.join()


def test_an_undo_waits_for_the_turn_going_on_to_end(short_tmp: Path) -> None:
    made = served(short_tmp, held=True)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "yes")

    async def scene() -> tuple[int, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        undoing = asyncio.ensure_future(asyncio.to_thread(asker.ran, SESSION, "1"))
        # Long enough for the plan to come if nothing held it back.
        await asyncio.sleep(0.3)
        assert asker.out.getvalue() == ""
        made.model.release()
        code = await asyncio.wait_for(undoing, 10)
        stop_politely()
        return code, await ended(running)

    assert asyncio.run(scene()) == (0, 0)
    assert path.read_bytes() == OLD


def test_a_cut_off_undo_is_finished_before_any_other_session_runs(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    path = pending_undo(made.config, SESSION)

    async def waiting_message(stores: Stores) -> None:
        assert not isinstance(
            await stores.inbox.accept(inbound("m9", session=OTHER)), Failure
        )

    with_stores(made.config, waiting_message)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: "run_end" in types_of(made.folder, OTHER), "run sess-b")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert path.read_bytes() == OLD
    order = all_events(made.folder)
    assert order.index((SESSION, "effects_undone")) < order.index(
        (OTHER, "run_started")
    )


def test_a_yes_for_a_plan_not_shown_is_refused(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)

    async def scene() -> tuple[list[JsonValue], int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket_path = made.folder / SOCKET_FILE
        await until(socket_path.exists, "open its socket")
        reader, writer = await asyncio.open_unix_connection(socket_path)
        ask = {
            "v": 1,
            "type": "undo_plan",
            "session": SESSION,
            "run": 1,
            "and_later": False,
            "effect": None,
            "all": False,
        }
        frames: list[JsonValue] = []
        writer.write(json.dumps(ask).encode() + b"\n")
        frames.append(json.loads(await reader.readline()))
        writer.write(json.dumps({"type": "undo_go", "plan_hash": "0" * 64}).encode())
        writer.write(b"\n")
        frames.append(json.loads(await reader.readline()))
        writer.close()
        stop_politely()
        return frames, await ended(running)

    frames, code = asyncio.run(scene())
    assert code == 0
    shown, refused = frames
    assert isinstance(shown, dict) and shown["type"] == "undo_shown"
    assert refused == {"type": "refused", "text": NOT_SHOWN}
    assert path.read_bytes() == NEW


def test_a_refusal_ends_the_command_with_its_text(short_tmp: Path) -> None:
    made = served(short_tmp)
    undoable(made.config, SESSION)
    asker = Asker(made.config)

    assert asked(made, asker, SESSION, "7") == (1, 0)

    assert asker.errors.getvalue() == f"Session {SESSION} has no run 7.\n"
    assert asker.out.getvalue() == ""


def test_a_service_whose_tools_cannot_put_files_back_refuses_an_undo(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    tooling = tooling_for(made.config, StubTools(made.clock))
    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, tooling=tooling)
    )
    path = undoable(made.config, SESSION)
    asker = Asker(made.config)

    assert asked(made, asker, SESSION, "1") == (1, 0)

    assert asker.errors.getvalue() == NO_UNDOER + "\n"
    assert path.read_bytes() == NEW


def types_of(folder: Path, session: str) -> list[str]:
    return [kind for found, kind in all_events(folder) if found == session]


def all_events(folder: Path) -> list[tuple[str, str]]:
    """Give each event's session and type, in the order they were saved."""
    connection = open_read_only(folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    try:
        rows = connection.execute(
            "SELECT session_id, type FROM events ORDER BY pos"
        ).fetchall()
    finally:
        connection.close()
    return [(str(row[0]), str(row[1])) for row in rows]
