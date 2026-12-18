"""The capability `reply_place`: you move where a session's replies and questions go.

A move is a `session_moved` in the session's side log, which every reader
of a session's place reads at each call, so nothing remembers the old
place. In the same transaction the phone's chat is pointed at the session
on a move to the phone, so what you type there next goes on with it, and
pointed away from it on a move back to the Mac. After the save, a
question the session waits on is shown again in its new place.
"""

import dataclasses
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_now import session_now
from lamplighter.core import PHONE_CHANNEL
from lamplighter.core.link.moves import session_moved_event
from lamplighter.ports import (
    ActChange,
    Conversations,
    CurrentSession,
    Failure,
    Outbound,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Place,
    SessionMoveParams,
    SessionMoveReturns,
)

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReplyPlaceParts:
    """What a move reads and does beside the log.

    `phone` gives the paired phone's chat with the bot, or None while no
    phone is paired. `conversations` holds the session each chat's next
    message goes to. `question_of` gives the question a session waits on
    now, if any, and `show_again` shows one in the session's place now.
    """

    phone: Callable[[], str | None]
    conversations: Conversations
    question_of: Callable[[str], Outbound | None]
    show_again: Callable[[Outbound], Awaitable[Failure | None]]


async def session_move(
    context: LinkContext, params: SessionMoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a session's move, and the phone's chat pointed at it or away from it.

    A move to the place the session already sends to saves no event, but
    still points the phone's chat as the move asks.
    """
    del client
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    session = found.session
    if session.parent is not None:
        return refusal(
            "bad_request", "A helper sends where the session that started it does."
        )
    parts = context.own.get(ReplyPlaceParts)
    refused = _refused(session.private, params.to, parts.phone())
    if refused is not None:
        return refused
    current = await _phone_chat(parts, params)
    if isinstance(current, Failure):
        return current
    was = session.reply_place
    at = utc_text(context.clock.now())
    moved = (
        ()
        if was == params.to
        else (
            SideLogEvents(
                params.session,
                (session_moved_event(params.session, params.to, was, "you", at),),
            ),
        )
    )
    shown = dataclasses.replace(session, reply_place=params.to)
    return Plan(
        Saved(
            ActChange(side_logs=moved, current=current),
            SessionMoveReturns(session=shown, at_pos=0),
        ),
        state="",
        session_id=params.session,
    )


def _refused(private: bool, to: Place, phone: str | None) -> Refusal | None:
    # The Mac takes any session. The phone takes none that is private,
    # and none at all while no phone is paired.
    if to != "phone":
        return None
    if private:
        return refusal("private_stays", "A private session stays on this Mac.")
    if phone is None:
        return refusal("phone_not_paired", "No phone is paired.")
    return None


async def _phone_chat(
    parts: ReplyPlaceParts, params: SessionMoveParams
) -> CurrentSession | None | Failure:
    # The change of the phone's chat: pointed at the session on a move to
    # the phone; on a move to the Mac, pointed at nothing when it points at
    # the session, so what you type there next begins a new chat. A message
    # from the phone can point the chat at a new session between this read
    # and the save; the save then points it at nothing, and the next
    # message begins a chat of its own. Nothing typed is lost.
    phone = parts.phone()
    if phone is None:
        return None
    if params.to == "phone":
        return CurrentSession(PHONE_CHANNEL, phone, params.session)
    now = await parts.conversations.current(PHONE_CHANNEL, phone)
    if isinstance(now, Failure):
        return now
    return CurrentSession(PHONE_CHANNEL, phone, None) if now == params.session else None


async def show_waiting_question(
    context: LinkContext, params: SessionMoveParams, answer: JsonObject
) -> JsonObject:
    """Show the question the moved session waits on in its new place, and answer.

    The move is saved before this runs, so a show that fails is only
    logged: the question stays open, and is shown again at the next start.
    """
    parts = context.own.get(ReplyPlaceParts)
    question = parts.question_of(params.session)
    if question is not None:
        failed = await parts.show_again(question)
        if failed is not None:
            _log.warning("A moved session's question was not shown: %s", failed.kind)
    return answer


ACTS: Mapping[str, ActRow] = {
    "session.move": ActRow(handler=session_move, after_save=show_waiting_question)
}
