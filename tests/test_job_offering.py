"""The button that makes a one-time wish about a job last."""

from pathlib import Path

import pytest

from lamplighter.app.job_offering import (
    NOT_A_BUTTON,
    OFFER_FROM_NOW_ON,
    SHOWN,
    JobOffer,
)
from lamplighter.core import RunSpec, asking_run_spec
from lamplighter.ports import PageLink, ToolResult
from tests.job_tools_kit import JobsBench
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SPEC
from tests.sqlite.helpers import run
from tests.test_asking import one_run, says

WORDS = "Always leave out adverts"


def offered(bench: JobsBench, job: str, words: str) -> ToolResult:
    tool = JobOffer(bench.parts())
    found = run(tool.call(OFFER_FROM_NOW_ON, {"job": job, "words": words}))
    assert isinstance(found, ToolResult)
    return found


def test_the_button_sends_its_words_and_the_job_stays_as_it_is(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    found = offered(bench, "morning-mail", f" {WORDS} ")
    assert found.pages == (PageLink("job", WORDS, "morning-mail", act="say"),)
    assert found.text == SHOWN.format(words=WORDS) and not found.is_error
    assert bench.jobs() == before


@pytest.mark.parametrize("words", ["", "  ", "x" * 61, "Always this\nand that"])
def test_words_no_button_can_show_whole_are_refused(tmp_path: Path, words: str) -> None:
    found = offered(JobsBench(tmp_path), "morning-mail", words)
    assert found.refused and found.text == NOT_A_BUTTON and not found.pages


def test_a_job_that_is_not_there_gets_no_button(tmp_path: Path) -> None:
    found = offered(JobsBench(tmp_path), "no-such", WORDS)
    assert found.is_error and not found.pages
    assert found.text.startswith("No job has the id no-such.")


def test_a_job_kept_here_is_to_a_paid_run_as_one_that_is_not_there(
    tmp_path: Path,
) -> None:
    found = offered(JobsBench(tmp_path), "old-letters", WORDS)
    assert found.text.startswith("No job has the id old-letters.")
    assert not found.pages


def test_only_a_chat_with_you_has_the_tool(tmp_path: Path) -> None:
    tools = JobOffer(JobsBench(tmp_path).parts())

    def shown(spec: RunSpec) -> set[str]:
        model = ModelByRequest(in_order(says("Hello.")))
        run(one_run(in_memory(model, tools=tools), spec, "Hi."))
        return {tool.name for tool in model.requests[0].tools}

    assert OFFER_FROM_NOW_ON in shown(asking_run_spec(SPEC))
    assert OFFER_FROM_NOW_ON not in shown(SPEC)
