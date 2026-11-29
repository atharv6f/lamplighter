"""Sends a yes, a no or a code you type to the question a sub-run's child waits on."""

import dataclasses

from lamplighter.core.run_view import view_of
from lamplighter.core.sub_run_brief import brief_of
from lamplighter.core.typed_answer import typed_answer
from lamplighter.ports import EventLog, Failure, Inbound, approval_code


async def to_open_child(inbound: Inbound, log: EventLog) -> Inbound | Failure:
    """Give the message for the child when it answers the child's open question.

    You talk to your session, not to its child, so a child's question is
    answered in your session's chat. A message of your own words that is
    yes, no or the question's code goes to the child while its question is
    open. Any other message stays your session's, which takes it once the
    child is done, so nothing you say to it sets the child's question aside.
    """
    if inbound.kind != "message" or inbound.outside:
        return inbound
    typed = inbound.text.strip(" \t")
    if typed_answer(typed) is None and not (typed.isascii() and typed.isdigit()):
        # Read no log for a line that could answer nothing.
        return inbound
    child = await _child_asking(inbound.conversation, log)
    if child is None or isinstance(child, Failure):
        return inbound if child is None else child
    session_id, approval_id = child
    if typed_answer(typed) is None and typed != approval_code(approval_id):
        return inbound
    return dataclasses.replace(inbound, conversation=session_id)


async def _child_asking(
    session_id: str, log: EventLog
) -> tuple[str, str] | None | Failure:
    # The child a session's open call carries, with the id of the question
    # it waits on, if it waits on one.
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    first = view.open_calls[0] if view.open_calls else None
    brief = brief_of(first.intents[0]) if first is not None and first.intents else None
    if brief is None:
        return None
    child_events = await log.read(brief.child, 0)
    if isinstance(child_events, Failure):
        return child_events
    child = view_of(child_events)
    if isinstance(child, Failure):
        return child
    asked = child.open_calls[0].request if child.open_calls else None
    if asked is None or asked.closed:
        return None
    return brief.child, asked.approval_id
