"""The script that serves the whole service on a socket, run as the app runs it."""

import asyncio
import base64
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.owner_link.greeted import HELLO
from tests.owner_link.request_book import CONTRACT
from tests.owner_link.serve_real import READY

# Far longer than a start or a reply takes, so only a hang reaches it.
WAIT_S = 20


def started(folder: Path, *role: str) -> tuple[subprocess.Popen[str], Path]:
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.owner_link.serve_real", str(folder), *role],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    line = process.stdout.readline().strip()
    socket = folder.resolve() / "store" / "service.sock"
    assert line == READY.format(path=socket)
    return process, socket


def texts(timeline: JsonObject) -> list[JsonValue]:
    items = timeline["items"]
    assert isinstance(items, list)
    return [
        text["text"]
        for item in items
        if isinstance(item, dict) and isinstance(text := item.get("text"), dict)
    ]


async def greeted(socket: Path) -> LinkHelloReturns:
    client = OwnerSocketClient(socket)
    try:
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        return hello
    finally:
        await client.close()


async def chatted(socket: Path) -> tuple[LinkHelloReturns, list[JsonValue]]:
    # A message to the made-up model, and its reply read back once saved.
    client = OwnerSocketClient(socket)
    try:
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        started = await client.act(
            "session.start",
            {"request_id": "made-up-request", "text": "Hello there", "private": False},
        )
        assert isinstance(started, dict), started
        session = started["session"]
        assert isinstance(session, dict), session
        deadline = time.monotonic() + WAIT_S
        while True:
            timeline = await client.read("session.timeline", {"session": session["id"]})
            assert isinstance(timeline, dict), timeline
            said = texts(timeline)
            if len(said) == 2 or time.monotonic() > deadline:
                return hello, said
            await asyncio.sleep(0.05)
    finally:
        await client.close()


def test_the_served_service_answers_a_chat_and_stops_on_sigterm(
    short_tmp: Path,
) -> None:
    process, socket = started(short_tmp)
    try:
        hello, said = asyncio.run(chatted(socket))
        # The fake runs no model, so a reply shows the real service answered.
        assert hello.role == "service"
        assert said == ["Hello there", "Answer 1."]
    finally:
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=WAIT_S)
    assert code == 0
    assert not socket.exists()


def test_the_served_service_says_it_is_the_trial_when_asked(short_tmp: Path) -> None:
    process, socket = started(short_tmp, "--role", "trial")
    try:
        hello = asyncio.run(greeted(socket))
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=WAIT_S)
    assert hello.role == "trial"


def test_a_folder_reached_through_a_link_is_served_at_its_real_path(
    short_tmp: Path,
) -> None:
    # As /tmp is a link to /private/tmp on a Mac.
    (short_tmp / "real").mkdir()
    (short_tmp / "link").symlink_to(short_tmp / "real")
    process, socket = started(short_tmp / "link" / "served")
    try:
        hello = asyncio.run(greeted(socket))
    finally:
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=WAIT_S)
    assert hello.role == "service"
    assert code == 0


def reads_with_nothing_to_give() -> list[str]:
    # The reads the app may send with no params at all.
    methods = json.loads(CONTRACT.read_text(encoding="utf-8"))["method"]
    return [
        name
        for name, method in methods.items()
        if method["kind"] == "read"
        and name != "watch.close"
        and all(param[1].endswith("?") for param in method.get("params", []))
    ]


async def unanswered(socket: Path, reads: list[str]) -> dict[str, str]:
    client = OwnerSocketClient(socket)
    try:
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        refused: dict[str, str] = {}
        for read in reads:
            answer = await client.read(read, {})
            if isinstance(answer, Refusal):
                refused[read] = answer.reason
        return refused
    finally:
        await client.close()


def test_the_served_service_answers_every_read_that_needs_no_params(
    short_tmp: Path,
) -> None:
    # The app's pages read every capability. A read whose parts the served
    # service lacks stops it, and the replay of every request after it
    # fails, so each must answer, as on the service `app/main.py` builds.
    reads = reads_with_nothing_to_give()
    process, socket = started(short_tmp)
    try:
        refused = asyncio.run(unanswered(socket, reads))
    finally:
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=WAIT_S)
    assert "model.list" in reads
    assert refused == {}
    assert code == 0


async def added_and_read_back(socket: Path, table: bytes) -> JsonObject:
    # A text file added in one piece, then asked for by the id it was given.
    client = OwnerSocketClient(socket)
    try:
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        added = await client.read(
            "file.add",
            {
                "upload": "made-up-upload",
                "name": "tins.csv",
                "size": len(table),
                "offset": 0,
                "base64": base64.b64encode(table).decode("ascii"),
            },
        )
        assert isinstance(added, dict), added
        file = added["file"]
        assert isinstance(file, dict), added
        body = await client.read(
            "record.blob", {"blob": file["blob"], "offset": 0, "as_base64": True}
        )
        assert isinstance(body, dict), body
        return body
    finally:
        await client.close()


def test_the_served_service_takes_a_file_and_gives_its_bytes_back(
    short_tmp: Path,
) -> None:
    table = b"tin,count\r\ngreen tea,12\r\n"
    process, socket = started(short_tmp)
    try:
        body = asyncio.run(added_and_read_back(socket, table))
    finally:
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=WAIT_S)
    given = body["base64"]
    assert isinstance(given, str), body
    assert base64.b64decode(given) == table
    assert code == 0
