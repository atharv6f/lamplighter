"""The port that builds the tools of a sub-run's child, and lets them go."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.tool_provider import ToolProvider


@dataclass(frozen=True, slots=True)
class ChildStart:
    """What a child's tools are built for: its session, kind, depth and settings.

    `settings` holds plain values the kind gives, worked out from the
    parent's call, such as the site a reader of pages is started with.
    """

    child_session_id: str
    kind: str
    depth: int
    settings: JsonObject


class ChildTools(Protocol):
    """Builds the tools of one child, and lets them go.

    Callers can rely on this:

    - `open` gives a provider whose `list_tools` holds exactly the kind's
      tools, or a Failure. It is safe to repeat: a second `open` for the
      same child gives a provider for the same state.
    - `close` lets go of what `open` built for the child. A `close` of a
      child that was never opened, or is closed already, does nothing.
    - Neither raises for an expected failure.
    """

    async def open(self, start: ChildStart) -> ToolProvider | Failure:
        """Give the tools of this child, built on the first call and kept."""
        ...

    async def close(self, child_session_id: str) -> None:
        """Let go of the child's tools, if any were built."""
        ...
