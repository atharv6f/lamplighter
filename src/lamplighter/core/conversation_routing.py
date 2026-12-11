"""Picks the session of a chat message, on a channel whose chats are not sessions.

The first rule that holds wins. A press goes by the id of its question,
never by the message it was pressed on, so every copy of a question works.
A message with no other place goes to the chat's current session, or starts
one whose id is worked out from the message, so a message given again after
a kill finds the session it named before.

No run ever starts in the service's own session, which holds its notices.
A reply to a notice's copy on the phone is taken as a message that replies
to nothing, so it goes to the chat's current session.
"""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.core.next_move import is_stop
from lamplighter.core.reply_places import place_of
from lamplighter.ports import (
    ApprovalAsk,
    Conversations,
    Failure,
    Inbound,
    Inbox,
    Outbox,
    approval_code,
    service_session_id,
    session_id_for,
)


@dataclass(frozen=True, slots=True)
class OpenQuestion:
    """A question that is open now, asked in a session whose messages went to `channel`.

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

    `open_questions` gives the questions open now. `working_for(channel)`
    gives the sessions the workers are running whose messages go to the
    channel, a chat's or a job's: the chat lane's first, then the coding
    lane's. `channel_of` gives the channel a session's messages go to now,
    which a move of the session changes.
    """

    outbox: Outbox
    inbox: Inbox
    conversations: Conversations
    open_questions: Callable[[], Sequence[OpenQuestion]]
    working_for: Callable[[str], tuple[str, ...]]
    channel_of: Callable[[str], Awaitable[str | None | Failure]]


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
    code = await _code_session(inbound, deps)
    if code is not None:
        return code
    replied = await _replied_to(inbound, deps)
    if replied is not None:
        return replied
    current = await deps.conversations.current(inbound.channel, inbound.conversation)
    if isinstance(current, Failure) or not is_stop(inbound):
        return current
    # A stop is for a run going on: the chat's own when it is one of them,
    # else the first, which can be a job's, never a chat's current one.
    working = deps.working_for(inbound.channel)
    return working[0] if working and current not in working else current


async def _replied_to(inbound: Inbound, deps: RouteDeps) -> str | None | Failure:
    # The session of the message this one replies to, but the service's
    # own: a reply there would start a run where none may start.
    if inbound.reply_to is None:
        return None
    # A Failure is not None, so it is returned as it is.
    found = await deps.outbox.session_of(inbound.channel, inbound.reply_to)
    if found is None:
        found = await deps.inbox.session_of(inbound.channel, inbound.reply_to)
    return None if found == service_session_id() else found


async def _code_session(inbound: Inbound, deps: RouteDeps) -> str | None | Failure:
    # A typed code reaches its question even in a job's session, which is
    # never a chat's current one. Two open questions with one code match
    # neither, and the code goes by the other rules.
    if inbound.kind != "message" or inbound.outside:
        return None
    # Compared as text with the four ASCII digits, so no other digits count.
    typed = inbound.text.strip(" \t")
    matched: list[str] = []
    for question in deps.open_questions():
        if not question.ask.needs_code:
            continue
        if approval_code(question.ask.approval_id) != typed:
            continue
        # The question is shown in the place its session's messages go
        # now, which a move since it was asked changes. The terminal and
        # the Mac's app are one place.
        channel = await deps.channel_of(question.root)
        if isinstance(channel, Failure):
            return channel
        if channel is not None and place_of(channel) == place_of(inbound.channel):
            matched.append(question.session_id)
    return matched[0] if len(matched) == 1 else None


def _in(inbound: Inbound, session_id: str) -> Inbound:
    return dataclasses.replace(inbound, conversation=session_id)
