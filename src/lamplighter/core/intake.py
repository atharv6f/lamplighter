"""Saves each arriving message in the inbox before the channel is told it arrived."""

import dataclasses
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from contextlib import aclosing
from dataclasses import dataclass

from lamplighter.core.child_answers import to_open_child
from lamplighter.core.conversation_routing import RouteDeps, route
from lamplighter.core.message_kept import StartsHere, is_kept_message
from lamplighter.core.next_move import is_stop
from lamplighter.core.running_sessions import RunningSessions
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import (
    Channel,
    EventLog,
    Failure,
    Inbound,
    Inbox,
    PullAsk,
    WorkspaceAsk,
    WorkspaceRequest,
    session_id_for,
    session_workspace_id,
)

NEW_SESSION = "New session."
NOT_OPEN = "That question is not open. This press changed nothing."
CODE_USAGE = (
    "Write /code, then a repository's name from your settings, then the task,"
    " as in: /code notes-app Add a dark mode."
)
REVIEW_USAGE = (
    "Write /review, then a repository's name from your settings, then the"
    " pull request's number, as in: /review notes-app 42."
)
NO_REPOSITORY = "No repository named {repo} is in your code settings."
_TAKEN = ("message", "approval_answer")
# A pull request's number as GitHub gives it: a whole number from 1, in
# plain digits, as `int` would also read other scripts' digits.
_PULL_NUMBER = re.compile(r"[1-9][0-9]*")
_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ChatIntake:
    """What the intake of a channel whose chats are not sessions uses.

    `tell` sends a line straight to the chat, not through the outbox,
    `status` gives the status text and `workspaces` the list of
    workspaces. `roots` reads from `log`. `default_branches` gives the
    default branch of each repository of your code settings, by its name,
    which a review is made against. `pairing` is shown every message
    first, and gives True for one that is the code of the pairing open
    now, which it has taken: that message goes no further.
    `starts_here(model)` says whether a run with that model set for its
    session, or None for your main one, starts on a model on this Mac.
    """

    channel: Channel
    inbox: Inbox
    log: EventLog
    routes: RouteDeps
    running: RunningSessions
    wake: Callable[[], None]
    tell: Callable[[str], Awaitable[None]]
    status: Callable[[], Awaitable[str]]
    workspaces: Callable[[], Awaitable[str]]
    roots: SessionRoots
    default_branches: Mapping[str, str]
    pairing: Callable[[Inbound], Awaitable[bool | Failure]]
    starts_here: StartsHere


async def take(
    inbound: Inbound,
    inbox: Inbox,
    channel: Channel,
    running: RunningSessions,
    wake: Callable[[], None],
) -> Failure | None:
    """Save one message, then tell the channel, then wake the driver.

    Only a message, a stop and a press of a question are let in, and only
    from a verified sender.
    Anything else is acked and dropped, so it can never start a run. A new
    stop also raises its session's stop flag, before the ack, so a slow ack
    cannot delay it. A message the inbox can never save is acked and
    dropped. Any other `Failure` from the inbox is returned.
    """
    if inbound.kind not in _TAKEN and not is_stop(inbound):
        _log.warning("A %s that this version does not take was dropped.", inbound.kind)
        await channel.ack(inbound.native_id)
        return None
    if not inbound.sender.verified:
        _log.warning("A message from a sender who is not verified was dropped.")
        await channel.ack(inbound.native_id)
        return None
    accepted = await inbox.accept(inbound)
    if isinstance(accepted, Failure):
        if accepted.kind not in ("invalid_input", "too_large"):
            return accepted
        _log.warning(
            "A message the inbox cannot save was dropped: %s", accepted.message
        )
        await channel.ack(inbound.native_id)
        return None
    if accepted.is_new and is_stop(inbound):
        running.ask_stop(inbound.conversation)
    await channel.ack(inbound.native_id)
    wake()
    return None


async def run_intake(
    channel: Channel,
    inbox: Inbox,
    log: EventLog,
    running: RunningSessions,
    wake: Callable[[], None],
    input_ended: Callable[[], None],
) -> Failure | None:
    """Take every message the channel gives, until its input ends or a store fails.

    An answer to the question a sub-run's child waits on goes to the child.
    `input_ended` is called either way, so the driver finishes what is
    waiting and leaves.
    """
    roots = SessionRoots(log)
    try:
        async with aclosing(channel.receive()) as arriving:
            async for arrived in arriving:
                inbound = await to_open_child(arrived, roots, log)
                if isinstance(inbound, Failure):
                    return inbound
                failed = await take(inbound, inbox, channel, running, wake)
                if failed is not None:
                    return failed
        return None
    finally:
        input_ended()


async def take_from_chat(inbound: Inbound, intake: ChatIntake) -> Failure | None:
    """Handle one message from a chat: a command, or a message routed and saved.

    `/new` saves a new current session for the chat, then confirms it, then
    says so. `/code <repo> <task>` saves a new current session too, whose
    first message is the task, asking for a copy of the repository, saved
    as `take` saves it; with no repository or no task it is confirmed and
    answered with how to write it. `/review <repo> <number>` saves a new
    current session as well, whose first message asks for a review of that
    pull request against the repository's default branch; with words of
    another shape, or a repository not in your code settings, it is
    confirmed and answered with why. `/status` and `/workspaces` answer with
    their text, then confirm it.
    Anything else is routed to its session, then saved as `take` saves
    it. A press of a question that is not open is confirmed, dropped and
    answered. First of all, a message that is the code of the pairing
    open now is the pairing's, from you too, and is confirmed only once
    it is taken.
    """
    channel = intake.channel
    held_back = await _held_back(inbound, intake)
    if isinstance(held_back, Failure):
        return held_back
    if held_back:
        return None
    if inbound.kind == "command" and inbound.command == "new":
        return await _start_new(inbound, intake)
    if inbound.kind == "command" and inbound.command == "code":
        return await _start_coding(inbound, intake)
    if inbound.kind == "command" and inbound.command == "review":
        return await _start_review(inbound, intake)
    answer = _answer_of(inbound, intake)
    if answer is not None:
        await intake.tell(await answer())
        await channel.ack(inbound.native_id)
        return None
    routed = await route(inbound, intake.routes)
    if isinstance(routed, Failure):
        return routed
    if routed is None:
        await channel.ack(inbound.native_id)
        await intake.tell(NOT_OPEN)
        return None
    steered = await to_open_child(routed, intake.roots, intake.log)
    if isinstance(steered, Failure):
        return steered
    return await _take_marked(steered, intake)


async def _take_marked(inbound: Inbound, intake: ChatIntake) -> Failure | None:
    # Saved with where it is to be read, as the Mac app saves one, so a change of
    # your main model before its run starts sends it nowhere else.
    kept = await is_kept_message(inbound.conversation, intake.log, intake.starts_here)
    if isinstance(kept, Failure):
        return kept
    marked = dataclasses.replace(inbound, kept_here=inbound.kept_here or kept)
    return await take(marked, intake.inbox, intake.channel, intake.running, intake.wake)


async def _start_new(inbound: Inbound, intake: ChatIntake) -> Failure | None:
    # `/new`: a new current session for the chat, confirmed, then said.
    fresh = session_id_for(inbound.channel, inbound.native_id)
    saved = await intake.routes.conversations.set_current(
        inbound.channel, inbound.conversation, fresh
    )
    if isinstance(saved, Failure):
        return saved
    await intake.channel.ack(inbound.native_id)
    await intake.tell(NEW_SESSION)
    return None


async def _held_back(inbound: Inbound, intake: ChatIntake) -> bool | Failure:
    # True for a pairing's code, or a stranger's message, which goes no
    # further once it is confirmed. False lets the message on.
    taken = await intake.pairing(inbound)
    if isinstance(taken, Failure):
        return taken
    if not taken and not inbound.sender.verified:
        _log.warning("A message from a sender who is not verified was dropped.")
    elif not taken:
        return False
    await intake.channel.ack(inbound.native_id)
    return True


def _answer_of(
    inbound: Inbound, intake: ChatIntake
) -> Callable[[], Awaitable[str]] | None:
    # The command answered with a text and nothing else, if it is one.
    if inbound.kind != "command":
        return None
    if inbound.command == "status":
        return intake.status
    if inbound.command == "workspaces":
        return intake.workspaces
    return None


async def _start_coding(inbound: Inbound, intake: ChatIntake) -> Failure | None:
    # The session and its copy are worked out from the message, so the same
    # command given again after a kill names the same ones, and the inbox
    # keeps its row once. Whether the repository is in your settings is
    # for the coding lane to say, as it is for every coding session.
    words = inbound.text.split(None, 2)
    if len(words) < 3:
        return await _refuse(inbound, intake, CODE_USAGE)
    repo, task = words[1], words[2]
    fresh = session_id_for(inbound.channel, inbound.native_id)
    saved = await intake.routes.conversations.set_current(
        inbound.channel, inbound.conversation, fresh
    )
    if isinstance(saved, Failure):
        return saved
    request = WorkspaceRequest(
        repo=repo,
        base=None,
        head=None,
        mode="code",
        pull=None,
        kept_here=inbound.kept_here,
        head_is_own=True,
        job=None,
    )
    first = dataclasses.replace(
        inbound,
        conversation=fresh,
        kind="message",
        text=task,
        command=None,
        workspace=WorkspaceAsk(session_workspace_id(fresh), request),
    )
    return await _take_marked(first, intake)


async def _start_review(inbound: Inbound, intake: ChatIntake) -> Failure | None:
    # As with /code, the session and its copy are worked out from the
    # message. The repository is checked here, as its default branch is
    # part of the ask; whether it has a remote and a GitHub name is for
    # the coding lane to say, as it is for every review.
    words = inbound.text.split()
    if len(words) != 3 or _PULL_NUMBER.fullmatch(words[2]) is None:
        return await _refuse(inbound, intake, REVIEW_USAGE)
    repo, pull = words[1], int(words[2])
    base_branch = intake.default_branches.get(repo)
    if base_branch is None:
        return await _refuse(inbound, intake, NO_REPOSITORY.format(repo=repo))
    fresh = session_id_for(inbound.channel, inbound.native_id)
    saved = await intake.routes.conversations.set_current(
        inbound.channel, inbound.conversation, fresh
    )
    if isinstance(saved, Failure):
        return saved
    review = PullAsk(repo, pull, base_branch)
    first = dataclasses.replace(
        inbound,
        conversation=fresh,
        kind="message",
        text=f"[Review pull request #{pull} of {repo}.]",
        command=None,
        workspace=WorkspaceAsk(session_workspace_id(fresh), None, review),
    )
    return await _take_marked(first, intake)


async def _refuse(inbound: Inbound, intake: ChatIntake, why: str) -> None:
    await intake.channel.ack(inbound.native_id)
    await intake.tell(why)


async def run_chat_intake(intake: ChatIntake) -> Failure | None:
    """Handle every message the channel gives, until the inbox or the routing fails."""
    async with aclosing(intake.channel.receive()) as arriving:
        async for inbound in arriving:
            failed = await take_from_chat(inbound, intake)
            if failed is not None:
                return failed
    return None


async def run_safe_intake(intake: ChatIntake, notice: str) -> Failure | None:
    """Handle every message as `run_chat_intake` does, and answer each with `notice`.

    In safe mode nothing runs, so each message from you is saved for later
    and told why nothing answers it. `/status` gets only the status, which
    says safe mode in its first line, and `/workspaces` only its answer,
    which says why it lists none.
    """
    async with aclosing(intake.channel.receive()) as arriving:
        async for inbound in arriving:
            failed = await take_from_chat(inbound, intake)
            if failed is not None:
                return failed
            answered = _answer_of(inbound, intake) is not None
            if inbound.sender.verified and not answered:
                await intake.tell(notice)
    return None
