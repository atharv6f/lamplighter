"""Finds the questions tools' servers asked in a session that no yes has answered."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.ports import Event, ServerQuestion, from_stored, question_hash


@dataclass(frozen=True, slots=True)
class AskedQuestion:
    """A question a tool's server asked before running a call, and its hash."""

    question: ServerQuestion
    hash: str


def server_questions(events: Sequence[Event]) -> Mapping[str, AskedQuestion]:
    """Give the newest question asked for each action, by the action's hash.

    It looks through every run of the session, since the model may call
    again in a later run. A question is dropped by the intent of the call
    of its own action run with your yes to it, so a new question the server
    asks that call is the one that stands after it, and another action
    asked the same words is still asked. A saved hash that is not the hash
    of its question is a broken log, and raises ValueError.
    """
    asked: dict[str, AskedQuestion] = {}
    for event in events:
        if event.type == TOOL_RESULT and "server_question" in event.payload:
            action, found = _saved(event)
            asked[action] = found
        elif event.type == TOOL_INTENT and "confirmed" in event.payload:
            action = event.payload.get("confirmed_action")
            if not isinstance(action, str):
                raise ValueError("a confirmed call names no action")
            asked.pop(action, None)
    return asked


def _saved(event: Event) -> tuple[str, AskedQuestion]:
    saved = event.payload["server_question"]
    if not isinstance(saved, dict):
        raise ValueError("a server's question was not saved as an object")
    question = from_stored(ServerQuestion, saved)
    hashed, action = question_hash(question), saved.get("action_hash")
    if saved.get("hash") != hashed or not isinstance(action, str):
        raise ValueError("a server's question was saved with the wrong hashes")
    return action, AskedQuestion(question, hashed)
