"""What the apps say of their models since the start holds from the next run."""

import asyncio
import dataclasses
from collections.abc import Collection
from pathlib import Path

from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.service import run_service
from lamplighter.core import RunSpec
from scripts.made_up_jobs import write_jobs
from tests.service_kit import (
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_service_jobs import JOBS

SEEN = 901


class _SeenInRequests(LevelsSaid):
    """Marks every model it is given, so a request shows that it was asked."""

    def put_in(self, spec: RunSpec, entries: Collection[ModelEntry]) -> RunSpec:
        assert entries
        models = tuple(
            dataclasses.replace(
                named, profile=dataclasses.replace(named.profile, max_output=SEEN)
            )
            for named in spec.models
        )
        return dataclasses.replace(spec, models=models)


def test_a_chat_s_run_and_a_job_s_go_by_what_was_said(short_tmp: Path) -> None:
    made = served(short_tmp)
    parts = dataclasses.replace(made.parts, levels_said=_SeenInRequests())

    async def answered(times: int) -> None:
        await until_in_time(
            lambda: len(sent_starting(made.api, "Answer ")) >= times,
            made.clock,
            "answer",
        )

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        made.api.message("Hello")
        await answered(1)
        write_jobs(made.folder, JOBS)
        await answered(2)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    asked = [request.max_output for request in made.model.requests]
    assert len(asked) >= 2 and set(asked) == {SEEN}
