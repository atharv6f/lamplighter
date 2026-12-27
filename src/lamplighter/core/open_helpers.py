"""The helpers a session has at work: sub-runs its calls started that have not ended."""

from collections.abc import Sequence

from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.ports import Event


def open_helpers(events: Sequence[Event]) -> tuple[str, ...]:
    """Give the session of each helper whose call has no result yet, oldest first.

    A call that starts a helper saves its intent with the helper's brief,
    which names the helper's session, and its result once the helper
    reports or is stopped. A call is known by its run and its id, since
    a model may give two runs' calls the same id.
    """
    helpers: dict[tuple[str | None, object], str] = {}
    for event in events:
        call = (event.run_id, event.payload.get("call_id"))
        if event.type == TOOL_INTENT:
            child = helper_started(event)
            if child is not None:
                helpers[call] = child
        elif event.type == TOOL_RESULT:
            helpers.pop(call, None)
    return tuple(helpers.values())


def helper_started(intent: Event) -> str | None:
    """Give the session of the helper a saved intent starts, or None for no helper."""
    brief = intent.payload.get("sub_run")
    if not isinstance(brief, dict):
        return None
    child = brief.get("child")
    return child if isinstance(child, str) else None
