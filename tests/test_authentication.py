"""When a yes takes a proof, by your setting, and which plans take one."""

import dataclasses

import pytest

from lamplighter.core.authentication import gives_more, level_now
from lamplighter.ports import ScheduledJob, SendLine, job_json
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import Authentication, ConfirmLevel
from tests.schedule_kit import job

CLUB = SendLine("chat__post", "C1", "#book-club")
SHED = SendLine("chat__post", "C2", "#shed")
QUIET = dataclasses.replace(job("tides"), connector_tools=("chat__post",))
SENDS = dataclasses.replace(QUIET, sends=(CLUB,))


@pytest.mark.parametrize(
    ("asked_at", "levels"),
    [
        ("sensitive", ("none", "press", "strong")),
        ("all", ("none", "strong", "strong")),
        ("never", ("none", "press", "press")),
    ],
)
def test_the_setting_moves_a_yes_and_never_makes_one(
    asked_at: Authentication, levels: tuple[ConfirmLevel, ...]
) -> None:
    given: tuple[ConfirmLevel, ...] = ("none", "press", "strong")
    assert tuple(level_now(level, asked_at) for level in given) == levels


def _whole(after: ScheduledJob, before: ScheduledJob | None) -> dict[str, JsonValue]:
    replaced = None if before is None else job_json(before)
    return {"job": job_json(after), "replaces": replaced}


@pytest.mark.parametrize(
    ("after", "before", "more"),
    [
        (QUIET, None, False),
        (SENDS, None, True),
        (SENDS, QUIET, True),
        (SENDS, SENDS, False),
        (QUIET, SENDS, False),
        (dataclasses.replace(QUIET, sends=(CLUB, SHED)), SENDS, True),
        (QUIET, dataclasses.replace(QUIET, permission_mode="ask"), True),
        (dataclasses.replace(QUIET, permission_mode="ask"), QUIET, False),
    ],
)
def test_a_job_takes_a_proof_where_it_may_do_more_by_itself(
    after: ScheduledJob, before: ScheduledJob | None, more: bool
) -> None:
    assert gives_more(_whole(after, before)) is more


def test_a_folder_opened_takes_one_and_a_plan_of_anything_else_none() -> None:
    assert gives_more({"folder": "/made/up", "access": "read"})
    assert not gives_more(None)
    assert not gives_more({"text": "made up"})
