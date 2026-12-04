"""The service keeps the screen's agents serving the configs in use."""

import asyncio
import dataclasses
import logging
from pathlib import Path

import pytest

from lamplighter.app.launchd import Ran
from lamplighter.app.screen_agents import ScreenAgents
from lamplighter.app.served_screens import Screens
from lamplighter.app.service import run_service
from lamplighter.app.ticker import TICK_S
from lamplighter.ports import Failure
from tests.service_kit import Served, ended, served, stop_politely, until
from tests.test_safe_mode import safe_start
from tests.test_screen_settings import SCREEN_ON

OTHER = dataclasses.replace(SCREEN_ON, adapter_sha256="3" * 64)
UNREAD = Failure("unavailable", "none", "The made-up store is not there.", "test")


class Agents:
    """The screens to read, and each restart asked for, faked."""

    def __init__(self) -> None:
        self.screens: Screens | Failure = (SCREEN_ON, None)
        self.restarted: list[str] = []
        self.refused = False

    async def read(self) -> Screens | Failure:
        return self.screens

    async def restart(self, agent: str) -> Ran:
        self.restarted.append(agent)
        return Ran(113, "Made-up: not loaded.") if self.refused else Ran(0, "")

    def watch(self) -> ScreenAgents:
        return ScreenAgents(self.read, self.restart)


def tick(watching: ScreenAgents) -> None:
    asyncio.run(watching(0.0))


def test_the_first_tick_restarts_both_and_an_unchanged_line_nothing() -> None:
    agents = Agents()
    watching = agents.watch()
    tick(watching)
    assert agents.restarted == ["screen", "screen-candidate"]
    tick(watching)
    assert agents.restarted == ["screen", "screen-candidate"]


def test_only_the_agent_whose_line_changed_is_restarted() -> None:
    agents = Agents()
    watching = agents.watch()
    tick(watching)
    # A candidate with another adapter gets its own server.
    agents.screens = (SCREEN_ON, OTHER)
    tick(watching)
    assert agents.restarted[2:] == ["screen-candidate"]
    # Promoted: the active one now serves its adapter, and the candidate's
    # server has nothing of its own to serve.
    agents.screens = (OTHER, None)
    tick(watching)
    assert agents.restarted[3:] == ["screen", "screen-candidate"]
    # A promotion that keeps the screen as it was restarts nothing.
    agents.screens = (dataclasses.replace(OTHER, threshold_ppm=900_000), None)
    tick(watching)
    assert agents.restarted[5:] == []


def test_a_read_that_fails_keeps_the_agents_and_is_said_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agents = Agents()
    watching = agents.watch()
    tick(watching)
    agents.screens = UNREAD
    with caplog.at_level(logging.WARNING):
        tick(watching)
        tick(watching)
    assert agents.restarted == ["screen", "screen-candidate"]
    said = [r.getMessage() for r in caplog.records]
    assert said == [
        f"The line of the agent {agent} could not be worked out:"
        " The made-up store is not there."
        for agent in ("screen", "screen-candidate")
    ]
    agents.screens = (SCREEN_ON, OTHER)
    tick(watching)
    assert agents.restarted[2:] == ["screen-candidate"]
    # Read well, then badly again: said again.
    agents.screens = UNREAD
    with caplog.at_level(logging.WARNING):
        tick(watching)
    assert len(caplog.records) == 4


def test_a_candidate_that_cannot_be_read_holds_up_only_its_own_agent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agents = Agents()
    watching = agents.watch()
    tick(watching)
    agents.screens = (OTHER, UNREAD)
    with caplog.at_level(logging.WARNING):
        tick(watching)
        tick(watching)
    assert agents.restarted[2:] == ["screen"]
    assert [r.getMessage() for r in caplog.records] == [
        "The line of the agent screen-candidate could not be worked out:"
        " The made-up store is not there."
    ]
    # Read again, and its line is the one it already serves.
    agents.screens = (OTHER, None)
    tick(watching)
    assert agents.restarted[3:] == []


def test_a_restart_launchd_refuses_is_said_and_not_asked_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agents = Agents()
    agents.refused = True
    watching = agents.watch()
    with caplog.at_level(logging.WARNING):
        tick(watching)
        tick(watching)
    # Refused for an agent `service stop screen` stopped, which stays so.
    assert agents.restarted == ["screen", "screen-candidate"]
    assert [r.getMessage() for r in caplog.records] == [
        "The agent screen could not be started again (status 113):"
        " Made-up: not loaded.",
        "The agent screen-candidate could not be started again (status 113):"
        " Made-up: not loaded.",
    ]


def service_with(made: Served, agents: Agents) -> Served:
    watching = agents.watch()
    return dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, screen_agents=watching)
    )


def test_the_running_service_restarts_both_at_its_first_tick(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: len(agents.restarted) == 2, "restart both agents")
        await made.clock.advance(TICK_S)
        stop_politely()
        return await ended(running)

    agents = Agents()
    made = service_with(served(short_tmp), agents)
    assert asyncio.run(scene(made)) == 0
    assert agents.restarted == ["screen", "screen-candidate"]


def test_in_safe_mode_the_agents_are_left_as_they_are(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        for _ in range(3):
            await made.clock.advance(TICK_S)
        stop_politely()
        return await ended(running)

    agents = Agents()
    made = service_with(safe_start(short_tmp), agents)
    assert asyncio.run(scene(made)) == 0
    assert agents.restarted == []
