"""What the app says of a page it tried, read with no trust."""

import asyncio
import json

import pytest

from lamplighter.adapters.page_form import AppPageTrial
from lamplighter.adapters.page_form.app_trial import MOST_FAULTS
from lamplighter.ports import Failure, PageFault

CLOSED = Failure(kind="unavailable", effect="none", message="No app.", source="test")


def tried(answer: str | Failure) -> tuple[PageFault, ...] | Failure:
    async def measured(
        artifact_id: str, version: int, tab: str | None
    ) -> str | Failure:
        assert (artifact_id, version) == ("a-00000000000a", 3)
        return answer

    return asyncio.run(AppPageTrial(measured).try_out("a-00000000000a", 3, None))


def test_faults_are_read_each_once() -> None:
    stopped = {"kind": "stopped", "line": 4, "error": "TypeError"}
    assert tried(json.dumps([stopped, stopped, {"kind": "empty"}])) == (
        PageFault("stopped", 4, "TypeError"),
        PageFault("empty"),
    )
    assert tried("[]") == ()


def test_a_name_a_page_made_up_and_a_line_that_is_none_go_no_further() -> None:
    told = [{"kind": "stopped", "line": -1, "error": "Noor owes 40"}]
    assert tried(json.dumps(told)) == (PageFault("stopped", None, "Error"),)


def test_only_the_first_faults_are_kept() -> None:
    told = [{"kind": "stopped", "line": line} for line in range(1, 100)]
    found = tried(json.dumps(told))
    assert isinstance(found, tuple) and len(found) == MOST_FAULTS


@pytest.mark.parametrize(
    "told", ["", "{}", "[1]", '[{"kind": "other"}]', "null", "[" * 100_000]
)
def test_what_can_t_be_read_is_never_taken_for_a_page_that_works(told: str) -> None:
    found = tried(told)
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_with_no_app_there_is_no_answer() -> None:
    assert tried(CLOSED) == CLOSED
