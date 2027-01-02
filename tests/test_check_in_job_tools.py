"""What a chat's tools on jobs say of a check, and what they leave to its own tools."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.app.job_changing import CHANGE_JOB, IS_A_CHECK, JobChanges
from lamplighter.app.job_lookup import IN_ITS_CHAT, LOOK_AT_JOBS, JobLookup
from lamplighter.app.job_offering import OFFER_FROM_NOW_ON, JobOffer
from lamplighter.app.job_starting import LOOKS_BY_ITSELF, RUN_JOB, JobStarts
from lamplighter.ports import JobPut, JsonObject, ToolResult, job_hash, job_json
from tests.job_tools_kit import JobsBench
from tests.memory_kit import YOU
from tests.sqlite.helpers import AT
from tests.watch_kit import begin_chat, check_job

SAID = (
    "Reads email from Rosa and the building office. Tells you about the lease and"
    " repairs, right away. At night: only if it's due the next day."
)
JOB: JsonObject = {"job": "the-lease"}


@pytest.fixture
def bench(tmp_path: Path) -> JobsBench:
    made = JobsBench(tmp_path)
    begin_chat(made.connection)
    made.save(check_job())
    return made


def look(bench: JobsBench, arguments: JsonObject) -> ToolResult:
    found = asyncio.run(JobLookup(bench.parts()).call(LOOK_AT_JOBS, arguments))
    assert isinstance(found, ToolResult), found
    return found


def test_it_is_listed_with_its_sentence_and_no_runs(bench: JobsBench) -> None:
    listed = look(bench, {"show": "all"})
    assert f'\n- the-lease, a check in a chat. "The lease": {SAID}' in listed.text
    assert "Look at it." not in listed.text


def test_words_from_outside_are_only_in_its_setup(bench: JobsBench) -> None:
    before = check_job()
    marked = dataclasses.replace(before, outside=True)
    put = JobPut(marked, job_hash(job_json(before)), YOU)
    assert asyncio.run(bench.saved.put(put, AT)) is None
    listed = look(bench, {"show": "all"})
    assert listed.clean and "Rosa" not in listed.text
    setup = look(bench, {"show": "setup", **JOB})
    assert not setup.clean and SAID in setup.text


def test_what_it_found_is_in_its_chat(bench: JobsBench) -> None:
    found = look(bench, {"show": "results", **JOB})
    assert (found.is_error, found.text) == (True, IN_ITS_CHAT)


def test_the_tools_for_jobs_neither_change_nor_start_it(bench: JobsBench) -> None:
    parts = bench.parts()
    change = asyncio.run(JobChanges(parts).plan(CHANGE_JOB, {**JOB, "paused": True}))
    start = asyncio.run(JobStarts(parts).plan(RUN_JOB, JOB))
    assert isinstance(change, ToolResult) and change.text == IS_A_CHECK
    wish = {**JOB, "words": "Always leave out adverts"}
    offer = asyncio.run(JobOffer(parts).call(OFFER_FROM_NOW_ON, wish))
    assert isinstance(offer, ToolResult) and offer.text == IS_A_CHECK
    assert not offer.pages
    assert isinstance(start, ToolResult) and start.text == LOOKS_BY_ITSELF
