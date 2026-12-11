"""Recorded conversations with the fake: the lines a client sends and the lines it gets.

The app's own tests read these files to check its decoder against the
service's real wire. Each is written from a script below, and a test plays
each script again and compares, so a file can never go stale.

    uv run python -m tests.owner_link.record   # write every file again
"""

import asyncio
import sys
from pathlib import Path

from lamplighter.adapters.owner_rpc import Request, answer, line_of
from lamplighter.ports.json_value import JsonObject
from tests.owner_link.fake import FakeService

FOLDER = Path(__file__).resolve().parent / "conversations"
CLIENT = {"name": "test", "version": "0.0.1"}

# Each conversation is the requests a client sends, in order, on one
# connection. The service's lines are worked out by the fake.
SCRIPTS: dict[str, list[tuple[str, JsonObject]]] = {
    "first_call": [
        ("link.hello", {"protocols": [1], "client": CLIENT}),
        ("status.get", {}),
    ],
    "refusals": [
        ("status.get", {}),
        ("made_up.call", {}),
        ("link.hello", {"protocols": [9], "client": CLIENT}),
        ("link.hello", {"protocols": [1], "client": CLIENT}),
        ("made_up.call", {}),
        ("status.get", {"made_up_field": 1}),
    ],
}


async def _played(script: list[tuple[str, JsonObject]]) -> list[bytes]:
    connection = FakeService().connect()
    lines: list[bytes] = []
    for number, (method, params) in enumerate(script, start=1):
        request = Request(number, method, params)
        sent = {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
        lines += [line_of(sent), line_of((await answer(connection, request)).message)]
    return lines


def conversation(name: str) -> bytes:
    """Give the file of one conversation, as the fake answers it now."""
    return b"".join(asyncio.run(_played(SCRIPTS[name])))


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
