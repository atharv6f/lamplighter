"""The limits you may set on one run. By default there are none."""

import dataclasses
from dataclasses import dataclass

from lamplighter.core.run_spec import RunSpec


@dataclass(frozen=True, slots=True)
class RunLimits:
    """What stops one run, each None for no limit.

    Model calls, seconds of model and tool calls, tokens, and millionths of
    a dollar.
    """

    steps: int | None = None
    seconds: int | None = None
    tokens: int | None = None
    micro_dollars: int | None = None


NO_LIMITS = RunLimits()


def held_to(spec: RunSpec, limits: RunLimits) -> RunSpec:
    """Give the spec with these limits in place of its own.

    The limits are in no config id: they say how far a run may go, and
    nothing of how it works. So a run found open after a restart is carried
    on under the limits you have now.
    """
    return dataclasses.replace(
        spec,
        max_steps=limits.steps,
        max_seconds=limits.seconds,
        max_tokens=limits.tokens,
        max_micro_dollars=limits.micro_dollars,
    )
