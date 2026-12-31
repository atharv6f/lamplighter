"""How the messages of a chat are answered: how much thinking, how long an answer.

You set both for a chat, and each message you send in the app is saved with what
they were then. So a run goes on as it began, also after a restart, and a change
holds from your next message on.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.progress_text import open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_model import with_chat_model
from lamplighter.ports import USER_MESSAGE, Event, HowToAnswer, Inbound, from_stored
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    ANSWER_STYLE_VALUES,
    THINKING_VALUES,
    AnswerStyle,
    Thinking,
)


@dataclass(frozen=True, slots=True)
class ChatAnswering:
    """What a `chat_answering_set` sets. None leaves one of them as it is."""

    thinking: Thinking | None
    answers: AnswerStyle | None


def chat_answering(payload: JsonObject, session_id: str) -> ChatAnswering | None:
    """Give what a `chat_answering_set` sets for this session, or None if not one."""
    thinking, answers = payload.get("thinking"), payload.get("answers")
    if payload.get("session") != session_id:
        return None
    if thinking is not None and thinking not in THINKING_VALUES:
        return None
    if answers is not None and answers not in ANSWER_STYLE_VALUES:
        return None
    return ChatAnswering(thinking, answers)


def how_of(payload: JsonObject) -> HowToAnswer | None:
    """Give how a saved message is answered, or None for one that doesn't say."""
    how = payload.get("how")
    return None if how is None else from_stored(HowToAnswer, how)


def how_run_answers(events: Sequence[Event], rows: Sequence[Inbound]) -> HowToAnswer:
    """Give how the session's open run answers, or the one that `rows` start.

    It is as the first message of the run says, whatever comes later: a run keeps
    to the model it began with, so it keeps to how much that thinks too. One that
    you did not start in the app thinks as much as its model does by itself.
    """
    run_id = open_run_id(events)
    if run_id is None:
        said = [row.how for row in rows if row.kind == "message"]
    else:
        said = [
            how_of(event.payload)
            for event in events
            if event.run_id == run_id and event.type == USER_MESSAGE
        ]
    return (said[0] if said else None) or HowToAnswer()


def answering_as(spec: RunSpec, chosen: str | None, how: HowToAnswer) -> RunSpec:
    """Give the spec of a run that answers so, on the model `chosen` for its chat."""
    return replace(with_chat_model(spec, how.model or chosen), thinking=how.thinking)
