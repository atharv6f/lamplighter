"""A researcher: a child that searches the web, reads its pages, and reads no file."""

import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWebSearch, ScriptedBreak, ScriptedReply
from lamplighter.app.child_tools import ChildToolsMap
from lamplighter.app.read_child import read_only_child
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.harness_texts import (
    AUTHORITY_ORDER,
    RESEARCH_BRIEF_LINE,
    RESEARCH_READ_NO_PAGE,
    RESEARCH_SYSTEM,
)
from lamplighter.core.limits import must_report
from lamplighter.core.run_view import RunView, view_of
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
from tests.model_by_request import (
    Choose,
    ModelByRequest,
    assistant_turns,
    check_request,
)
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


def _in_order(turns: tuple[ScriptedReply, ...]) -> Choose:
    return lambda request: turns[min(assistant_turns(request), len(turns) - 1)]


_READS_ONE_PAGE = _in_order(CHILD)


def _run(tmp_path: Path, child: Choose = _READS_ONE_PAGE) -> tuple[Loop, list[Event]]:
    parent = _in_order((reads("research_web", {"task": TASK}), says(ANSWER)))

    def choose(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        check_request(request)
        return (child if RESEARCH_SYSTEM in request.system else parent)(request)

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
        assert request.system[:-1] == (RESEARCH_SYSTEM, AUTHORITY_ORDER)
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
    call = ToolCallPart("call_f", "web_fetch", {"url": SITE})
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
    _, events = _run(tmp_path, _in_order((_notes(beside_the_call), says(last))))
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    given = json.loads(str(result.payload["text"]))
    assert given["outside_text"] == reported


@pytest.mark.parametrize(
    "on_the_way",
    [
        (),
        (reads("web_search", {"query": QUERY}, "call_s"),),
        (reads("web_fetch", {"url": "https://example.test/gone"}, "call_f"),),
    ],
)
def test_a_report_of_a_researcher_that_read_no_page_says_so_first(
    tmp_path: Path, on_the_way: tuple[ScriptedReply, ...]
) -> None:
    claims = "All of this is from the official pages."
    _, events = _run(tmp_path, _in_order((*on_the_way, says(claims))))
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    given = json.loads(str(result.payload["text"]))
    assert given["outside_text"] == f"{RESEARCH_READ_NO_PAGE}\n\n{claims}"


def test_a_researcher_near_its_limit_loses_its_tools_and_still_reports(
    tmp_path: Path,
) -> None:
    def never_done(request: ModelRequest) -> ScriptedReply:
        if "this run is near its limit" in str(request.messages[-1]):
            return says(REPORT)
        turn = assistant_turns(request)
        return reads("web_search", {"query": f"towers {turn}"}, f"call_{turn}")

    loop, events = _run(tmp_path, never_done)
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    assert str(json.loads(str(result.payload["text"]))["outside_text"]).endswith(REPORT)
    child = result.payload["sub_run"]
    assert isinstance(child, dict)
    # Of its 30 model calls, the 28th asked for a search and got the word.
    assert (child["reason"], child["steps"]) == ("done", 29)
    assert len(_child_requests(loop)) == 29


def _view(**used: int) -> RunView:
    view = view_of(())
    assert isinstance(view, RunView)
    return dataclasses.replace(view, **used)


@pytest.mark.parametrize(
    ("limit", "used", "enough"),
    [
        ("max_steps", "step", 18),
        ("max_seconds", "used_ms", 15_000),
        ("max_tokens", "used_tokens", 15),
        ("max_micro_dollars", "used_micro_dollars", 15),
    ],
)
def test_each_limit_brings_a_sub_run_to_its_report(
    limit: str, used: str, enough: int
) -> None:
    large = dict.fromkeys(
        ("max_steps", "max_seconds", "max_tokens", "max_micro_dollars"), 1_000_000
    )
    child = dataclasses.replace(SPEC, sub_run_kind="made_up", **{**large, limit: 20})
    assert must_report(_view(**{used: enough}), child)
    assert not must_report(_view(**{used: enough - 1}), child)
    # A chat you can go on with is never held to it.
    chat = dataclasses.replace(child, sub_run_kind=None)
    assert not must_report(_view(**{used: enough}), chat)
