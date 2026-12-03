"""The code command: a coding chat on a new session, carried on in the service."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import TerminalChannel
from lamplighter.app.socket_client import VERSION, Unanswered, attach_with
from lamplighter.ports import JsonValue

NO_SERVICE = (
    "No service answers. A coding session runs only in the service:"
    " start it with lamplighter service start."
)
NOT_TAKEN = (
    "The service did not take the ask. It may run an older version of this"
    " program: run lamplighter service update."
)


@dataclass(frozen=True)
class CodeParts:
    """What the code command talks through.

    `socket` is the service's socket file, `terminal` makes the chat for a
    session id, and `frame_bytes` is the longest frame the service may send.
    """

    socket: Path
    terminal: Callable[[str], TerminalChannel]
    writer: TextIO
    errors: TextIO
    frame_bytes: int


async def start_coding(
    repo: str, base: str | None, private: bool, parts: CodeParts
) -> int:
    """Talk to a new coding session on `repo`, whose first line asks for its copy.

    `base` is a branch or a commit of the repository, or None for its
    default branch. With no service running it is refused, since only the
    service carries a coding session on: a chat of its own has no coding
    lane. A service that closes with no answer is said to, with how to
    update it, since an older one does not know the ask.
    """
    ask: dict[str, JsonValue] = {
        "v": VERSION,
        "type": "code",
        "repo": repo,
        "base": base,
        "private": private,
    }
    talked = await attach_with(
        parts.socket, ask, parts.terminal, parts.writer, parts.errors, parts.frame_bytes
    )
    if talked is None:
        parts.errors.write(f"{NO_SERVICE}\n")
        return 1
    if isinstance(talked, Unanswered):
        parts.errors.write(f"{NOT_TAKEN}\n")
        return 1
    return talked
