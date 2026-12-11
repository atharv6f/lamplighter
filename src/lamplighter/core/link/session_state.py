"""A session's state now: worked out each time its record is sent, never saved."""

from dataclasses import dataclass

from lamplighter.ports import owner_records as records


@dataclass(frozen=True, slots=True)
class StateFacts:
    """What a session's state is worked out from, as it stands now.

    `safe` is whether the service is in safe mode. `waiting` is whether the
    session has a message in the inbox that no run has taken; a message
    taken back does not count, nor does a press, which leaves its session
    asking. `carried` is whether a lane carries the session now. `asking`
    and `working` are whether its fold has an open question and an open run.
    """

    safe: bool
    waiting: bool
    carried: bool
    asking: bool
    working: bool


def session_state(facts: StateFacts) -> records.SessionState:
    """Give the session's state: the first of the contract's rows that holds."""
    if facts.safe and facts.waiting:
        return "kept"
    if facts.asking:
        return "asking"
    if facts.waiting and not facts.carried:
        return "waiting"
    if facts.working:
        return "working"
    return "idle"
