"""The code and review commands, and the list, diff and discard of copies."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import TerminalChannel
from lamplighter.app.copy_info import info_of
from lamplighter.app.link_chat import (
    ChatTalk,
    NewSession,
    review_over_link,
    start_over_link,
)
from lamplighter.app.link_copies import (
    Refused,
    Unanswered,
    copy_holders,
    discard_copy,
)
from lamplighter.core import workspaces_text
from lamplighter.ports import (
    Failure,
    IdSource,
    JsonObject,
    Snapshot,
    Workspace,
    is_id,
    owner_wire,
    repos_in,
    visible_text,
)
from lamplighter.ports import owner_records as records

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
NO_DISCARD_SERVICE = (
    "No service answers. Only the service discards a copy, so that no run"
    " works in it as it goes: start it with lamplighter service start."
)
DISCARD_QUESTION = "Type the workspace id to discard it: "
DISCARD_GOES = (
    "Discarding removes the copy, every save of it and its branches,"
    " and any work in it not saved."
)
NOTHING_DISCARDED = "Nothing was discarded."
DISCARD_WAITS = "The service discards it once the coding lane's turn ends."
ALREADY_DISCARDED = (
    "Workspace {workspace_id} is already discarded. Anything a discard that"
    " was cut off left goes when the service next starts."
)
HELD = (
    "Workspace {workspace_id} is held by the open run of session {session_id}."
    " Discard it once that run ends."
)
DISCARD_UNANSWERED = (
    "The service ended without saying whether workspace {workspace_id} is"
    " discarded. lamplighter code list shows whether it is. A discard that"
    " was cut off is finished when the service next starts."
)


@dataclass(frozen=True)
class CodeParts:
    """What the code command talks through.

    `socket` is the service's socket file, and `terminal` makes the chat
    for a session id. `ask` shows a question and gives the line you type,
    or None when the input has ended. `ids` gives each act its request's id.
    """

    socket: Path
    terminal: Callable[[str], TerminalChannel]
    writer: TextIO
    errors: TextIO
    ask: Callable[[str], str | None]
    ids: IdSource


async def start_coding(
    repo: str, base: str | None, private: bool, parts: CodeParts
) -> int:
    """Talk to a new coding session on `repo`, which your first line starts.

    `repo` may name several on GitHub at once, as `owner/one+owner/two`.
    `base` is a branch or a commit of the repository, or None for its
    default branch. With no service running it is refused, since only the
    service carries a coding session on: a chat of its own has no coding
    lane.
    """

    def params(text: str, request_id: str) -> JsonObject:
        start = records.CodeStartParams(
            repos=repos_in(repo),
            base=base,
            private=private,
            text=text,
            request_id=request_id,
        )
        return owner_wire.to_wire(start)

    new = NewSession("code.start", private, params)
    return _said_when_none(
        await start_over_link(parts.socket, new, _talk(parts)), parts
    )


async def start_review(repo: str, pull: int, base: str | None, parts: CodeParts) -> int:
    """Talk to a new review session on pull request `pull` of `repo`.

    `base` is the branch the review is made against, or None for the
    repository's default branch. The service puts the session's first
    message, so the review starts with no words of yours. With no service
    running it is refused, as a coding chat is.
    """

    def params(request_id: str) -> records.CodeReviewParams:
        return records.CodeReviewParams(
            repo=repo, pull=pull, base=base, request_id=request_id
        )

    reviewed = await review_over_link(parts.socket, params, _talk(parts))
    return _said_when_none(reviewed, parts)


async def code_on_copy(workspace_id: str, private: bool, parts: CodeParts) -> int:
    """Talk to a new coding session, which your first line starts in a copy.

    The service refuses a copy that is not ready, that an open run holds,
    or whose privacy is not the session's. The new session works in the
    copy as its last run left it, with its saves.
    """

    def params(text: str, request_id: str) -> JsonObject:
        carry_on = records.CodeCarryOnParams(
            workspace=workspace_id, private=private, text=text, request_id=request_id
        )
        return owner_wire.to_wire(carry_on)

    new = NewSession("code.carry_on", private, params)
    return _said_when_none(
        await start_over_link(parts.socket, new, _talk(parts)), parts
    )


def _talk(parts: CodeParts) -> ChatTalk:
    # Only the text of what the terminal reads is sent, so the session it
    # is made for does not matter.
    return ChatTalk(
        partial(parts.terminal, ""), parts.writer, parts.errors, parts.ids.new_id
    )


def _said_when_none(talked: int | None, parts: CodeParts) -> int:
    if talked is None:
        parts.errors.write(f"{NO_SERVICE}\n")
        return 1
    return talked


async def list_workspaces(workspace: Workspace, parts: CodeParts) -> int:
    """Show each workspace, with the session whose open run holds it, if any.

    Only the service knows which runs are open and holds them, so it is
    asked; with no service running, no run is open. A refusal, as in safe
    mode, or no answer, is said, and nothing is listed, since a list that
    shows no holder could be wrong.
    """
    holders = await copy_holders(parts.socket)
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


async def discard_workspace(
    workspace: Workspace, workspace_id: str, parts: CodeParts
) -> int:
    """Have the service discard a copy, once you have seen it and typed its id.

    Refused while an open run holds the copy, as the service says, and the
    service checks that again before it discards, with the newest save you
    were shown. The copy's saves and its branches go with it, so you type
    its id again as your yes, and the service compares it. The discard
    goes ahead once the coding lane's turn ends, which the command waits
    for.
    """
    if not is_id(workspace_id):
        parts.errors.write(f"The workspace id {workspace_id!r} breaks the id rule.\n")
        return 1
    if not await _held_by_no_run(workspace_id, parts):
        return 1
    shown = await _shown(workspace, workspace_id, parts)
    if isinstance(shown, Failure):
        parts.errors.write(f"{shown.message}\n")
        return 1
    if isinstance(shown, Discarded):
        return 0
    typed = parts.ask(DISCARD_QUESTION)
    if typed is None:
        parts.writer.write(f"{NOTHING_DISCARDED}\n")
        return 0
    parts.writer.write(f"{DISCARD_WAITS}\n")
    # A save that did not go through has no commit, and reads as no save.
    commit = None if shown is None else shown.commit
    answer = await discard_copy(
        parts.socket, workspace_id, commit, typed, parts.ids.new_id()
    )
    if isinstance(answer, str):
        parts.writer.write(f"{answer}\n")
        return 0
    if answer is None:
        parts.errors.write(f"{NO_DISCARD_SERVICE}\n")
    elif isinstance(answer, Refused):
        parts.errors.write(f"{answer.text}\n")
    else:
        parts.errors.write(f"{DISCARD_UNANSWERED.format(workspace_id=workspace_id)}\n")
    return 1


@dataclass(frozen=True)
class Discarded:
    """The copy is discarded already, which was said."""


async def _shown(
    workspace: Workspace, workspace_id: str, parts: CodeParts
) -> Snapshot | None | Discarded | Failure:
    # Shows what a discard of the copy would remove, and gives its newest
    # save as shown, or says it is discarded already.
    info = await info_of(workspace, workspace_id)
    if isinstance(info, Failure):
        return info
    if info is not None and info.state == "discarded":
        parts.writer.write(f"{ALREADY_DISCARDED.format(workspace_id=workspace_id)}\n")
        return Discarded()
    newest = await workspace.newest(workspace_id)
    if isinstance(newest, Failure):
        return newest
    parts.writer.write(f"{_newest_save(workspace_id, newest)}\n{DISCARD_GOES}\n")
    return newest


async def _held_by_no_run(workspace_id: str, parts: CodeParts) -> bool:
    # Asks the service which runs hold the copies, and says why not when
    # one holds this copy or the service cannot say.
    holders = await copy_holders(parts.socket)
    if holders is None:
        parts.errors.write(f"{NO_DISCARD_SERVICE}\n")
    elif isinstance(holders, Refused):
        parts.errors.write(f"{holders.text}\n")
    elif isinstance(holders, Unanswered):
        parts.errors.write(f"{NOT_TAKEN}\n")
    elif workspace_id in holders:
        held = HELD.format(workspace_id=workspace_id, session_id=holders[workspace_id])
        parts.errors.write(f"{held}\n")
    else:
        return True
    return False


def _newest_save(workspace_id: str, newest: Snapshot | None) -> str:
    # How big the newest save is, so you know what a discard would remove.
    if newest is None:
        return f"Workspace {workspace_id} has no save yet."
    if newest.problem is not None:
        return f"The newest save of workspace {workspace_id} did not go through."
    files, added = len(newest.files), newest.added
    return (
        f"The newest save of workspace {workspace_id} changes {files}"
        f" file{'' if files == 1 else 's'}: {added} line{'' if added == 1 else 's'}"
        f" added and {newest.removed} removed."
    )
