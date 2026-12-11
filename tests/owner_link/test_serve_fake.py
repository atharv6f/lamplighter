"""The script that serves the fake on a socket, run as the app's tests run it."""

import asyncio
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.owner_link.greeted import HELLO
from tests.owner_link.serve_fake import READY

# Far longer than a start takes, so only a hang reaches it.
WAIT_S = 20


def started(socket: Path, *role: str) -> subprocess.Popen[str]:
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.owner_link.serve_fake", str(socket), *role],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    line = process.stdout.readline().strip()
    assert line == READY.format(path=socket, role=role[-1] if role else "service")
    return process


async def asked(socket: Path) -> tuple[LinkHelloReturns, JsonObject]:
    client = OwnerSocketClient(socket)
    try:
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        status = await client.read("status.get", {})
        assert isinstance(status, dict), status
        return hello, status
    finally:
        await client.close()


def served(status: JsonObject) -> JsonObject:
    inner = status["status"]
    assert isinstance(inner, dict), inner
    return inner


@pytest.mark.parametrize(
    ("flags", "role"), [((), "service"), (("--role", "trial"), "trial")]
)
def test_the_served_fake_answers_hello_with_its_role_and_stops_on_sigterm(
    short_tmp: Path, flags: tuple[str, ...], role: str
) -> None:
    socket = short_tmp / "fake.sock"
    process = started(socket, *flags)
    try:
        hello, status = asyncio.run(asked(socket))
        assert hello.role == role
        assert served(status)["state"] == "serving"
    finally:
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=WAIT_S)
    assert code == 0
    assert not socket.exists()
