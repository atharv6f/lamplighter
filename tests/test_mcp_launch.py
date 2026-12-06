"""The start of a local connector server: its program's hash, folder and variables."""

import asyncio
import hashlib
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.mcp import Launcher, ServerLink, WallPrefix
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    ConnectorServer,
    Failure,
    NoSignIn,
    Secret,
    SignIn,
    StaticSignIn,
    StdioServer,
)
from tests.fake_clock import FakeClock

# A program that writes down what it was started with, then ends.
TELL = """
import json, os, sys
told = {"argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}
with open(os.environ["TELL_TO"], "w") as out:
    json.dump(told, out)
"""
TOKEN = "made-up-notes-token-1"


def sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Place:
    """A test's folder: the program, where it tells, and the servers' folder."""

    def __init__(self, root: Path) -> None:
        self.script = root / "tell.py"
        self.script.write_text(TELL)
        self.told = root / "told.json"
        self.connectors = root / "connectors"
        self.walls: list[tuple[str, str]] = []

    def server(
        self,
        command: Sequence[str] | None = None,
        sha: str | None = None,
        sign_in: SignIn | None = None,
        env: dict[str, str] | None = None,
    ) -> ConnectorServer:
        command = tuple(command or (sys.executable, "-I", str(self.script), "made-up"))
        shown = sign_in or StaticSignIn("static", expires=False)
        hashed = command[1] if shown.kind == "none" else command[0]
        transport = StdioServer(
            "stdio",
            command,
            sha or sha256(hashed),
            None if shown.kind == "none" else "NOTES_TOKEN",
            {"TELL_TO": str(self.told), **(env or {})},
        )
        return ConnectorServer("notes", transport, shown, 30, (), (), {}, None)

    def wall(self, program: str, folder: str) -> tuple[str, ...]:
        self.walls.append((program, folder))
        return ()

    def launcher(self, server: ConnectorServer) -> Launcher:
        return launcher_of(server, str(self.connectors), self.wall)

    def start(
        self, server: ConnectorServer, token: Secret | None = None
    ) -> StdioTransport | SessionFailure | Failure:
        async def started() -> StdioTransport | SessionFailure | Failure:
            got = await self.launcher(server).start(token)
            if isinstance(got, StdioTransport):
                # The program ends by itself once it has told.
                while not got.ended:
                    await asyncio.sleep(0.01)
                await got.close()
            return got

        return asyncio.run(started())

    def told_env(self) -> dict[str, Any]:
        return json.loads(self.told.read_text())


def launcher_of(server: ConnectorServer, folder: str, wall: WallPrefix) -> Launcher:
    assert isinstance(server.transport, StdioServer)
    return Launcher(server.name, server.transport, server.sign_in, folder, wall)


@pytest.fixture
def place(tmp_path: Path) -> Place:
    return Place(tmp_path)


def test_the_program_gets_its_variables_its_folder_and_nothing_of_the_harness(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MADE_UP_HARNESS_KEY", "made-up-harness-value")
    server = place.server(env={"NOTES_MODE": "made-up", "LC_ALL": "en_US.UTF-8"})
    got = place.start(server, Secret("connector_notes", TOKEN))
    assert isinstance(got, StdioTransport), got
    told = place.told_env()
    folder = str(place.connectors / "notes")
    assert told["argv"] == ["made-up"]
    assert told["cwd"] == os.path.realpath(folder)
    # Python sets LC_CTYPE itself when it finds the C locale, and macOS adds
    # its text encoding; neither came from the launcher.
    for added_by_the_child in ("LC_CTYPE", "__CF_USER_TEXT_ENCODING"):
        told["env"].pop(added_by_the_child, None)
    assert told["env"] == {
        "TELL_TO": str(place.told),
        "NOTES_MODE": "made-up",
        "NOTES_TOKEN": TOKEN,
        "HOME": folder,
        "TMPDIR": folder,
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
    }
    assert (place.connectors / "notes").stat().st_mode & 0o777 == 0o700


def test_the_wall_is_given_the_program_and_folder_and_goes_first(
    place: Place,
) -> None:
    server = place.server()
    calls: list[tuple[str, str]] = []

    def env_wall(program: str, folder: str) -> tuple[str, ...]:
        calls.append((program, folder))
        # `env` runs the command after it, with one more variable.
        return ("/usr/bin/env", "WALLED=yes")

    async def started() -> None:
        got = await launcher_of(server, str(place.connectors), env_wall).start(None)
        assert isinstance(got, StdioTransport), got
        while not got.ended:
            await asyncio.sleep(0.01)
        await got.close()

    asyncio.run(started())
    assert calls == [(sys.executable, str(place.connectors / "notes"))]
    assert place.told_env()["env"]["WALLED"] == "yes"


def test_a_program_whose_hash_changed_is_never_started(place: Place) -> None:
    got = place.start(place.server(sha="0" * 64))
    assert got == Failure(
        "denied",
        "none",
        "The notes program is not the one you reviewed: its hash changed.",
        "ToolProvider/mcp",
    )
    assert not place.told.exists()
    assert place.walls == []
    assert not place.connectors.exists()


def test_a_program_that_is_not_there_is_not_started(place: Place) -> None:
    missing = str(place.script.parent / "gone")
    got = place.start(place.server(command=(missing,), sha="0" * 64))
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")
    assert got.message == (
        "The notes program could not be read, so it was not started:"
        " No such file or directory."
    )


@pytest.mark.parametrize("kind", ["pipe", "device"])
def test_a_program_that_is_not_a_regular_file_is_not_read(
    place: Place, kind: str
) -> None:
    # A pipe would never end, and a device such as /dev/zero never ends.
    path = place.script.parent / "pipe"
    if kind == "pipe":
        os.mkfifo(path)
    else:
        path = Path("/dev/null")
    got = place.start(place.server(command=(str(path),), sha="0" * 64))
    assert got == Failure(
        "unavailable",
        "none",
        "The notes program is not a regular file, so it was not started.",
        "ToolProvider/mcp",
    )


def test_a_folder_made_open_before_is_closed_again(place: Place) -> None:
    folder = place.connectors / "notes"
    folder.mkdir(parents=True, mode=0o755)
    folder.chmod(0o755)
    assert isinstance(place.start(place.server()), StdioTransport)
    assert folder.stat().st_mode & 0o777 == 0o700


def test_a_folder_that_cannot_be_made_starts_nothing(place: Place) -> None:
    place.connectors.write_text("made-up file in the way")
    got = place.start(place.server())
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")
    assert got.message.startswith("The notes server's folder could not be made")
    assert not place.told.exists()


def test_the_bench_server_s_script_is_the_program_checked(place: Place) -> None:
    # Its first word is the bench's own Python, whose hash is not in the file.
    command = (sys.executable, str(place.script), "made-up")
    server = place.server(command=command, sign_in=NoSignIn("none"))
    assert server.transport.kind == "stdio"
    assert server.transport.command_sha256 == sha256(str(place.script))
    got = place.start(server)
    assert isinstance(got, StdioTransport), got
    assert "NOTES_TOKEN" not in place.told_env()["env"]
    assert place.walls == [(str(place.script), str(place.connectors / "notes"))]


def test_a_refused_start_is_the_link_s_failure_and_is_tried_again(
    place: Place,
) -> None:
    launcher = place.launcher(place.server(sha="0" * 64))
    starts: list[Secret | None] = []

    async def counted(
        token: Secret | None,
    ) -> StdioTransport | SessionFailure | Failure:
        starts.append(token)
        return await launcher.start(token)

    link = ServerLink("notes", {}, counted, FakeClock(), print, "0", None)

    async def scenario() -> list[object]:
        return [await link.ready(None, 5) for _ in range(2)]

    first, second = asyncio.run(scenario())
    assert first == second
    assert isinstance(first, Failure) and (first.kind, first.effect) == (
        "denied",
        "none",
    )
    # Not held back: the program is checked again at the next call.
    assert len(starts) == 2
