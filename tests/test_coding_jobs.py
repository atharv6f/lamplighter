"""A coding job in the running service: its copy, its tests check and its settling."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.app.code_settings import CodeRepo, CodeSettings
from lamplighter.app.job_ticker import JOBS_FILE
from lamplighter.app.service import run_service
from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    WorkspaceAsk,
    from_stored,
    job_workspace_id,
)
from tests.service_kit import (
    Served,
    answers,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_coding_parts import coding_on
from tests.test_service_jobs import JOBS, ledger_rows, session_events

CODING_JOB = JOBS + 'code = "shop"\n'


def with_code(made: Served, folder: Path) -> Served:
    """The service's settings with a `[code]` table of the made-up shop."""
    repo = CodeRepo(
        name="shop",
        path=str(folder / "shop"),
        default_branch="main",
        remote=None,
        github=None,
        protected=("tests",),
        runner_files=("conftest.py",),
        test_command=("python", "-m", "pytest", "-q"),
        test_seconds=600,
        env="none",
        loopback=False,
        record=(),
    )
    code = CodeSettings(
        dir=str(folder / "copies"),
        git="/usr/bin/git",
        uv="/usr/bin/true",
        author="Lamplighter <lamplighter@localhost.invalid>",
        max_lines=400,
        max_files=20,
        max_steps=30,
        max_seconds=900,
        max_tokens=200_000,
        max_micro_dollars=700_000,
        repos=(repo,),
    )
    return dataclasses.replace(made, config=dataclasses.replace(made.config, code=code))


def test_a_coding_job_runs_in_its_copy_and_is_judged_by_its_tests(
    short_tmp: Path, tmp_path: Path
) -> None:
    coded = coding_on(with_code(served(short_tmp, answers), tmp_path), tmp_path / "c")
    made = coded.served

    async def scene() -> int:
        (made.folder / JOBS_FILE).write_text(CODING_JOB)
        running = asyncio.ensure_future(run_service(made.config, made.parts))

        def settled() -> bool:
            return bool(sent_starting(made.api, "Answer 1."))

        await until_in_time(settled, made.clock, "run the coding job")
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (row,) = ledger_rows(made.folder)
    assert row.state == "ok"
    events = session_events(made.folder, row.session_id or "")
    copy = job_workspace_id("notes", "shop", None, False, 0)
    # The brief asked for the job's copy, and the run worked there.
    (brief,) = [e for e in events if e.type == USER_MESSAGE]
    assert f"Coding in shop, workspace {copy}." in str(brief.payload["text"])
    (started,) = [e for e in events if e.type == RUN_STARTED]
    asked = from_stored(WorkspaceAsk, started.payload["asked"])
    assert asked.workspace_id == copy
    assert asked.request is not None and asked.request.job == "notes"
    # Its tests judged it, and the reply says so.
    (verdict,) = [e for e in events if e.type == CHECK_VERDICT]
    assert (verdict.payload["check_id"], verdict.payload["outcome"]) == (
        "tests:shop",
        "pass",
    )
    (reply,) = sent_starting(made.api, "Answer 1.")
    assert "Tests: pass on this snapshot." in reply


def test_a_coding_job_whose_copy_cannot_be_made_is_refused_and_told(
    short_tmp: Path, tmp_path: Path
) -> None:
    # A git too old for the copies turns every coding session away.
    old_git = "The git is too old."
    made_up = with_code(served(short_tmp, answers), tmp_path)
    made = coding_on(made_up, tmp_path / "c", git_said=old_git).served

    async def scene() -> int:
        (made.folder / JOBS_FILE).write_text(CODING_JOB)
        running = asyncio.ensure_future(run_service(made.config, made.parts))

        def told() -> bool:
            return any(old_git in text for text in made.api.sent_texts())

        await until_in_time(told, made.clock, "refuse the coding job")
        # A tick or two more, so the notice settles the occurrence.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (row,) = ledger_rows(made.folder)
    assert (row.state, row.reason) == ("refused", "workspace")
    events = session_events(made.folder, row.session_id or "")
    assert not [e for e in events if e.type == RUN_STARTED]
