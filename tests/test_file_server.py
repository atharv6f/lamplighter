"""Tests for the server that runs a model file while the model is in use."""

import asyncio
import dataclasses
import os
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from lamplighter.app.file_server import (
    FileServer,
    FileServerParts,
    ServedFile,
)
from lamplighter.ports import Failure
from tests.child_env import ADDED_ON_A_MAC
from tests.made_up_llama_server import starts, write_server
from tests.model_files.made_up_gguf import write
from tests.test_tried_server import PacedClock

WAIT_S = 30.0


class Place:
    """A made-up program, a folder of models, and the server under test."""

    def __init__(self, tmp_path: Path, *models: str) -> None:
        self.program: Path | Failure = write_server(tmp_path / "bin" / "llama-server")
        self.models = tmp_path / "models"
        self.models.mkdir()
        self.sockets: list[Path] = []
        self.log = tmp_path / "logs" / "model.log"
        for model in models:
            (self.models / f"{model}.gguf").write_bytes(b"made up")
        self.server = FileServer(
            FileServerParts(
                program=self._program,
                folder=self._folder,
                log=self.log,
                home=tmp_path,
                clock=PacedClock(),
            )
        )

    async def _program(self) -> Path | Failure:
        return self.program

    def _folder(self) -> Path:
        # A test's own folder may have a path too long for a socket.
        self.sockets.append(Path(tempfile.mkdtemp(prefix="ll-")))
        return self.sockets[-1]

    def file(self, model: str) -> ServedFile:
        return ServedFile(self.models / f"{model}.gguf", model, 32_768)

    async def call(self, model: str, seconds: float = WAIT_S) -> Path | Failure:
        async with self.server.serving(self.file(model), seconds) as socket:
            if isinstance(socket, Path):
                await _ready(socket)
            return socket

    def pids(self) -> list[int]:
        return [start["pid"] for start in starts(self.models)]

    def up(self) -> list[int]:
        return [pid for pid in self.pids() if _is_up(pid)]


async def _ready(socket: Path) -> None:
    # A call is given a server that answers, never one still loading.
    transport = httpx.AsyncHTTPTransport(uds=str(socket))
    async with httpx.AsyncClient(transport=transport) as http:
        assert (await http.get("http://model/health")).status_code == 200


def _is_up(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def scene(place: Place, test: Callable[[], Awaitable[None]]) -> None:
    async def run() -> None:
        try:
            await test()
        finally:
            place.server.end()

    asyncio.run(asyncio.wait_for(run(), WAIT_S))
    # Whatever a test did, nothing it started is left.
    assert place.up() == []
    assert not any(folder.exists() for folder in place.sockets)


def test_the_first_call_starts_the_server_and_the_next_finds_it(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "slow")

    async def test() -> None:
        assert place.pids() == []
        first = await place.call("slow")
        assert first == place.sockets[0] / "model.sock"
        assert await place.call("slow") == first
        assert place.up() == place.pids()
        assert len(place.pids()) == 1

    scene(place, test)


def test_two_calls_at_once_start_one_server(tmp_path: Path) -> None:
    place = Place(tmp_path, "slow")

    async def test() -> None:
        both = await asyncio.gather(place.call("slow"), place.call("slow"))
        assert both[0] == both[1]
        assert len(place.pids()) == 1

    scene(place, test)


def test_the_server_is_given_the_file_a_socket_and_nothing_of_your_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLAMA_ARG_AGENT", "1")
    monkeypatch.setenv("MADE_UP_KEY", "made-up")
    place = Place(tmp_path, "a")

    async def test() -> None:
        socket = await place.call("a")
        [start] = starts(place.models)
        given = dict(zip(start["args"][::2], start["args"][1::2], strict=False))
        assert given["--host"] == str(socket)
        assert given["--model"] == str(place.models / "a.gguf")
        assert (given["--alias"], given["--ctx-size"]) == ("a", "32768")
        assert "--port" not in given
        assert "--offline" in start["args"]
        allowed = {"HOME", "PATH", "LC_CTYPE", ADDED_ON_A_MAC}
        assert set(start["env"]) <= allowed
        assert place.sockets[0].stat().st_mode & 0o077 == 0
        assert place.log.read_text().startswith("made-up words\n")

    scene(place, test)


def test_a_model_is_given_the_file_it_sees_images_with(tmp_path: Path) -> None:
    place = Place(tmp_path, "a")
    projector = place.models / "mmproj-a.gguf"

    async def test() -> None:
        seeing = dataclasses.replace(place.file("a"), projector=projector)
        assert isinstance(await place.call("a"), Path)
        async with place.server.serving(seeing, WAIT_S) as socket:
            assert isinstance(socket, Path)
        blind, sees = (start["args"] for start in starts(place.models))
        assert "--mmproj" not in blind
        assert sees[sees.index("--mmproj") + 1] == str(projector)

    scene(place, test)


@pytest.mark.parametrize(
    ("kind", "flags"),
    [
        ("muse-glimmer", {"--reasoning-effort": "low"}),
        ("qwen4exp", {"--min-p": "0"}),
        ("made", {}),
    ],
)
def test_a_kind_of_model_is_started_with_flags_of_its_own(
    tmp_path: Path, kind: str, flags: dict[str, str]
) -> None:
    place = Place(tmp_path, "a")
    write(place.models / "a.gguf", {"general.architecture": kind})

    async def test() -> None:
        assert isinstance(await place.call("a"), Path)
        [start] = starts(place.models)
        args = start["args"]
        own = {"--reasoning-effort", "--min-p"}
        assert {f: args[args.index(f) + 1] for f in own if f in args} == flags

    scene(place, test)


def test_another_file_waits_for_the_calls_there_are_then_takes_its_place(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "a", "b")

    async def test() -> None:
        async with place.server.serving(place.file("a"), WAIT_S):
            other = asyncio.create_task(place.call("b"))
            await asyncio.sleep(0.1)
            assert not other.done()
            assert len(place.pids()) == 1
        assert isinstance(await other, Path)
        first, second = place.pids()
        assert place.up() == [second]
        assert first != second

    scene(place, test)


def test_another_file_waits_for_the_last_of_two_calls(tmp_path: Path) -> None:
    place = Place(tmp_path, "a", "b")

    async def test() -> None:
        async with place.server.serving(place.file("a"), WAIT_S):
            assert isinstance(await place.call("a"), Path)
            other = asyncio.create_task(place.call("b"))
            await asyncio.sleep(0.1)
            assert not other.done()
            assert len(place.pids()) == 1
        assert isinstance(await other, Path)

    scene(place, test)


def test_a_call_that_waits_too_long_for_its_turn_gives_up(tmp_path: Path) -> None:
    place = Place(tmp_path, "a", "b")

    async def test() -> None:
        async with place.server.serving(place.file("a"), WAIT_S):
            late = await place.call("b", 0.1)
            assert isinstance(late, Failure) and late.kind == "timeout"
        # The turn it held is free again, and the first server still up.
        assert isinstance(await place.call("a"), Path)
        assert len(place.pids()) == 1

    scene(place, test)


def test_a_server_that_does_not_start_in_time_is_stopped(tmp_path: Path) -> None:
    place = Place(tmp_path, "never", "a")

    async def test() -> None:
        late = await place.call("never", 1.0)
        assert isinstance(late, Failure) and late.kind == "timeout"
        assert len(place.pids()) == 1
        assert place.up() == []
        assert isinstance(await place.call("a"), Path)

    scene(place, test)


async def _cancelled_while_loading(place: Place, model: str) -> None:
    """Begin a call for the model, and cancel it once its server was started."""
    call = asyncio.create_task(place.call(model))
    while not place.pids():
        await asyncio.sleep(0.01)
    call.cancel()
    await asyncio.wait({call})


def test_a_server_whose_call_is_cancelled_goes_on_loading_for_the_next(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "slow")

    async def test() -> None:
        await _cancelled_while_loading(place, "slow")
        # The next call gets a server that answers, and it is the same one.
        assert isinstance(await place.call("slow"), Path)
        assert place.up() == place.pids()
        assert len(place.pids()) == 1

    scene(place, test)


def test_another_file_does_not_wait_for_a_server_no_call_needs(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "never", "a")

    async def test() -> None:
        await _cancelled_while_loading(place, "never")
        assert isinstance(await place.call("a"), Path)
        _, second = place.pids()
        assert place.up() == [second]

    scene(place, test)


def test_a_call_that_ran_out_of_time_stops_a_server_left_loading(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "never")

    async def test() -> None:
        await _cancelled_while_loading(place, "never")
        late = await place.call("never", 0.5)
        assert isinstance(late, Failure) and late.kind == "timeout"
        assert place.up() == []

    scene(place, test)


def test_a_file_the_server_cannot_run_says_what_the_server_said(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "broken")

    async def test() -> None:
        failed = await place.call("broken")
        assert isinstance(failed, Failure)
        assert failed.kind == "fatal"
        assert failed.message == "llama.cpp could not run broken.gguf."
        assert "made-up weights are broken" in str(failed.detail)

    scene(place, test)


def test_a_server_that_died_is_started_again(tmp_path: Path) -> None:
    place = Place(tmp_path, "a")

    async def test() -> None:
        await place.call("a")
        [pid] = place.pids()
        os.kill(pid, 9)
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        assert isinstance(await place.call("a"), Path)
        assert len(place.pids()) == 2
        # What the first one wrote does not pile up.
        assert place.log.read_text().count("made-up words") == 1

    scene(place, test)


def test_the_end_stops_the_server_and_a_later_call_starts_it_again(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "a")

    async def test() -> None:
        place.server.end()
        await place.call("a")
        place.server.end()
        assert place.up() == []
        assert not place.sockets[0].exists()
        await place.call("a")
        assert len(place.up()) == 1

    scene(place, test)


def test_a_file_that_is_gone_and_a_missing_program_start_nothing(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, "a")

    async def test() -> None:
        assert place.server.ready(place.file("a")) is None
        gone = await place.call("gone")
        assert isinstance(gone, Failure) and gone.kind == "fatal"
        assert gone == place.server.ready(place.file("gone"))
        place.program = Failure("unavailable", "none", "made-up lost network", "t")
        assert await place.call("a") == place.program
        assert place.pids() == []

    scene(place, test)
