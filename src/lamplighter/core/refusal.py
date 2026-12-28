"""Says whether a tool or the harness refused a call, from what the call was given."""

from lamplighter.ports import ActionClass, Failure, JsonObject, ToolResult

# The answers the harness gives in a tool's place that refuse the call as it was
# written. Every other one is about something else: your No, a question that
# waited, or the run's own end.
_REFUSING_ANSWERS = frozenset(
    {"arguments_unparsed", "arguments_invalid", "unknown_tool", "cut_off", "denied"}
)
# The failures of a tool that say the call itself was wrong. The others are
# trouble that the same call may not meet the next time.
_CALL_WAS_WRONG = frozenset({"invalid_input", "too_large", "conflict", "denied"})


def was_refused(action_class: ActionClass, outcome: ToolResult | Failure) -> bool:
    """Say whether what a tool gave back is a refusal of the call.

    A tool that makes a change refuses whenever it says that something is wrong
    and that nothing was changed. A read says so itself, since most of its
    errors are about what it looked for.
    """
    if isinstance(outcome, ToolResult) and outcome.refused:
        return True
    if action_class == "read" or outcome.effect != "none":
        return False
    if isinstance(outcome, Failure):
        return outcome.kind in _CALL_WAS_WRONG
    return outcome.is_error


def is_refusal(payload: JsonObject) -> bool:
    """Say whether a saved result says that its call was refused."""
    return payload.get("refused") is True or payload.get("harness") in _REFUSING_ANSWERS
