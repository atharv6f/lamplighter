"""Keeps the screen's two launchd agents serving what the configs in use name."""

import logging
from collections.abc import Awaitable, Callable

from lamplighter.app.launchd import Ran
from lamplighter.app.served_screens import Screens, agent_line
from lamplighter.core import Serving
from lamplighter.ports import Failure

# Each agent, and the config whose screen it serves.
SCREEN_AGENTS: tuple[tuple[str, Serving], ...] = (
    ("screen", "active"),
    ("screen-candidate", "candidate"),
)
_log = logging.getLogger(__name__)


class ScreenAgents:
    """Starts a screen agent again when the line it should serve changes.

    It is called at each tick of the service. `read` gives the screens of
    the configs in use, and `restart(agent)` kills that agent and starts it
    again, so it reads its line afresh. The first call restarts both, since
    the configs may have changed while the service was down. A promotion
    that keeps a line as it was restarts nothing. An agent whose line
    cannot be worked out keeps what it serves, and the next tick tries
    again; the other agent is not held up by it.
    """

    def __init__(
        self,
        read: Callable[[], Awaitable[Screens | Failure]],
        restart: Callable[[str], Awaitable[Ran]],
    ) -> None:
        """Watch the screens `read` gives, restarting agents with `restart`."""
        self._read = read
        self._restart = restart
        # The line each agent was last started with.
        self._lines: dict[str, str] = {}
        # The agents whose line could not be worked out at the last tick.
        self._unread: set[str] = set()

    async def __call__(self, at: float) -> None:
        """Restart each agent whose line differs from the one it started with."""
        del at
        screens = await self._read()
        for agent, serving in SCREEN_AGENTS:
            line = (
                screens
                if isinstance(screens, Failure)
                else agent_line(serving, screens)
            )
            if isinstance(line, Failure):
                self._unreadable(agent, line)
            else:
                self._unread.discard(agent)
                if self._lines.get(agent) != line:
                    await self._restarted(agent, line)

    def _unreadable(self, agent: str, failure: Failure) -> None:
        # Said once, not at every tick while it lasts.
        if agent not in self._unread:
            _log.warning(
                "The line of the agent %s could not be worked out: %s",
                agent,
                failure.message,
            )
        self._unread.add(agent)

    async def _restarted(self, agent: str, line: str) -> None:
        ran = await self._restart(agent)
        # Kept even when the restart failed, so it is not asked again at
        # every tick: launchd refuses one for an agent not loaded, as after
        # `service stop screen`, which the service leaves stopped. A timeout
        # or a missing `launchctl` is logged here too, and the next change
        # of the line, or the service's next start, tries again.
        self._lines[agent] = line
        if ran.status == 0:
            _log.info("The agent %s was started again to serve: %s", agent, line)
        else:
            _log.warning(
                "The agent %s could not be started again (status %s): %s",
                agent,
                ran.status,
                ran.output.strip(),
            )
