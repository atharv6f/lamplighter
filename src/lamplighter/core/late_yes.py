"""A yes given hours after its question: what it was for is looked at first.

A question can wait until the next morning, and what it was about may have
moved on by then: the mail you agreed to send may have had an answer in the
night. Code cannot tell that for every tool, so the model looks. Its call is
not run on such a yes. It is told to look, and to make the same call again
if that still makes sense. The yes then holds for that one call, byte for
byte, so you are not asked twice. A call made with no look before it, or
after you wrote something new, asks you anew, and so does any other call.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from lamplighter.core.connector_grant import is_connector_name, server_of
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT, USER_MESSAGE
from lamplighter.ports import Action, ActionClass, Event, JsonObject, JsonValue

# From when a yes is late, and from when a look is too old to count. Within
# a working day you still know what you were asked, and what was asked about
# has had little time to change.
LATE_AFTER = timedelta(hours=6)
# The changes nothing can take back once they are made.
_NOT_TAKEN_BACK: tuple[ActionClass, ...] = ("irreversible", "external_message")


@dataclass(frozen=True, slots=True)
class LateYes:
    """A late yes no call has used, and the looks made since it was given.

    `tool` is the tool of the call it was given for. `looks` holds the seq
    and the time of each read that worked since then.
    """

    tool: str
    looks: tuple[tuple[int, str], ...] = ()

    def holds_for(self, reply_seq: int, now: datetime) -> bool:
        """Say whether a call of the reply at `reply_seq` may run on it now.

        A read in the same reply is no look: the model had not seen what it
        gave when it wrote the call.
        """
        return any(
            seq < reply_seq and now - datetime.fromisoformat(at) < LATE_AFTER
            for seq, at in self.looks
        )


def looked_at_first(action: Action, asked_at: str, now: datetime) -> bool:
    """Say whether a call you said yes to is looked at again before it runs.

    Only a change that others see, or that can't be taken back, is. A change
    to your own files is compared with what the question showed when it is
    planned, and can be undone.
    """
    final = action.seen_by_others or action.action_class in _NOT_TAKEN_BACK
    return final and now - datetime.fromisoformat(asked_at) >= LATE_AFTER


# A question, and the call's place when several calls share it.
type QuestionName = tuple[str, JsonValue]


def question_named(payload: JsonObject) -> QuestionName:
    """Give the question a saved payload names, as `Request.named` wrote it."""
    return str(payload.get("approval_id")), payload.get("approval_place")


def late_yeses(run: Sequence[Event]) -> Mapping[QuestionName, LateYes]:
    """Give the late yeses of the open run that no call has used, by question.

    Each is under its question and, when several calls share one, its call.
    The next call made on the yes uses it up, whether it runs or is refused, so
    the yes never lets a second one run. A message of yours ends every one of
    them, as it sets an open question aside: it may well say no.
    """
    unused: dict[QuestionName, LateYes] = {}
    reads: dict[str, str] = {}
    for event in run:
        payload = event.payload
        call_id, question = str(payload.get("call_id")), question_named(payload)
        if event.type == USER_MESSAGE:
            unused.clear()
        elif event.type == TOOL_INTENT:
            unused.pop(question, None)
            if payload.get("action_class") == "read":
                reads[call_id] = str(payload.get("name"))
        elif event.type == TOOL_RESULT and payload.get("harness") == "late_yes":
            unused[question] = LateYes(str(payload.get("name")))
        elif event.type == TOOL_RESULT:
            unused.pop(question, None)
            read = reads.pop(call_id, None)
            if read is not None and payload.get("is_error") is False:
                _add_look(unused, read, event)
    return unused


def _add_look(unused: dict[QuestionName, LateYes], read: str, event: Event) -> None:
    # What happened in an account shows only in that account.
    for question, late in unused.items():
        elsewhere = is_connector_name(late.tool) and server_of(read) != server_of(
            late.tool
        )
        if not elsewhere:
            looks = (*late.looks, (event.seq, event.at))
            unused[question] = replace(late, looks=looks)
