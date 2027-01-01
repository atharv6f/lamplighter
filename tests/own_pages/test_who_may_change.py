"""Only a chat with you may change Lamplighter itself."""

import asyncio
from dataclasses import replace

import pytest

from lamplighter.app.own_pages import ChangeTool
from lamplighter.core import asking_run_spec
from lamplighter.core.changed_call import may_change
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.run_spec import RunSpec
from tests.job_life_kit import says
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.own_pages.kit import CHANGE
from tests.run_history import SPEC
from tests.test_asking import one_run

CHAT = asking_run_spec(SPEC)
TOOL = ChangeTool(lambda: None, knows_kept=False)


def _offered(spec: RunSpec) -> bool:
    model = ModelByRequest(in_order(says("Hello.")))
    asyncio.run(one_run(in_memory(model, tools=TOOL), spec, "Hi."))
    return CHANGE in {tool.name for tool in model.requests[0].tools}


def test_a_chat_with_you_may() -> None:
    assert _offered(CHAT)


@pytest.mark.parametrize(
    "spec",
    [
        SPEC,
        follow_up_spec(job_run_spec(SPEC)),
        replace(CHAT, kind="shadow"),
    ],
    ids=["a trial", "what a job put aside", "a rehearsal"],
)
def test_no_other_run_may(spec: RunSpec) -> None:
    assert not _offered(spec)


def test_its_question_is_answered_as_it_was_put() -> None:
    # Another setting may take more of a yes than the one that was shown.
    [entry] = TOOL.list_tools()
    assert may_change(None, entry, CHAT) is None
