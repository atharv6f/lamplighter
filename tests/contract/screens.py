"""Each kind of screen the contract suite runs against, and how to stop its server."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters import FakeScreen, SystemClock
from lamplighter.ports import Screen
from tests.made_up_screen_server import MadeUpServer, screen_on, server_line


@dataclass
class ScreenUnderTest:
    """A screen, a way to take its server down, and one to make it slow."""

    screen: Screen
    stop_server: Callable[[], None]
    slow_down: Callable[[], None]


@dataclass(frozen=True)
class ScreenKind:
    """How to make one kind of screen for a contract test."""

    make: Callable[[], ScreenUnderTest]


def _fake() -> ScreenUnderTest:
    fake = FakeScreen(SystemClock())

    def stop() -> None:
        fake.server_up = False

    def slow() -> None:
        fake.slow = True

    return ScreenUnderTest(fake, stop, slow)


def _made_up_server() -> ScreenUnderTest:
    server = MadeUpServer(owners={9942: server_line()})

    def slow() -> None:
        server.delay = 30.0

    return ScreenUnderTest(screen_on(server), server.owners.clear, slow)


KINDS: dict[str, ScreenKind] = {
    "fake": ScreenKind(_fake),
    "mlx_screen_on_a_made_up_server": ScreenKind(_made_up_server),
}
