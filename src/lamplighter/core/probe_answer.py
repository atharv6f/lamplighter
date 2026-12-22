"""What a probe reads back from its log: the reply and the recall calls. Pure."""

from collections.abc import Iterable
from dataclasses import dataclass

from lamplighter.core.event_types import MODEL_RESPONSE, REPLY_READY
from lamplighter.core.memory_tools import RECALL
from lamplighter.core.reply import Reply
from lamplighter.core.reply_footer import above_footer
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.ports import Event, from_stored


@dataclass(frozen=True, slots=True)
class ProbeAnswer:
    """The model's words in the session's last reply, and each recall call it made.

    `reply` has no footer, and is empty when no reply was made. `queries`
    holds the query of each recall call in the order the model made them,
    and `recall_calls` counts them all, one whose query was not text
    included.
    """

    reply: str
    recall_calls: int
    queries: tuple[str, ...]


def probe_answer(events: Iterable[Event]) -> ProbeAnswer:
    """Read the reply and the recall calls out of a session's events."""
    reply = ""
    calls = 0
    queries: list[str] = []
    for event in events:
        if event.type == REPLY_READY:
            text, footer = event.payload.get("text"), event.payload.get("footer")
            # The footer is the harness's, and what it says of a check that
            # cannot tell would read as the model saying it does not know.
            under = footer if isinstance(footer, str) else None
            reply = above_footer(text, under) if isinstance(text, str) else ""
        elif event.type == MODEL_RESPONSE:
            saved = from_stored(Reply, event.payload)
            # Only a whole reply's calls are run, so only they are counted.
            if not is_whole(saved):
                continue
            for call in tool_calls(saved):
                if call.name != RECALL:
                    continue
                calls += 1
                query = (call.arguments or {}).get("query")
                if isinstance(query, str):
                    queries.append(query)
    return ProbeAnswer(reply=reply, recall_calls=calls, queries=tuple(queries))
