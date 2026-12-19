"""A server that plays the service at its socket, answering as a test says."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.ports import JsonValue

FRAME_BYTES = 1 << 22
WAIT_S = 5.0
type Frame = dict[str, JsonValue]


@dataclass
class Played:
    """A server that plays the service: it gives each chat to `answer`."""

    path: Path
    answer: Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]
    frames: list[Frame] = field(default_factory=lambda: list[Frame]())

    async def read(self, reader: asyncio.StreamReader) -> Frame | None:
        line = await reader.readline()
        if not line:
            return None
        frame: Frame = json.loads(line)
        self.frames.append(frame)
        return frame


def write(writer: asyncio.StreamWriter, frame: Frame) -> None:
    """Write one frame as a line of JSON."""
    writer.write(json.dumps(frame).encode() + b"\n")


async def with_server[T](played: Played, chat: Awaitable[T]) -> T:
    """Run the chat against the server, and raise what the server's side raised."""
    answering: list[asyncio.Task[None]] = []

    async def answer(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        answering.append(asyncio.ensure_future(played.answer(reader, writer)))
        try:
            await asyncio.wait([answering[-1]])
        finally:
            writer.close()

    server = await asyncio.start_unix_server(answer, played.path)
    try:
        code = await asyncio.wait_for(chat, WAIT_S)
    finally:
        server.close()
        server.close_clients()
        await server.wait_closed()
    if answering:
        await asyncio.wait(answering, timeout=WAIT_S)
    for task in answering:
        # An assert on the server's side fails the test.
        task.result()
    return code
