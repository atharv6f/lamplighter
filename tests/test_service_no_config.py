"""With no config in use, the running service tells you so and keeps running."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.service import run_service
from lamplighter.core import NO_CONFIG
from tests.service_kit import (
    Served,
    ended,
    served,
    stop_politely,
    until_in_time,
)


def _no_config_in_use(made: Served) -> Served:
    # A Mac that has never had a config put in use: its rollout is empty.
    parts = dataclasses.replace(made.parts, rollout=InMemoryRolloutLedger())
    return dataclasses.replace(made, parts=parts)


def test_a_message_with_no_config_in_use_is_told_why_and_the_service_runs_on(
    short_tmp: Path,
) -> None:
    made = _no_config_in_use(served(short_tmp))

    async def scene() -> tuple[bool, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until_in_time(
            lambda: NO_CONFIG in made.api.sent_texts(), made.clock, "tell why"
        )
        # A second message is told too: the first did not end the service.
        made.api.message("Hello again.")
        await until_in_time(
            lambda: made.api.sent_texts().count(NO_CONFIG) == 2,
            made.clock,
            "tell why again",
        )
        alive = not running.done()
        stop_politely()
        return alive, await ended(running)

    alive, code = asyncio.run(scene())
    assert alive
    assert code == 0
    # No model was asked: there was no config to run on.
    assert made.model.requests == []
