"""Picks the session of a chat message, on a channel whose chats are not sessions.

The first rule that holds wins. A press goes by the id of its question,
never by the message it was pressed on, so every copy of a question works.
A message with no other place goes to the chat's current session, or starts
one whose id is worked out from the message, so a message given again after
a kill finds the session it named before.
"""

import dataclasses
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lamplighter.core.next_move import is_stop
from lamplighter.ports import (
    ApprovalAsk,
    Conversations,
    Failure,
    Inbound,
    Inbox,
    Outbox,
    approval_code,
    session_id_for,
)


@dataclass(frozen=True, slots=True)
class OpenQuestion:
    """A question that is open now, in a session whose messages go to `channel`.

    `session_id` is the session that asked, which a code is sent to, and
    `root` the session you talk to: the same one, or the parent of the
    sub-run's child that asked.
    """

    channel: str
    session_id: str
    ask: ApprovalAsk
    root: str


@dataclass(frozen=True, slots=True)
class RouteDeps:
    """What the routing reads.

    `open_questions` gives the questions open now. `working_session` gives
    the session the worker is running, when it is a chat of the channel or
    a job, or None.
    """

    outbox: Outbox
    inbox: Inbox
    conversations: Conversations
    open_questions: Callable[[], Sequence[OpenQuestion]]
    working_session: Callable[[str], str | None]


async def route(inbound: Inbound, deps: RouteDeps) -> Inbound | None | Failure:
    """Give the message with its session as its conversation.

    None is a press of a question that is not open, which is dropped. A
    message that starts a session has it saved as the chat's current one
    before this returns.
    """
    if inbound.kind == "approval_answer":
        found = await deps.outbox.session_of_approval(inbound.approval_id or "")
        if isinstance(found, Failure) or found is None:
            return found
        return _in(inbound, found)
    found = await _placed(inbound, deps)
    if isinstance(found, Failure):
        return found
    if found is None:
        found = session_id_for(inbound.channel, inbound.native_id)
        saved = await deps.conversations.set_current(
            inbound.channel, inbound.conversation, found
        )
        if isinstance(saved, Failure):
            return saved
    return _in(inbound, found)


async def _placed(inbound: Inbound, deps: RouteDeps) -> str | None | Failure:
    # The rules after a press's, up to the chat's current session.
    code = _code_session(inbound, deps.open_questions())
    if code is not None:
        return code
    if inbound.reply_to is not None:
        # A Failure is not None, so it is returned as it is.
        found = await deps.outbox.session_of(inbound.channel, inbound.reply_to)
        if found is not None:
            return found
        found = await deps.inbox.session_of(inbound.channel, inbound.reply_to)
        if found is not None:
            return found
    if is_stop(inbound):
        working = deps.working_session(inbound.channel)
        if working is not None:
            return working
    return await deps.conversations.current(inbound.channel, inbound.conversation)


def _code_session(inbound: Inbound, questions: Sequence[OpenQuestion]) -> str | None:
    # A typed code reaches its question even in a job's session, which is
    # never a chat's current one. Two open questions with one code match
    # neither, and the code goes by the other rules.
    if inbound.kind != "message" or inbound.outside:
        return None
    # Compared as text with the four ASCII digits, so no other digits count.
    typed = inbound.text.strip(" \t")
    matched = [
        question.session_id
        for question in questions
        if question.channel == inbound.channel
        and question.ask.needs_code
        and approval_code(question.ask.approval_id) == typed
    ]
    return matched[0] if len(matched) == 1 else None


def _in(inbound: Inbound, session_id: str) -> Inbound:
    return dataclasses.replace(inbound, conversation=session_id)
