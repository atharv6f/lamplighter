"""Sends a row to your session, or to its child when it answers the child's question."""

import dataclasses

from lamplighter.core.button_answers import BUTTON_CHANNELS
from lamplighter.core.run_view import view_of
from lamplighter.core.session_roots import SessionRoots
from lamplighter.core.sub_run_brief import brief_of
from lamplighter.core.typed_answer import typed_answer
from lamplighter.ports import EventLog, Failure, Inbound, approval_code


async def to_open_child(
    inbound: Inbound, roots: SessionRoots, log: EventLog
) -> Inbound | Failure:
    """Give the row for the session it is for: your session, or its asking child.

    You talk to your session, not to its child, so only an answer reaches
    a child. A row routed to a child, as a reply to one of the child's
    messages is, goes to the child's root instead, so nothing else you say
    sets the child's question aside or reaches its model. A press names
    its question, so it stays where routing put it. A message of your own
    words that is yes or no goes to the child while its question is open,
    and so does the question's code on a channel that shows it.
    """
    if inbound.kind == "approval_answer":
        return inbound
    root = await roots.root_of(inbound.conversation)
    if isinstance(root, Failure):
        return root
    at_root = dataclasses.replace(inbound, conversation=root)
    if inbound.kind != "message" or inbound.outside:
        return at_root
    typed = inbound.text.strip(" \t")
    yes_or_no = typed_answer(typed) is not None
    if not yes_or_no and not _may_be_code(inbound.channel, typed):
        # Read no more of the log for a line that could answer nothing.
        return at_root
    child = await _child_asking(root, log)
    if child is None or isinstance(child, Failure):
        return at_root if child is None else child
    session_id, approval_id = child
    if not yes_or_no and typed != approval_code(approval_id):
        return at_root
    return dataclasses.replace(inbound, conversation=session_id)


def _may_be_code(channel: str, typed: str) -> bool:
    # Only a channel with buttons shows a question's code.
    return channel in BUTTON_CHANNELS and typed.isascii() and typed.isdigit()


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
