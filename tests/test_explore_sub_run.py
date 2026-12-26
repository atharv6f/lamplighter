"""An explorer: a child that reads its parent's work folder and changes none of it."""

import asyncio
import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters import ScriptedReply
from lamplighter.app.child_tools import ChildToolsMap, OpenedChild
from lamplighter.app.only_tools import OnlyTools
from lamplighter.app.read_child import read_only_child
from lamplighter.core import Rule, RunSpec, TurnEnd, run_turn
from lamplighter.core.harness_texts import (
    AUTHORITY_ORDER,
    EXPLORE_BRIEF_LINE,
    EXPLORE_SYSTEM,
)
from lamplighter.ports import ChildStart, Failure, ModelRequest, sub_session_id
from tests.builtin_kit import tools_on
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns, check_request
from tests.run_history import SESSION, SPEC, inbound
from tests.sub_run_kit import of_type, reads, says
from tests.waiting_clock import WaitingClock

TASK = "Which file in the work folder holds the made-up lamp's price?"
REPORT = "notes/lamp.txt holds it: 42."
ANSWER = "The price is in notes/lamp.txt."
READ = reads("read_file", {"path": "notes/lamp.txt"}, "call_c")
WRITE = reads("write_file", {"path": "notes/lamp.txt", "content": "0"}, "call_w")


def _work(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    (work / "notes").mkdir(parents=True)
    (work / "notes" / "lamp.txt").write_text("Price: 42.\n")
    return work


def _spec(work: Path) -> RunSpec:
    return dataclasses.replace(
        SPEC,
        work_dir=str(work),
        sub_runs=("explore",),
        sub_run_output_cap=20_000,
    )


def _loop(work: Path, child: Sequence[ScriptedReply]) -> Loop:
    parent = (reads("explore", {"task": TASK}), says(ANSWER))

    def choose(request: ModelRequest) -> ScriptedReply:
        check_request(request)
        turns = child if EXPLORE_SYSTEM in request.system else parent
        return turns[min(assistant_turns(request), len(turns) - 1)]

    # The tools run real commands, which the loop waits on. A clock that
    # jumps whenever every task waits would pass the child's time limit
    # during one of them, so time here moves only when a test moves it.
    return in_memory(ModelByRequest(choose), tools=tools_on(work), clock=WaitingClock())


async def _run(loop: Loop, spec: RunSpec) -> TurnEnd:
    accepted = await loop.inbox.accept(inbound("m1", "Where is the lamp's price?"))
    assert not isinstance(accepted, Failure), accepted
    deps = dataclasses.replace(
        loop.deps, child_tools=ChildToolsMap(read_only_child(loop.tools))
    )
    ended = await run_turn(SESSION, spec, deps)
    assert isinstance(ended, TurnEnd), ended
    return ended


def test_an_explorer_reads_with_four_tools_and_reports(tmp_path: Path) -> None:
    work = _work(tmp_path)
    loop = _loop(work, (READ, says(REPORT)))
    ended = asyncio.run(_run(loop, _spec(work)))
    assert ended.reason == "done"
    events = asyncio.run(loop.events(SESSION))
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    assert intent.payload["sub_run"] == {
        "child": sub_session_id(SESSION, intent.seq),
        "kind": "explore",
        "text": f"{EXPLORE_BRIEF_LINE}\n{TASK}",
        "max_steps": 15,
        "max_seconds": 1200,
        # What its parent's own first call left of its limits.
        "max_tokens": 997_834,
        "max_micro_dollars": 990_568,
        "depth": 1,
        "settings": {},
    }
    # An explorer sends nothing off this Mac, so its call is no outward one.
    assert intent.payload["outward"] is False
    assert intent.payload["seen_by_others"] is False
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    assert json.loads(str(result.payload["text"])) == {
        "from": "explore",
        "outside_text": REPORT,
    }
    model = loop.model
    assert isinstance(model, ModelByRequest)
    child = [r for r in model.requests if EXPLORE_SYSTEM in r.system]
    assert child
    for request in child:
        assert request.system == (EXPLORE_SYSTEM, AUTHORITY_ORDER)
        assert [tool.name for tool in request.tools] == [
            "read_file",
            "read_only_shell",
            "read_output",
            "search_files",
        ]
    # The child read the file: its second request holds what it read.
    assert "Price: 42." in str(child[-1].messages[-1])


def test_an_explorer_that_tries_to_write_is_told_the_tool_is_unknown(
    tmp_path: Path,
) -> None:
    work = _work(tmp_path)
    loop = _loop(work, (WRITE, says(REPORT)))
    asyncio.run(_run(loop, _spec(work)))
    events = asyncio.run(loop.events(SESSION))
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    child = asyncio.run(loop.events(sub_session_id(SESSION, intent.seq)))
    (refused,) = of_type(child, "tool_result")
    assert refused.payload["harness"] == "unknown_tool"
    assert (work / "notes" / "lamp.txt").read_text() == "Price: 42.\n"


def test_an_explorer_whose_call_would_ask_is_answered_and_asks_no_one(
    tmp_path: Path,
) -> None:
    work = _work(tmp_path)
    loop = _loop(work, (READ, says(REPORT)))
    asks = Rule("ask_reads", "ask", tool="read_file")
    spec = dataclasses.replace(_spec(work), rules=(*SPEC.rules, asks))
    ended = asyncio.run(_run(loop, spec))
    assert ended.reason == "done"
    events = asyncio.run(loop.events(SESSION))
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    child = asyncio.run(loop.events(sub_session_id(SESSION, intent.seq)))
    assert of_type(child, "approval_asked") == []
    (answered,) = of_type(child, "tool_result")
    assert answered.payload["harness"] == "sub_run_cannot_ask"
    assert answered.payload["rule_id"] == "ask_reads"
    assert answered.payload["text"] == (
        "A sub-run of kind explore cannot ask the person. Say in your report"
        " what you needed, and the parent run can do it."
    )
    due = asyncio.run(loop.due())
    assert [out.kind for out in due] == ["reply"]
    assert due[0].session_id == SESSION


def test_only_tools_lists_and_runs_the_named_tools_alone(tmp_path: Path) -> None:
    work = _work(tmp_path)
    only = OnlyTools(tools_on(work), ("read_file", "search_files"))
    assert [entry.spec.name for entry in only.list_tools()] == [
        "read_file",
        "search_files",
    ]
    read = asyncio.run(only.call("read_file", {"path": "notes/lamp.txt"}))
    assert not isinstance(read, Failure) and "Price: 42." in read.text
    written = asyncio.run(only.plan("write_file", {"path": "x", "content": "y"}))
    assert isinstance(written, Failure) and written.kind == "invalid_input"
    shell = asyncio.run(only.call("read_only_shell", {"command": "ls"}))
    assert isinstance(shell, Failure) and shell.kind == "invalid_input"
    assert not (work / "x").exists()


def test_the_read_child_builds_tools_for_an_explorer_and_a_reviewer_alone(
    tmp_path: Path,
) -> None:
    open_child = read_only_child(tools_on(_work(tmp_path)))
    reader = ChildStart(
        child_session_id="c" + "1" * 24,
        kind="read_pages",
        depth=1,
        settings={"site": None},
    )
    explorer = dataclasses.replace(reader, kind="explore")
    reviewer = dataclasses.replace(reader, kind="review")

    async def each() -> list[OpenedChild | Failure]:
        return [await open_child(start) for start in (reader, explorer, reviewer)]

    refused, *opened = asyncio.run(each())
    assert isinstance(refused, Failure) and refused.kind == "unavailable"
    for built in opened:
        assert not isinstance(built, Failure)
        assert len(built.tools.list_tools()) == 4
