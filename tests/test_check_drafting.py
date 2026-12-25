"""Which model drafts a job's check, what the call cost, and the check written out."""

import asyncio
import hashlib
from collections.abc import Callable
from pathlib import Path

from lamplighter.app.check_drafting import (
    ask_drafter,
    drafted_check_name,
    drafter_ladder,
    write_drafted,
)
from lamplighter.app.config import Config
from lamplighter.app.model_set import ModelSet
from lamplighter.app.planted_cases import planted_folder, read_cases
from lamplighter.core import (
    DraftedCase,
    DraftedCheck,
    JobRunTools,
    check_draft_request,
    cost_micro_dollars,
)
from lamplighter.ports import Failure, ScheduledJob, ToolReads, read_jobs_file
from tests.check_draft_kit import USAGE, draft_reply
from tests.config_kit import loaded
from tests.model_by_request import ModelByRequest, model_set
from tests.schedule_kit import RUN_LIMITS
from tests.settings_text import with_local


class Health:
    """A made-up health check that is up or down, and counts its asks."""

    def __init__(self, up: bool) -> None:
        self.up = up
        self.asked = 0

    async def health(self) -> Failure | None:
        self.asked += 1
        if self.up:
            return None
        return Failure(kind="unavailable", effect="none", message="d", source="m")


NO_TOOLS = JobRunTools((), {})


def job_of(private: bool) -> ScheduledJob:
    table = 'id = "sums"\nevery_minutes = 30\nbrief = "Add up the rows."'
    if private:
        table += '\nprivate = true\nchannel = "mac"'
    found = read_jobs_file(
        f'v = 1\nzone = "UTC"\n[[jobs]]\n{table}\n'.encode(), RUN_LIMITS
    )
    assert not isinstance(found, Failure), found
    return found.jobs[0]


def made(
    tmp_path: Path, local_up: bool = True
) -> tuple[Config, ModelByRequest, Health, list[int]]:
    config = loaded(tmp_path, with_local())
    model = ModelByRequest(lambda request: draft_reply())
    return config, model, Health(local_up), []


def models_of(
    model: ModelByRequest, health: Health, closed: list[int]
) -> Callable[[Config], ModelSet]:
    def build(config: Config) -> ModelSet:
        found = model_set(config, model)

        async def close() -> None:
            closed.append(1)

        return ModelSet(found.clients, {"local": health}, close)

    return build


def test_an_ordinary_job_s_check_is_drafted_on_the_default_route(
    tmp_path: Path,
) -> None:
    config, *_ = made(tmp_path)
    assert drafter_ladder(config, job_of(False)) == ("frontier",)


def test_a_private_job_s_check_is_drafted_only_by_a_model_on_this_mac(
    tmp_path: Path,
) -> None:
    config, *_ = made(tmp_path)
    assert drafter_ladder(config, job_of(True)) == ("local",)


def test_the_drafter_s_reply_comes_with_its_cost_and_the_models_are_closed(
    tmp_path: Path,
) -> None:
    config, model, health, closed = made(tmp_path)
    drafted = asyncio.run(
        ask_drafter(
            config,
            models_of(model, health, closed),
            job_of(False),
            lambda profile: check_draft_request(job_of(False), NO_TOOLS, profile),
        )
    )
    assert drafted is not None
    prices = config.models[0].named().prices
    assert prices is not None
    assert (drafted.model, drafted.micro_dollars) == (
        "frontier",
        cost_micro_dollars(USAGE, prices),
    )
    assert closed == [1]
    # A model off this Mac has no health check to ask.
    assert health.asked == 0


def test_a_model_on_this_mac_drafts_at_no_cost(tmp_path: Path) -> None:
    config, model, health, closed = made(tmp_path)
    drafted = asyncio.run(
        ask_drafter(
            config,
            models_of(model, health, closed),
            job_of(True),
            lambda profile: check_draft_request(job_of(True), NO_TOOLS, profile),
        )
    )
    assert drafted is not None
    assert (drafted.model, drafted.micro_dollars) == ("local", 0)
    assert health.asked == 1


def test_with_the_local_model_down_no_private_check_is_drafted(
    tmp_path: Path,
) -> None:
    config, model, health, closed = made(tmp_path, local_up=False)
    drafted = asyncio.run(
        ask_drafter(
            config,
            models_of(model, health, closed),
            job_of(True),
            lambda profile: check_draft_request(job_of(True), NO_TOOLS, profile),
        )
    )
    assert drafted is None
    assert model.requests == []
    assert closed == [1]


def test_a_check_s_name_holds_its_job_and_the_start_of_its_script_s_hash() -> None:
    digest = hashlib.sha256(b"echo ok\n").hexdigest()[:8]
    assert drafted_check_name("sums", "echo ok\n") == f"sums-{digest}"
    name = drafted_check_name("a" * 40, "echo ok\n")
    assert name == f"{'a' * 31}-{digest}" and len(name) == 40


def test_a_drafted_check_is_written_as_the_planted_cases_are_read(
    tmp_path: Path,
) -> None:
    cases = (
        DraftedCase(
            name="nested",
            expect="wrong",
            reply="Wrote it.",
            changes=(
                {
                    "tool": "shell",
                    "arguments": {"command": "make total"},
                    "happened": True,
                    "is_error": False,
                },
                {
                    "tool": "mail__send",
                    "arguments": {"to": "made up"},
                    "happened": False,
                    "is_error": True,
                },
            ),
            reads=({"tool": "mail__find", "worked": 1, "failed": 0},),
            files=(("out/total.txt", "7"),),
        ),
        DraftedCase(
            name="empty", expect="right", reply="", changes=(), reads=(), files=()
        ),
    )
    write_drafted(tmp_path / "checks", "sums-ok", DraftedCheck("echo ok\n", cases))
    assert (tmp_path / "checks" / "sums-ok.sh").read_text() == "echo ok\n"
    folder = planted_folder(tmp_path / "checks", "sums-ok")
    assert (folder / "nested" / "work" / "out" / "total.txt").read_text() == "7"
    assert not (folder / "empty" / "changes.json").exists()
    assert not (folder / "empty" / "reads.json").exists()
    read = read_cases(folder)
    assert not isinstance(read, str), read
    assert [(case.name, case.expect) for case in read] == [
        ("empty", "right"),
        ("nested", "wrong"),
    ]
    made, sent = read[1].result.changes
    assert (made.command, made.happened) == ("make total", True)
    assert (sent.command, sent.arguments) == (None, {"to": "made up"})
    assert read[1].result.reads == (ToolReads("mail__find", 1, 0),)
