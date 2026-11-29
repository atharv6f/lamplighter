"""A started browser as the tools provider holds it: its session, its guard, its close.

The provider only calls Playwright's tools, reads the guard's lines and
closes the browser. What a start makes, and how, stays in the start, so a
test can hold the provider to its rules with a made-up browser.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Failure, JsonObject


class BrowserSession(Protocol):
    """What the provider uses of the stdio MCP session with Playwright MCP."""

    @property
    def ended(self) -> bool:
        """Say whether the session is dead."""
        ...

    async def call_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float
    ) -> dict[str, Any] | SessionFailure:
        """Call a tool and give its result object, within `timeout_s` in all."""
        ...


@dataclass(frozen=True, slots=True)
class HeldBrowser:
    """One started browser.

    `guard_ended` says whether the guard's process has ended, which ends
    the browser's way out. `guard_lines` gives the guard's decisions since
    it was last asked, each a JSON object. `close` removes both containers
    and the network, and never raises. `sign_in_values` are the values of
    the loaded sign-in long enough to hide in every result, and empty for
    a reader with no sign-in.
    """

    session: BrowserSession
    guard_ended: Callable[[], bool]
    guard_lines: Callable[[], list[JsonObject]]
    close: Callable[[], Awaitable[None]]
    # Left out of the repr, so a printed browser shows none of the values.
    sign_in_values: frozenset[str] = field(repr=False)


type OpenBrowser = Callable[[], Awaitable[HeldBrowser | Failure]]
