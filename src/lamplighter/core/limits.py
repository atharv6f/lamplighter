"""A run's four limits, checked against its saved events, and one on each reply."""

from dataclasses import dataclass

from lamplighter.core.harness_texts import LimitName
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView

# The model calls left to a run near its limit: one for its reply, and one more
# in case it asks for a tool again.
_LAST_STEPS = 2
# The most calls of one reply that are run. A small model once wrote 709 in one
# reply, the same few web searches over and over, and each would have been sent.
MOST_CALLS_OF_A_REPLY = 32
# The longest one call may take in a run with no limit on its time. A model call
# and each tool keep shorter times of their own. This is the backstop behind
# them, so a call that hangs still ends.
_LONGEST_CALL_MS = 3_600_000
# The most reads that wait on their services at the same time. Services limit
# how fast one account may ask, and a refused read costs more than it saves.
MOST_READS_AT_ONCE = 4


@dataclass(frozen=True, slots=True)
class LimitHit:
    """A limit that is reached, with what was used and what was allowed.

    Both are in the limit's own unit: steps, whole seconds, tokens or
    micro-dollars. Used seconds are the milliseconds rounded down.
    """

    limit: LimitName
    used: int
    allowed: int


def time_is_up(view: RunView, spec: RunSpec) -> bool:
    """Say whether the run has used all of its seconds, compared in milliseconds."""
    return spec.max_seconds is not None and view.used_ms >= spec.max_seconds * 1000


def time_left_ms(view: RunView, spec: RunSpec) -> int:
    """Give the milliseconds the run's next call may take, which is 0 once time is up.

    It is what the run has left, or an hour for a run with no limit on its time.
    """
    if spec.max_seconds is None:
        return _LONGEST_CALL_MS
    return max(0, spec.max_seconds * 1000 - view.used_ms)


def seconds_hit(view: RunView, spec: RunSpec) -> LimitHit:
    """Give the record of the time limit, for a run whose time is up."""
    if spec.max_seconds is None:
        raise ValueError("a run with no limit on its time is never out of time")
    return LimitHit("seconds", view.used_ms // 1000, spec.max_seconds)


def first_limit_reached(view: RunView, spec: RunSpec) -> LimitHit | None:
    """Give the first limit the run has reached, in the order steps, seconds,
    tokens, micro-dollars, or None.

    A limit is reached when what was used is equal to it or above. One that is
    not set is never reached.
    """
    if spec.max_steps is not None and view.counted_steps >= spec.max_steps:
        return LimitHit("steps", view.counted_steps, spec.max_steps)
    if time_is_up(view, spec):
        return seconds_hit(view, spec)
    if spec.max_tokens is not None and view.used_tokens >= spec.max_tokens:
        return LimitHit("tokens", view.used_tokens, spec.max_tokens)
    most = spec.max_micro_dollars
    if most is not None and view.used_micro_dollars >= most:
        return LimitHit("micro_dollars", view.used_micro_dollars, most)
    return None


def must_report(view: RunView, spec: RunSpec) -> bool:
    """Say whether a sub-run is so near a limit that it must write its report.

    A run that reaches a limit ends with no reply, so a child would lose all
    it found. A run you talk to is not held to this: it can go on after your
    next message.
    """
    return spec.sub_run_kind is not None and near_a_limit(view, spec)


def near_a_limit(view: RunView, spec: RunSpec) -> bool:
    """Say whether the run has little more left than it needs to write its reply.

    A quarter of its time, tokens and money is kept for that, since each
    model call reads the whole run so far again.
    """
    milliseconds = None if spec.max_seconds is None else spec.max_seconds * 1000
    return (
        (
            spec.max_steps is not None
            and view.counted_steps + _LAST_STEPS >= spec.max_steps
        )
        or _in_last_quarter(view.used_ms, milliseconds)
        or _in_last_quarter(view.used_tokens, spec.max_tokens)
        or _in_last_quarter(view.used_micro_dollars, spec.max_micro_dollars)
    )


def _in_last_quarter(used: int, most: int | None) -> bool:
    return most is not None and used * 4 >= most * 3
