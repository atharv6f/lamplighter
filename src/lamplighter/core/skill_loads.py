"""Which skills a run loaded, read from its events as they are saved. Pure."""

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.ports import Event, ToolCallPart, from_stored

# The tool that loads a skill, as the skills index names it.
_LOAD_SKILL = "load_skill"


class SkillLoads:
    """A fold over one run's events: each skill it loads, as it loads it.

    A result answers a call of the newest whole reply by its id, as the
    harness pairs them. Only a result that is no error counts, which leaves
    out the harness's answer to a call it refused. The text of a result is
    never read, since a file the run read can say anything.
    """

    __slots__ = ("_waiting",)

    def __init__(self) -> None:
        """Start with no call waiting for its result."""
        # The skill each call asks for, by the call's id.
        self._waiting: dict[str, str] = {}

    def add(self, event: Event) -> str | None:
        """Take the run's next event, and give the skill it loaded, if any."""
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            if is_whole(reply):
                self._waiting = {
                    call.id: skill
                    for call in tool_calls(reply)
                    if (skill := _skill_body_asked(call)) is not None
                }
            return None
        if event.type != TOOL_RESULT:
            return None
        call_id = event.payload.get("call_id")
        if not isinstance(call_id, str):
            return None
        skill = self._waiting.pop(call_id, None)
        return None if event.payload.get("is_error") else skill


def _skill_body_asked(call: ToolCallPart) -> str | None:
    # The body holds a skill's instructions. A call with a file reads one
    # of its references, which only the body tells the model to read.
    arguments = call.arguments or {}
    name = arguments.get("name")
    if call.name != _LOAD_SKILL or arguments.get("file") is not None:
        return None
    return name if isinstance(name, str) else None
