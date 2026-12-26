"""The limits you set on a run hold in the running service from its next turn."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import ScriptedReply
from lamplighter.app.job_ticker import JOBS_FILE
from lamplighter.app.link import LinkWiring, OwnParts, WireSources
from lamplighter.app.service import RunningService, run_service
from lamplighter.core import RunLimits
from lamplighter.ports import ModelRequest
from tests.model_by_request import assistant_turns
from tests.service_kit import (
    USAGE,
    answers,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_service_caps import CURRENT_TIME
from tests.test_service_jobs import JOBS

STOPPED = "The run stopped at its limit of 1 step."


@dataclasses.dataclass(frozen=True)
class _Running:
    """Hands the test the running service, as a capability's wire gets it."""

    service: RunningService


def asks_the_time_first(request: ModelRequest) -> ScriptedReply:
    """Make one call in each run, then answer, so a run takes two steps at least."""
    if assistant_turns(request) % 2 == 0:
        return ScriptedReply((CURRENT_TIME,), "tool_calls", USAGE)
    return answers(request)


def stopped_after_the_limit(folder: Path, job: bool) -> list[str]:
    """Set a limit of one step in a running service, and give what a run then says."""
    made = served(folder, asks_the_time_first)
    heard: list[RunningService] = []

    def wire(sources: WireSources) -> _Running:
        assert sources.service is not None
        heard.append(sources.service)
        return _Running(sources.service)

    wiring = LinkWiring(made.folder / "settings.toml", (wire,), OwnParts())
    parts = dataclasses.replace(made.parts, wiring=wiring)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        made.api.message("What time is it?")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer ")), made.clock, "answer"
        )
        heard[0].run_limits.put(RunLimits(steps=1))
        if job:
            (made.folder / JOBS_FILE).write_text(JOBS)
        else:
            made.api.message("And now?")
        await until_in_time(
            lambda: bool(sent_starting(made.api, STOPPED)), made.clock, "stop"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    return sent_starting(made.api, STOPPED)


def test_a_chat_s_next_run_stops_at_a_limit_set_since(short_tmp: Path) -> None:
    assert len(stopped_after_the_limit(short_tmp, job=False)) == 1


def test_a_job_s_next_run_stops_at_it_too(short_tmp: Path) -> None:
    assert stopped_after_the_limit(short_tmp, job=True)
