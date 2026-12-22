"""A researcher: a child that searches the web, reads its pages, and reads no file."""

import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWebSearch, ScriptedReply
from lamplighter.app.child_tools import ChildToolsMap
from lamplighter.app.read_child import read_only_child
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.harness_texts import (
    AUTHORITY_ORDER,
    RESEARCH_BRIEF_LINE,
    RESEARCH_SYSTEM,
)
from lamplighter.ports import (
    Event,
    Failure,
    ModelRequest,
    TextPart,
    ToolCallPart,
    WebHit,
)
from tests.builtin_kit import tools_on
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns, check_request
from tests.run_history import SESSION, SPEC, inbound
from tests.sub_run_kit import of_type, reads, says
from tests.test_web_fetch import Net, page
from tests.waiting_clock import WaitingClock

TASK = "Which made-up tower is the tallest? Today is 2026-11-26."
QUERY = "tallest made-up tower"
SITE = "https://example.test/towers"
REPORT = f"The Lamp Tower, 90 m, read on {SITE}."
ANSWER = "The Lamp Tower is the tallest."
CHILD = (
    reads("web_search", {"query": QUERY}, "call_s"),
    reads("web_fetch", {"url": SITE}, "call_f"),
    says(REPORT),
)
SPEC_WITH_RESEARCH = dataclasses.replace(
    SPEC, sub_runs=("research_web",), max_sub_runs=4, sub_run_output_cap=20_000
)


def _run(
    tmp_path: Path, child: tuple[ScriptedReply, ...] = CHILD
) -> tuple[Loop, list[Event]]:
    parent = (reads("research_web", {"task": TASK}), says(ANSWER))

    def choose(request: ModelRequest) -> ScriptedReply:
        check_request(request)
        turns = child if RESEARCH_SYSTEM in request.system else parent
        return turns[min(assistant_turns(request), len(turns) - 1)]

    net = Net(pages={SITE: page("<h1>Lamp Tower</h1><p>It is 90 m tall.</p>")})
    found = {QUERY: [WebHit(SITE, "Towers", "A list of made-up towers.")]}
    web = dataclasses.replace(net.web(), search=FakeWebSearch(found))
    loop = in_memory(
        ModelByRequest(choose), tools=tools_on(tmp_path, web=web), clock=WaitingClock()
    )

    async def run() -> list[Event]:
        accepted = await loop.inbox.accept(inbound("m1", "The tallest tower?"))
        assert not isinstance(accepted, Failure), accepted
        deps = dataclasses.replace(
            loop.deps, child_tools=ChildToolsMap(read_only_child(loop.tools))
        )
        ended = await run_turn(SESSION, SPEC_WITH_RESEARCH, deps)
        assert isinstance(ended, TurnEnd), ended
        assert ended.reason == "done"
        return list(await loop.events(SESSION))

    return loop, asyncio.run(run())


def _child_requests(loop: Loop) -> list[ModelRequest]:
    assert isinstance(loop.model, ModelByRequest)
    return [r for r in loop.model.requests if RESEARCH_SYSTEM in r.system]


def test_a_researcher_searches_reads_a_page_and_reports(tmp_path: Path) -> None:
    loop, events = _run(tmp_path)
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    brief = intent.payload["sub_run"]
    assert isinstance(brief, dict)
    assert brief["kind"] == "research_web"
    assert brief["text"] == f"{RESEARCH_BRIEF_LINE}\n{TASK}"
    # Its words go to a search service, so its start leaves this Mac.
    assert intent.payload["outward"] is True
    assert intent.payload["seen_by_others"] is True
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    assert json.loads(str(result.payload["text"])) == {
        "from": "research_web",
        "outside_text": REPORT,
    }
    child = _child_requests(loop)
    assert len(child) == 3
    for request in child:
        assert request.system == (RESEARCH_SYSTEM, AUTHORITY_ORDER)
        # It can send words off this Mac, so it is given no tool that reads
        # a file here.
        assert [tool.name for tool in request.tools] == [
            "read_output",
            "web_fetch",
            "web_search",
        ]
    assert "A list of made-up towers." in str(child[1].messages[-1])
    assert "It is 90 m tall." in str(child[2].messages[-1])


def _notes(text: str) -> ScriptedReply:
    call = ToolCallPart("call_s", "web_search", {"query": QUERY})
    return ScriptedReply((TextPart(text), call), "tool_calls")


@pytest.mark.parametrize(
    ("beside_the_call", "last", "reported"),
    [
        ("Now I need its height.", REPORT, REPORT),
        (REPORT, "That is all.", f"{REPORT}\n\nThat is all."),
    ],
)
def test_a_report_leaves_out_the_notes_on_the_way_and_never_the_findings(
    tmp_path: Path, beside_the_call: str, last: str, reported: str
) -> None:
    _, events = _run(tmp_path, (_notes(beside_the_call), says(last)))
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    given = json.loads(str(result.payload["text"]))
    assert given["outside_text"] == reported
