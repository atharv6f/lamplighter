"""Works out what a run read from the events of its log. Pure.

The effect ledger holds only changes, so a read is known from its saved
intent and the result that names it. A call that was refused, or named no
tool of the run, has no intent: nothing was read, and nothing is counted.
"""

from collections import Counter
from collections.abc import Iterable

from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.ports import Event, ToolReads


def reads_of(events: Iterable[Event]) -> tuple[ToolReads, ...]:
    """Give how often each tool that only reads worked and failed, by its name.

    `events` are one or more runs' events, oldest first. A read with no
    result yet is not counted.
    """
    # Each read's tool, by the event id of its intent.
    asked: dict[str, str] = {}
    worked: Counter[str] = Counter()
    failed: Counter[str] = Counter()
    for event in events:
        name = event.payload.get("name")
        if event.type == TOOL_INTENT and event.payload.get("action_class") == "read":
            if not isinstance(name, str):
                raise ValueError("a tool_intent names no tool")
            asked[event.event_id] = name
        elif event.type == TOOL_RESULT and event.cause in asked:
            counts = failed if event.payload.get("is_error") is True else worked
            counts[asked[event.cause]] += 1
    return tuple(
        ToolReads(tool, worked[tool], failed[tool])
        for tool in sorted(worked.keys() | failed.keys())
    )
