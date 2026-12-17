"""The first-frame protocol's lines on the socket, as the trial scripts write them.

The terminal chat and the code commands talk over the owner link. Only
the trial scripts and the simulation's terminal still send these frames,
until they move to the link too.
"""

import asyncio
import json
from typing import cast

from lamplighter.ports import JsonValue


async def read_frame(reader: asyncio.StreamReader) -> dict[str, JsonValue] | None:
    """Give the next frame, or None at the end or at a frame that is not JSON."""
    try:
        line = await reader.readuntil(b"\n")
        frame = json.loads(line.decode("utf-8"))
    except (
        asyncio.IncompleteReadError,
        asyncio.LimitOverrunError,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        RecursionError,
    ):
        return None
    if not isinstance(frame, dict):
        return None
    # JSON gives only text keys and JSON values.
    return cast(dict[str, JsonValue], frame)


async def write_frame(
    sending: asyncio.StreamWriter, frame: dict[str, JsonValue]
) -> bool:
    """Send one frame to the service, and say whether it went."""
    if sending.is_closing():
        return False
    try:
        sending.write(json.dumps(frame, ensure_ascii=False).encode("utf-8") + b"\n")
        await sending.drain()
    except OSError:
        return False
    return True
