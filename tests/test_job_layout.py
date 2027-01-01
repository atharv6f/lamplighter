"""How a job's page is laid out: moving its parts in words, and what is saved."""

from pathlib import Path

import pytest

from lamplighter.app.job_changing import NOTHING_NEW, JobChanges
from lamplighter.core.job_layout import (
    AS_IT_STARTS,
    SAYS_NOTHING,
    UNDER_ITSELF,
    UNDER_ONE_OFF,
    PartMove,
    rearranged,
)
from lamplighter.ports import (
    JobLayout,
    JsonObject,
    JsonValue,
    Plan,
    job_fields,
    job_from_fields,
    job_from_json,
    job_json,
    layout_fields,
    layout_from_fields,
    layout_problem,
)
from tests.job_life_kit import VENUE
from tests.job_tools_kit import JobsBench
from tests.test_job_changing import changed, planned


def moved(*moves: PartMove, of: JobLayout | None = None) -> JobLayout:
    found = rearranged(of, moves)
    assert isinstance(found, JobLayout), found
    return found


def test_a_part_goes_first_in_a_place_or_under_another() -> None:
    now = moved(PartMove("result", to="top"), PartMove("coming_up", under="needs_you"))
    assert now == JobLayout(
        top=("result", "headline"),
        left=("needs_you", "coming_up", "page"),
        right=("done_lately", "what_it_may_do"),
    )


def test_a_part_moves_within_its_own_place() -> None:
    now = moved(PartMove("done_lately", under="coming_up"))
    assert now.right == ("coming_up", "done_lately", "what_it_may_do")


def test_a_part_is_taken_off_and_put_back() -> None:
    off = moved(PartMove("what_it_may_do", to="off"))
    assert off.off == ("what_it_may_do",)
    assert "what_it_may_do" not in off.right
    back = moved(PartMove("what_it_may_do", under="coming_up"), of=off)
    assert back == AS_IT_STARTS


def test_a_part_is_renamed_and_gets_its_own_name_again() -> None:
    now = moved(PartMove("coming_up", name=" Interviews "))
    assert now.names == (("coming_up", "Interviews"),)
    assert moved(PartMove("coming_up", name=""), of=now) == AS_IT_STARTS


@pytest.mark.parametrize(
    ("move", "why"),
    [
        (PartMove("page"), SAYS_NOTHING.format(part="page")),
        (PartMove("page", under="page"), UNDER_ITSELF.format(part="page")),
        (
            PartMove("needs_you", to="off"),
            "headline and needs_you can be moved, and not taken off the page",
        ),
        (
            PartMove("page", name="Tracker"),
            "only done_lately and coming_up can have a name of yours, of 1 to 40"
            " characters on one line",
        ),
    ],
)
def test_what_can_not_be_is_said(move: PartMove, why: str) -> None:
    assert rearranged(None, (move,)) == why


def test_nothing_stands_under_a_part_that_is_off() -> None:
    moves = (PartMove("page", to="off"), PartMove("result", under="page"))
    assert rearranged(None, moves) == UNDER_ONE_OFF.format(under="page")


def saved(**changes: JsonValue) -> JsonObject:
    return {**layout_fields(AS_IT_STARTS), **changes}


@pytest.mark.parametrize(
    "fields",
    [
        None,
        {"top": []},
        saved(top=[]),
        saved(top=["headline", "headline"]),
        saved(top=["headline", "clock"]),
        saved(top="headline"),
        saved(more=[]),
        saved(names=[]),
        saved(names={"coming_up": "  "}),
        saved(names={"coming_up": "a\nb"}),
        saved(names={"coming_up": "x" * 41}),
        saved(names={"headline": "Mine"}),
        saved(names={"coming_up": 3}),
    ],
)
def test_a_damaged_layout_is_not_read(fields: JsonValue) -> None:
    assert layout_problem(fields) is not None
    assert isinstance(job_from_fields({**job_fields(VENUE), "layout": fields}), str)


def test_a_layout_is_read_back_as_it_was_saved() -> None:
    now = moved(PartMove("coming_up", name="Soon"), PartMove("page", to="off"))
    assert layout_problem(layout_fields(now)) is None
    assert layout_from_fields(layout_fields(now)) == now


def test_a_chat_moves_a_part_with_an_undo_and_asks_nothing(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool, before = JobChanges(bench.parts()), bench.job("morning-mail")
    moves: list[JsonValue] = [{"part": "coming_up", "to": "left"}]
    plan = planned(tool, "morning-mail", page_parts=moves)
    assert isinstance(plan, Plan) and plan.undo is not None
    changed(tool, "morning-mail", page_parts=moves)
    job = bench.job("morning-mail")
    assert job.layout is not None and job.layout.left[0] == "coming_up"
    assert job.told == before.told
    assert job_from_json(job_json(job)) == job
    assert planned(tool, "morning-mail", page_parts=moves) == NOTHING_NEW


def test_a_job_with_no_layout_is_saved_as_before(tmp_path: Path) -> None:
    assert "layout" not in job_json(JobsBench(tmp_path).job("morning-mail"))
