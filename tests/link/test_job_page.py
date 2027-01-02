"""Laying out a job's page and taking back what it was told, over the link."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.app.link.job_page import NO_SUCH_LINE, NOT_SO
from lamplighter.core.job_layout import AS_IT_STARTS
from lamplighter.core.link.job_records import layout_record
from lamplighter.ports import CLAIMS, SendLine, ToldLine
from lamplighter.ports.owner_records import JobLayout, JobPartName
from scripts.made_up_jobs import jobs_in
from tests.link.job_act_bench import job_act_bench
from tests.link.test_job_put_back import Bench

(PLAIN,) = jobs_in("""
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."
""")
NO_ADS, SHORT = ToldLine("Leave out adverts."), ToldLine("Be brief.")
NOTES = dataclasses.replace(
    PLAIN,
    told=(*PLAIN.told, NO_ADS, SHORT),
    connector_tools=("chat__post",),
    sends=(SendLine("chat__post", "C1", "#club"),),
    check="three-lines",
)
START = layout_record(AS_IT_STARTS)
OTHER = dataclasses.replace(
    START,
    left=("result", "needs_you", "page"),
    right=("coming_up", "what_it_may_do"),
    off=("done_lately",),
    names=(JobPartName(part="coming_up", name="Interviews"),),
)


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = job_act_bench(tmp_path, (NOTES,))
    yield Bench(**vars(made))
    made.connection.close()


def arrange(bench: Bench, layout: JobLayout | None, request_id: str = "req-1") -> None:
    shown = bench.hash_of("notes")
    bench.answered(
        "job.arrange", request_id, job="notes", job_hash=shown, layout=layout
    )


def test_a_page_is_laid_out_and_goes_back_to_how_it_starts(bench: Bench) -> None:
    arrange(bench, OTHER)
    layout = bench.job("notes").layout
    assert layout is not None and layout_record(layout) == OTHER
    assert dataclasses.replace(bench.job("notes"), layout=None) == NOTES
    arrange(bench, None, "req-2")
    assert bench.job("notes") == NOTES


def test_a_layout_is_put_back_as_any_change_is(bench: Bench) -> None:
    arrange(bench, OTHER)
    assert bench.back("req-2") == [
        "Change the job notes:",
        "Its page is laid out as it was.",
    ]
    assert bench.job("notes") == NOTES


def test_a_part_that_must_stay_can_not_go(bench: Bench) -> None:
    gone = dataclasses.replace(OTHER, left=("result", "page"), off=("needs_you",))
    gone = dataclasses.replace(gone, right=(*OTHER.right, "done_lately"))
    refused = bench.refused(
        "job.arrange", job="notes", job_hash=bench.hash_of("notes"), layout=gone
    )
    assert (refused.reason, refused.message.text) == (
        "bad_job",
        NOT_SO.format(
            "headline and needs_you can be moved, and not taken off the page"
        ),
    )
    assert bench.job("notes") == NOTES


def test_a_page_laid_out_as_it_was_seen_before_is_refused(bench: Bench) -> None:
    seen = bench.hash_of("notes")
    arrange(bench, OTHER)
    for call, more in (("job.arrange", {"layout": None}), ("job.untell", {"line": 1})):
        refused = bench.refused(call, "req-2", job="notes", job_hash=seen, **more)
        assert refused.reason == "changed_since_shown"


def untell(bench: Bench, line: int) -> None:
    shown = bench.hash_of("notes")
    bench.answered("job.untell", job="notes", job_hash=shown, line=line)


def test_one_line_is_taken_back_and_the_rest_stays(bench: Bench) -> None:
    untell(bench, 1)
    # Its check judged all that it was told.
    told = (*PLAIN.told, SHORT)
    assert bench.job("notes") == dataclasses.replace(NOTES, told=told, check=CLAIMS)


def test_a_line_taken_back_is_told_again_where_it_was(bench: Bench) -> None:
    untell(bench, 1)
    said = bench.back("req-2")
    assert NO_ADS.text in said[2]
    assert bench.job("notes") == NOTES


@pytest.mark.parametrize("line", [-1, 0, 3])
def test_the_brief_and_a_line_that_is_not_there_stay(bench: Bench, line: int) -> None:
    refused = bench.refused(
        "job.untell", job="notes", job_hash=bench.hash_of("notes"), line=line
    )
    assert (refused.reason, refused.message.text) == ("bad_job", NO_SUCH_LINE)
    assert bench.job("notes") == NOTES
