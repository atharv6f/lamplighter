"""Recorded conversations with the fake: the lines a client sends and the lines it gets.

The app's own tests read these files to check its decoder against the
service's real wire. Each is written from a script below, played through the
socket's own server, and a test plays each script again and compares, so a
file can never go stale. A conversation the service ends stops at its last
answer. `README.md` beside the files gives their line format.

    uv run python -m tests.owner_link.record   # write every file again
"""

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import FRAME_BYTES
from tests.owner_link.fake import FakeService
from tests.owner_link.served import served

FOLDER = Path(__file__).resolve().parent / "conversations"
CLIENT = {"name": "test", "version": "0.0.1"}

# Each conversation is the requests a client sends, in order, on one
# connection. The service's lines are worked out by the fake.
SCRIPTS: dict[str, list[tuple[str, JsonObject]]] = {
    "first_call": [
        ("link.hello", {"protocols": [1], "client": CLIENT}),
        ("status.get", {}),
    ],
    "before_hello": [
        ("status.get", {}),
        ("link.hello", {"protocols": [1], "client": CLIENT}),
    ],
    "refusals": [
        ("link.hello", {"protocols": [9], "client": CLIENT}),
        ("link.hello", {"protocols": [1], "client": CLIENT}),
        ("made_up.call", {}),
        ("status.get", {"made_up_field": 1}),
    ],
}


def _recorded(sender: str, wire_line: bytes) -> bytes:
    # Says who sent each line, since the service's own notifications have a
    # "method" too.
    return line_of({"from": sender, "line": json.loads(wire_line)})


async def _played(path: Path, script: list[tuple[str, JsonObject]]) -> list[bytes]:
    reader, writer = await asyncio.open_unix_connection(path, limit=FRAME_BYTES)
    lines: list[bytes] = []
    try:
        for number, (method, params) in enumerate(script, start=1):
            sent = line_of(
                {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
            )
            try:
                writer.write(sent)
                await writer.drain()
            except ConnectionError:
                break
            answered = await read_line(reader)
            if not answered:
                break
            lines += [_recorded("client", sent), _recorded("service", answered)]
    finally:
        writer.close()
    return lines


def conversation(name: str) -> bytes:
    """Give the file of one conversation, as the fake answers it now."""
    # A socket's path must be short, so the folder is made in /tmp.
    folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="ll", dir="/tmp")))
    try:
        with served(folder, FakeService().connect) as path:
            return b"".join(asyncio.run(_played(path, SCRIPTS[name])))
    finally:
        shutil.rmtree(folder)


def path_of(name: str) -> Path:
    """Give where a conversation's file is kept."""
    return FOLDER / f"{name}.jsonl"


def main() -> int:
    """Write every conversation's file."""
    for name in SCRIPTS:
        path_of(name).write_bytes(conversation(name))
        print(f"Wrote {path_of(name)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
