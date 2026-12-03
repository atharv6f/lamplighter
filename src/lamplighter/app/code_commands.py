"""The code command: a coding chat on a new session, carried on in the service."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import TerminalChannel
from lamplighter.app.socket_client import (
    VERSION,
    Refused,
    Unanswered,
    ask_holders,
    attach_with,
)
from lamplighter.core import workspaces_text
from lamplighter.ports import Failure, JsonValue, Workspace, is_id, visible_text

NO_SERVICE = (
    "No service answers. A coding session runs only in the service:"
    " start it with lamplighter service start."
)
DIFF_CUT = "[The diff is cut here: the rest is too long to keep.]"
NOT_TAKEN = (
    "The service did not take the ask. It may run an older version of this"
    " program, which lamplighter service update cures, or be stuck:"
    " lamplighter service status says how it is."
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


async def list_workspaces(workspace: Workspace, parts: CodeParts) -> int:
    """Show each workspace, with the session whose open run holds it, if any.

    Only the service knows which runs are open and holds them, so it is
    asked; with no service running, no run is open. A refusal, as in safe
    mode, or no answer, is said, and nothing is listed, since a list that
    shows no holder could be wrong.
    """
    holders = await ask_holders(parts.socket, parts.frame_bytes)
    if isinstance(holders, Refused):
        parts.errors.write(f"{holders.text}\n")
        return 1
    if isinstance(holders, Unanswered):
        parts.errors.write(f"{NOT_TAKEN}\n")
        return 1
    infos = await workspace.workspaces()
    if isinstance(infos, Failure):
        parts.errors.write(f"The workspaces could not be listed: {infos.message}\n")
        return 1
    parts.writer.write(
        f"{workspaces_text(infos, {} if holders is None else holders)}\n"
    )
    return 0


async def show_diff(workspace: Workspace, workspace_id: str, parts: CodeParts) -> int:
    """Show the change of a workspace's newest save from its base.

    Every character a reader could not see is shown as its code point,
    since the change was written by a run that may have read text from
    outside. Only the copies are read: the service is not asked.
    """
    if not is_id(workspace_id):
        parts.errors.write(f"The workspace id {workspace_id!r} breaks the id rule.\n")
        return 1
    newest = await workspace.newest(workspace_id)
    if isinstance(newest, Failure):
        parts.errors.write(f"{newest.message}\n")
        return 1
    if newest is None:
        parts.writer.write(f"No save of workspace {workspace_id} has run yet.\n")
    elif newest.problem is not None:
        said = f"The newest save of workspace {workspace_id} did not go through:"
        parts.writer.write(f"{said} {visible_text(newest.problem)}\n")
    elif not newest.files:
        parts.writer.write(f"Workspace {workspace_id} changes nothing from its base.\n")
    else:
        parts.writer.write(visible_text(newest.diff_text))
        if newest.diff_cut:
            # The cut falls anywhere in a line: the note goes on a line of
            # its own, so it does not read as part of the file.
            if not newest.diff_text.endswith("\n"):
                parts.writer.write("\n")
            parts.writer.write(f"{DIFF_CUT}\n")
    return 0
