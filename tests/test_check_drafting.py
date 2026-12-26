"""Which model drafts a job's check, what the call cost, and the check written out."""

import asyncio
import dataclasses
import hashlib
from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.app.check_drafting import (
    Drafted,
    ask_drafter,
    drafted_check_name,
    drafter_ladder,
    first_up,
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
from lamplighter.core.route_table import Route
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
    assert drafter_ladder(config, private=False, dollars_spent=False) == ("frontier",)


def test_a_private_job_s_check_is_drafted_only_by_a_model_on_this_mac(
    tmp_path: Path,
) -> None:
    config, *_ = made(tmp_path)
    assert drafter_ladder(config, private=True, dollars_spent=False) == ("local",)


def test_with_the_day_s_dollars_spent_only_a_model_on_this_mac_drafts(
    tmp_path: Path,
) -> None:
    config, *_ = made(tmp_path)
    assert drafter_ladder(config, private=False, dollars_spent=True) == ()
    both = (Route("default", "always", ("frontier", "local")),)
    config = dataclasses.replace(config, routes=both)
    assert drafter_ladder(config, private=False, dollars_spent=True) == ("local",)


def test_the_drafter_s_reply_comes_with_its_cost_and_the_models_are_closed(
    tmp_path: Path,
) -> None:
    config, model, health, closed = made(tmp_path)
    drafted = asyncio.run(
        ask_drafter(
            config,
            models_of(model, health, closed),
            ("frontier",),
            lambda profile: check_draft_request(job_of(False), NO_TOOLS, profile),
            lambda: False,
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
            ("local",),
            lambda profile: check_draft_request(job_of(True), NO_TOOLS, profile),
            lambda: False,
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
            ("local",),
            lambda profile: check_draft_request(job_of(True), NO_TOOLS, profile),
            lambda: False,
        )
    )
    assert drafted is None
    assert model.requests == []
    assert closed == [1]


async def stopped(
    tmp_path: Path, private: bool, asked_first: bool = False
) -> tuple[Drafted | None, ModelByRequest]:
    # What is left of a call to a model that would write for an hour, once it
    # is stopped: before the call, or while the model writes.
    config = loaded(tmp_path, with_local())
    model = ModelByRequest(lambda request: draft_reply(), SystemClock(), 3600.0)
    job = job_of(private)
    drafted = await asyncio.wait_for(
        ask_drafter(
            config,
            models_of(model, Health(True), []),
            drafter_ladder(config, private, dollars_spent=False),
            lambda profile: check_draft_request(job, NO_TOOLS, profile),
            lambda: asked_first or bool(model.requests),
        ),
        timeout=20,
    )
    return drafted, model


def test_a_stop_ends_the_model_s_call_while_it_writes(tmp_path: Path) -> None:
    drafted, model = asyncio.run(stopped(tmp_path, private=True))
    # A model on this Mac costs nothing, however much of its reply came.
    assert drafted == Drafted(None, 0, "local")
    assert (len(model.requests), model.closed) == (1, 1)


def test_a_paid_call_stopped_part_way_has_no_known_cost(tmp_path: Path) -> None:
    drafted, _ = asyncio.run(stopped(tmp_path, private=False))
    assert drafted == Drafted(None, None, "frontier")


def test_a_paid_call_stopped_before_it_went_out_cost_nothing(tmp_path: Path) -> None:
    drafted, model = asyncio.run(stopped(tmp_path, private=False, asked_first=True))
    assert drafted == Drafted(None, 0, "frontier")
    assert model.requests == []


def test_a_check_s_name_holds_its_job_and_the_start_of_its_script_s_hash() -> None:
    digest = hashlib.sha256(b"echo ok\n").hexdigest()[:8]
    assert drafted_check_name("sums", "echo ok\n") == f"sums-{digest}"
    name = drafted_check_name("a" * 40, "echo ok\n")
    assert name == f"{'a' * 31}-{digest}" and len(name) == 40


def test_a_paid_model_with_no_key_held_is_passed_over(tmp_path: Path) -> None:
    config, model, health, _ = made(tmp_path)
    keyless = ModelSet(
        {"local": model}, {"local": health}, model_set(config, model).close
    )
    assert asyncio.run(first_up(keyless, ("frontier", "local"))) == "local"
    assert asyncio.run(first_up(keyless, ("frontier",))) is None


def test_a_drafted_check_is_written_as_the_planted_cases_are_read(
    tmp_path: Path,
) -> None:
    cases = (
        DraftedCase(
            name="nested",
            expect="wrong",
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
        DraftedCase(name="empty", expect="right", changes=(), reads=(), files=()),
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
