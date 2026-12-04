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
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.adapters.sqlite import open_read_only
from lamplighter.app.chat import Stores, Tooling
from lamplighter.app.config import Config
from lamplighter.app.main import undo_parts
from lamplighter.app.service import NO_UNDOER, run_service
from lamplighter.app.service_undo import NOT_SHOWN
from lamplighter.app.undo import (
    ENDED_EARLY,
    NOTHING_UNDONE,
    add_undo_parts,
    undo_command,
)
from lamplighter.core.undo_offer import CUT_OFF, UNDONE
from lamplighter.core.worker import LOOK_S
from lamplighter.ports import BlobStore, Failure, JsonValue, NewEvent
from tests.pending_undo_kit import (
    NEW,
    OLD,
    pending_undo,
    say_yes,
    undoable,
    with_stores,
)
from tests.redaction_kit import NO_SECRETS
from tests.run_history import History, inbound
from tests.service_kit import (
    REAL_BOUND_S,
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
)
from tests.stub_tools import StubTools
from tests.test_undo_carried_on import SESSION, types_in_log
from tests.tooling_kit import tooling_for

type Frame = dict[str, JsonValue]
OTHER = "sess-b"
LATER = "2030-01-01T00:00:00.000Z"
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
        self.answered = 0
        self._parts = dataclasses.replace(
            undo_parts(config, FakeSecrets({}), NO_SECRETS),
            ask=self._ask,
            out=self.out,
            errors=self.errors,
        )

    def _ask(self) -> str:
        self.before_answer()
        self.answered += 1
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


ASK: Frame = {
    "v": 1,
    "type": "undo_plan",
    "session": SESSION,
    "run": 1,
    "and_later": False,
    "effect": None,
    "all": False,
}


def raw_undo(
    made: Served, ask: Frame, go: Callable[[str], Frame] | None
) -> list[Frame]:
    """Play the command with a plain connection, and give each frame the service sent.

    With `go`, the yes it gives for the shown plan's hash is sent after the
    first frame.
    """

    async def scene() -> list[Frame]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket_path = made.folder / SOCKET_FILE
        await until(socket_path.exists, "open its socket")
        reader, writer = await asyncio.open_unix_connection(socket_path)
        writer.write(json.dumps(ask).encode() + b"\n")
        frames: list[Frame] = [json.loads(await reader.readline())]
        shown = frames[0].get("plan_hash")
        if go is not None and isinstance(shown, str):
            writer.write(json.dumps(go(shown)).encode() + b"\n")
        while line := await reader.readline():
            frames.append(json.loads(line))
        writer.close()
        stop_politely()
        assert await ended(running) == 0
        return frames

    return asyncio.run(scene())


def another_hash(shown: str) -> Frame:
    return {"type": "undo_go", "plan_hash": "0" * 64}


def with_a_key_more(shown: str) -> Frame:
    return {"type": "undo_go", "plan_hash": shown, "made_up": 1}


def of_another_type(shown: str) -> Frame:
    return {"type": "line", "plan_hash": shown}


def with_no_text(shown: str) -> Frame:
    return {"type": "undo_go", "plan_hash": 7}


@pytest.mark.parametrize(
    ("go", "answer"),
    [
        (another_hash, [{"type": "refused", "text": NOT_SHOWN}]),
        # A yes that does not read undoes nothing, and is not answered.
        (with_a_key_more, []),
        (of_another_type, []),
        (with_no_text, []),
    ],
)
def test_a_yes_that_is_not_for_the_plan_shown_undoes_nothing(
    short_tmp: Path, go: Callable[[str], Frame], answer: list[Frame]
) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)

    shown, *rest = raw_undo(made, ASK, go)

    assert shown["type"] == "undo_shown"
    assert rest == answer
    assert path.read_bytes() == NEW
    assert "undo_planned" not in types_in_log(made.folder)


@pytest.mark.parametrize(
    ("scope", "text"),
    [
        ({"effect": 1}, "Name a run or an effect, not both."),
        ({"run": None}, "Name the run to undo, as the footer of its reply does."),
    ],
)
def test_a_frame_names_only_a_scope_the_command_could(
    short_tmp: Path, scope: Frame, text: str
) -> None:
    made = served(short_tmp)
    undoable(made.config, SESSION)

    assert raw_undo(made, ASK | scope, None) == [{"type": "refused", "text": text}]


def test_an_undo_cut_off_while_the_service_runs_is_finished_by_the_next(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config)

    async def scene() -> tuple[int, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / SOCKET_FILE).exists(), "open its socket")
        # Saved behind the service's back, so only the undo comes to it.
        await asyncio.to_thread(say_yes, made.config, SESSION)
        code = await asyncio.to_thread(asker.ran, SESSION, "1")
        stop_politely()
        return code, await ended(running)

    assert asyncio.run(scene()) == (0, 0)
    assert path.read_bytes() == OLD
    assert asker.out.getvalue() == CUT_OFF.format(undone=1, left=0) + "\n"


def test_your_yes_is_waited_for_with_the_worker_free(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "yes")

    async def scene() -> tuple[int, int]:
        loop = asyncio.get_running_loop()

        def a_chat_runs_first() -> None:
            loop.call_soon_threadsafe(made.api.message, "Hello.")
            deadline = time.monotonic() + REAL_BOUND_S
            while not sent_starting(made.api, "Answer 1."):
                assert time.monotonic() < deadline, "no run while the plan was read"
                time.sleep(0.002)

        asker.before_answer = a_chat_runs_first
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / SOCKET_FILE).exists(), "open its socket")
        code = await asyncio.to_thread(asker.ran, SESSION, "1")
        stop_politely()
        return code, await ended(running)

    assert asyncio.run(scene()) == (0, 0)
    assert path.read_bytes() == OLD


def test_a_stop_ends_an_undo_that_waits_for_a_turn(short_tmp: Path) -> None:
    made = served(short_tmp, held=True)
    path = undoable(made.config, SESSION)
    asker = Asker(made.config, "yes")

    async def scene() -> tuple[int, int]:
        loop = asyncio.get_running_loop()

        def a_turn_holds_the_worker() -> None:
            loop.call_soon_threadsafe(made.api.message, "Hello.")
            deadline = time.monotonic() + REAL_BOUND_S
            while made.model.begun == 0:
                assert time.monotonic() < deadline, "the model was not called"
                time.sleep(0.002)

        asker.before_answer = a_turn_holds_the_worker
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / SOCKET_FILE).exists(), "open its socket")
        undoing = asyncio.ensure_future(asyncio.to_thread(asker.ran, SESSION, "1"))
        await until(lambda: asker.answered == 1, "take your yes")
        # Time for the yes to reach the service and wait for the turn.
        await asyncio.sleep(0.1)
        stop_politely()
        exit_code = await ended(running)
        # The task that answered the undo has ended with the service: left
        # running, it would take the worker's lock and meet closed stores.
        answering = [
            task
            for task in asyncio.all_tasks()
            if "SocketTerminals.open" in repr(task.get_coro())
        ]
        assert answering == []
        return await asyncio.wait_for(undoing, REAL_BOUND_S), exit_code

    assert asyncio.run(scene()) == (1, 0)
    assert asker.errors.getvalue() == ENDED_EARLY + "\n"
    assert path.read_bytes() == NEW
    assert "undo_planned" not in types_in_log(made.folder)


def test_a_cut_off_undo_once_finished_no_longer_goes_first(short_tmp: Path) -> None:
    made = served(short_tmp)
    path = pending_undo(made.config, SESSION)

    async def two_messages(stores: Stores) -> None:
        # The other session's message came first, so it is taken first.
        later = dataclasses.replace(inbound("m8"), received_at=LATER)
        for made_message in (inbound("m9", session=OTHER), later):
            accepted = await stores.inbox.accept(made_message)
            assert not isinstance(accepted, Failure), accepted

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: path.read_bytes() == OLD, "finish the undo")
        await until(
            lambda: "effects_undone" in types_of(made.folder, SESSION), "save its end"
        )
        await asyncio.to_thread(with_stores, made.config, two_messages)
        # The worker looks again on its own within this.
        await made.clock.advance(LOOK_S)
        await until(
            lambda: types_of(made.folder, SESSION).count("run_end") == 2,
            "answer both",
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    starts = [found for found, kind in all_events(made.folder) if kind == "run_started"]
    assert starts[-2:] == [OTHER, SESSION]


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
    clock = made.clock

    def tooling(config: Config, blobs: BlobStore) -> Tooling:
        return tooling_for(config, StubTools(clock))(blobs)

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
