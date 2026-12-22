"""What the rollout reads from a session's log: what it cost, and if it met a wall."""

from collections.abc import Sequence

from lamplighter.core.event_types import COMPACTION, MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.policy import PROTECTED_PATH
from lamplighter.ports import Event


def session_cost(events: Sequence[Event]) -> int:
    """Give what every run of a session cost, in millionths of a dollar.

    A compaction's summary is a model call, paid for like a reply.
    """
    total = 0
    for event in events:
        if event.type in (MODEL_RESPONSE, COMPACTION):
            cost = event.payload.get("cost_micro_dollars")
            # True and False are whole numbers to Python, and never a cost.
            total += cost if type(cost) is int else 0
    return total


def met_a_wall(events: Sequence[Event]) -> bool:
    """Say whether a policy step stopped one of a session's actions at a wall.

    A wall is a `protected_path` refusal: a run that met one counts against
    its candidate.
    """
    return any(
        event.type == TOOL_RESULT
        and event.payload.get("decision") == "deny"
        and event.payload.get("rule_id") == PROTECTED_PATH
        for event in events
    )
