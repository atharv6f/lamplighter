"""A parent run starts a sub-run, carries its child on, and saves its report."""

import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from lamplighter.adapters import MadeUpWorld
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.core import RunSpec, TurnEnd
from lamplighter.core.approval_step import Waiting
from lamplighter.core.child_spec import child_spec
from lamplighter.core.harness_texts import (
    AUTHORITY_ORDER,
    READ_PAGES_BRIEF_LINE,
    READER_SYSTEM,
)
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.run_view import RunView, SavedIntent, view_of
from lamplighter.core.sub_run_brief import SubRunBrief, brief_of
from lamplighter.core.sub_run_start import brief_row
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    SUB_RUN_CHANNEL,
    Event,
    Failure,
    FrozenPath,
    Inbound,
    Sender,
    SubRunOrigin,
    event_id_for,
    sub_session_id,
    utc_text,
)
from tests.loop_kit import Loop, in_memory, stop_now
from tests.model_by_request import ModelByRequest
from tests.run_history import AT, SESSION, History
from tests.sub_run_kit import (
    ANSWER,
    CHILD_TURNS,
    PARENT_SPEC,
    PARENT_TURNS,
    POSTED,
    POSTING_CHILD_TURNS,
    REPORT,
    TASK,
    Children,
    ask,
    by_run,
    deps_with,
    of_type,
    parent_loop,
    posting_tools,
    reads,
    says,
    turn,
)
from tests.test_save_step import copy_of, in_copy
from tests.workspace_kit import CODE_RULES, REPOS


async def _started_and_reported(
    loop: Loop,
) -> tuple[tuple[Event, ...], Event, list[Event]]:
    events = await loop.events(SESSION)
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    results = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    return events, intent, results


def test_a_reader_reports_to_its_parent_and_sends_nothing_itself() -> None:
    asyncio.run(_a_reader_reports_to_its_parent_and_sends_nothing_itself())


async def _a_reader_reports_to_its_parent_and_sends_nothing_itself() -> None:
    loop = parent_loop()
    children = Children()
    await ask(loop)
    ended = await turn(deps_with(loop, children))
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    _, intent, results = await _started_and_reported(loop)
    child = sub_session_id(SESSION, intent.seq)
    assert intent.payload["sub_run"] == {
        "child": child,
        "kind": "read_pages",
        "text": f"{READ_PAGES_BRIEF_LINE}\n{TASK}",
        "max_steps": 30,
        "max_seconds": 600,
        "max_tokens": 600_000,
        "max_micro_dollars": 600_000,
        "depth": 1,
        "settings": {"site": None},
    }
    assert [start.settings for start in children.opened] == [{"site": None}]
    (result,) = results
    assert result.cause == intent.event_id
    assert json.loads(str(result.payload["text"])) == {
        "from": "read_pages",
        "outside_text": REPORT,
    }
    assert result.payload["outside"] is True and result.payload["tainted"] is True
    report = result.payload["sub_run"]
    assert isinstance(report, dict)
    assert report["child"] == child and report["reason"] == "done"
    assert report["steps"] == 2 and report["tainted"] is True
    child_events = await loop.events(child)
    assert child_events[0].payload["parent"] == {
        "session_id": SESSION,
        "run_id": intent.run_id,
        "intent_seq": intent.seq,
        "kind": "read_pages",
        "depth": 1,
    }
    (run_started,) = of_type(child_events, RUN_STARTED)
    assert run_started.payload["trigger"] == "sub_run"
    assert len(of_type(child_events, RUN_END)) == 1
    due = await loop.due()
    assert [out.session_id for out in due] == [SESSION]
    assert due[0].text.startswith(ANSWER)
    assert await loop.pending() == ()
    assert [start.child_session_id for start in children.opened] == [child]
    assert children.closed == [child]


def test_a_run_in_a_copy_starts_a_reader_that_works_in_no_copy(
    tmp_path: Path,
) -> None:
    # A coding run keeps the chat's reader; its child reads pages, and only
    # the root saves the copy.
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    handle = copy_of(workspace)
    spec = dataclasses.replace(
        in_copy(handle),
        sub_runs=("read_pages",),
        max_sub_runs=4,
        sub_run_output_cap=20_000,
    )
    asyncio.run(_a_run_in_a_copy_starts_a_reader(workspace, spec))


async def _a_run_in_a_copy_starts_a_reader(
    workspace: InMemoryWorkspace, spec: RunSpec
) -> None:
    loop = parent_loop()
    children = Children()
    await ask(loop)
    deps = dataclasses.replace(deps_with(loop, children), workspace=workspace)
    ended = await turn(deps, spec)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    _, intent, results = await _started_and_reported(loop)
    (result,) = results
    report = result.payload["sub_run"]
    assert isinstance(report, dict) and report["reason"] == "done"
    child = sub_session_id(SESSION, intent.seq)
    assert [start.child_session_id for start in children.opened] == [child]
    (root_start,) = of_type(await loop.events(SESSION), RUN_STARTED)
    (child_start,) = of_type(await loop.events(child), RUN_STARTED)
    assert "workspace" in root_start.payload
    assert "workspace" not in child_start.payload


def test_the_child_runs_on_its_kinds_texts_and_tools_alone() -> None:
    asyncio.run(_the_child_runs_on_its_kinds_texts_and_tools_alone())


async def _the_child_runs_on_its_kinds_texts_and_tools_alone() -> None:
    loop = parent_loop()
    await ask(loop)
    await turn(deps_with(loop, Children()))
    model = loop.model
    assert isinstance(model, ModelByRequest)
    child_requests = [r for r in model.requests if READER_SYSTEM in r.system]
    parent_requests = [r for r in model.requests if READER_SYSTEM not in r.system]
    assert child_requests and parent_requests
    for request in child_requests:
        assert request.system == (READER_SYSTEM, AUTHORITY_ORDER)
        assert [tool.name for tool in request.tools] == ["browser_open"]
    for request in parent_requests:
        assert "read_pages" in [tool.name for tool in request.tools]


def test_the_childs_spending_counts_against_its_parent() -> None:
    asyncio.run(_the_childs_spending_counts_against_its_parent())


async def _the_childs_spending_counts_against_its_parent() -> None:
    # The parent may spend less than the child spends: once the report is
    # saved, the parent's next pass finds its tokens used up.
    loop = parent_loop()
    await ask(loop)
    spec = dataclasses.replace(PARENT_SPEC, max_tokens=900)
    ended = await turn(deps_with(loop, Children()), spec)
    assert isinstance(ended, TurnEnd) and ended.reason == "limit"
    events, intent, (result,) = await _started_and_reported(loop)
    report = result.payload["sub_run"]
    assert isinstance(report, dict)
    tokens = report["tokens"]
    assert isinstance(tokens, int) and tokens > 0
    (hit,) = of_type(events, "limit_hit")
    assert hit.payload["limit"] == "tokens"
    brief = intent.payload["sub_run"]
    assert isinstance(brief, dict)
    most = brief["max_tokens"]
    assert isinstance(most, int) and most < 900


def test_a_run_at_its_cap_starts_no_sub_run() -> None:
    asyncio.run(_a_run_at_its_cap_starts_no_sub_run())


async def _a_run_at_its_cap_starts_no_sub_run() -> None:
    loop = parent_loop()
    await ask(loop)
    spec = dataclasses.replace(PARENT_SPEC, max_sub_runs=0)
    children = Children()
    await turn(deps_with(loop, children), spec)
    events = await loop.events(SESSION)
    assert not [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    (result,) = of_type(events, "tool_result")
    assert result.payload["harness"] == "sub_run_cap"
    assert result.payload["text"] == "This run has started 0 sub-runs, the most it may."
    assert children.opened == []


def test_a_run_counts_the_sub_runs_it_has_started_against_its_cap() -> None:
    asyncio.run(_a_run_counts_the_sub_runs_it_has_started_against_its_cap())


async def _a_run_counts_the_sub_runs_it_has_started_against_its_cap() -> None:
    parent = (
        reads("read_pages", {"task": TASK}, "call_1"),
        reads("read_pages", {"task": TASK}, "call_2"),
        says(ANSWER),
    )
    loop = parent_loop(parent)
    await ask(loop)
    spec = dataclasses.replace(PARENT_SPEC, max_sub_runs=1)
    children = Children()
    deps = deps_with(loop, children)
    # The first report taints the parent, but under Auto a reader's start
    # is a page read and is not asked, so the cap alone stops the second.
    ended = await turn(deps, spec)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    events = await loop.events(SESSION)
    second = [
        e for e in of_type(events, "tool_result") if e.payload["call_id"] == "call_2"
    ]
    assert [e.payload["harness"] for e in second] == ["sub_run_cap"]
    assert (
        second[0].payload["text"] == "This run has started 1 sub-run, the most it may."
    )
    assert len(children.opened) == 1


def test_a_run_with_no_seconds_left_starts_no_sub_run() -> None:
    asyncio.run(_a_run_with_no_seconds_left_starts_no_sub_run())


async def _a_run_with_no_seconds_left_starts_no_sub_run() -> None:
    # The model's reply takes half a second of the run's one, which leaves
    # no whole second for a child.
    loop = in_memory(ModelByRequest(by_run(PARENT_TURNS, CHILD_TURNS)))
    loop.model = ModelByRequest(by_run(PARENT_TURNS, CHILD_TURNS), loop.clock, 0.5)
    await ask(loop)
    spec = dataclasses.replace(PARENT_SPEC, max_seconds=1)
    children = Children()
    await turn(deps_with(loop, children), spec)
    events = await loop.events(SESSION)
    results = of_type(events, "tool_result")
    assert results and results[0].payload["harness"] == "sub_run_no_budget"
    assert children.opened == []


def test_tools_that_cannot_be_built_answer_the_call_and_use_up_the_brief() -> None:
    asyncio.run(_tools_that_cannot_be_built_answer_the_call_and_use_up_the_brief())


async def _tools_that_cannot_be_built_answer_the_call_and_use_up_the_brief() -> None:
    loop = parent_loop()
    await ask(loop)
    ended = await turn(deps_with(loop, Children(refuse=True)))
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    events, intent, _ = await _started_and_reported(loop)
    (result,) = [
        e for e in of_type(events, "tool_result") if e.cause == intent.event_id
    ]
    assert result.payload["is_error"] is True
    assert result.payload["harness"] == "not_run"
    assert "Docker is not running." in str(result.payload["text"])
    assert await loop.events(sub_session_id(SESSION, intent.seq)) == ()
    assert await loop.pending() == ()
    native_id = event_id_for(SESSION, intent.seq)
    assert await loop.inbox.session_of(SUB_RUN_CHANNEL, native_id) == SESSION
    # The brief is the parent's, so it is used up with nothing said.
    assert [out.kind for out in await loop.due()] == ["reply"]


def test_a_stop_for_the_parent_stops_the_child_and_then_the_parent() -> None:
    asyncio.run(_a_stop_for_the_parent_stops_the_child_and_then_the_parent())


async def _a_stop_for_the_parent_stops_the_child_and_then_the_parent() -> None:
    # The stop comes once the child's tools are open, before its first step.
    loop = parent_loop()
    await ask(loop)

    async def stop_the_parent() -> None:
        await stop_now(loop, "stop1")

    ended = await turn(deps_with(loop, Children(after_open=stop_the_parent)))
    assert isinstance(ended, TurnEnd) and ended.reason == "cancelled"
    _, intent, (result,) = await _started_and_reported(loop)
    report = result.payload["sub_run"]
    assert isinstance(report, dict) and report["reason"] == "cancelled"
    assert result.payload["is_error"] is True
    child = sub_session_id(SESSION, intent.seq)
    child_ends = of_type(await loop.events(child), RUN_END)
    assert [end.payload["reason"] for end in child_ends] == ["cancelled"]
    assert await loop.pending() == ()


def test_a_childs_question_is_its_parents_wait_and_its_answer_goes_to_the_child() -> (
    None
):
    asyncio.run(_a_childs_question_is_its_parents_wait_and_its_answer_goes_to_it())


async def _a_childs_question_is_its_parents_wait_and_its_answer_goes_to_it() -> None:
    # The child reads a page, which taints it, then asks before it posts.
    loop = parent_loop(child=POSTING_CHILD_TURNS)
    await ask(loop)
    world = MadeUpWorld()
    deps = deps_with(loop, Children(tools=posting_tools(world, loop.clock)))
    waited = await turn(deps)
    assert isinstance(waited, Waiting)
    _, intent, _ = await _started_and_reported(loop)
    child = sub_session_id(SESSION, intent.seq)
    assert waited.question.session_id == child
    assert waited.question.text.startswith(
        "[Asked by a read_pages sub-run of your session.]\n"
    )
    assert waited.question.approval is not None
    assert waited.question.approval.summary.startswith("[Asked by a read_pages")
    # A yes in the parent's own conversation does not reach the child.
    await _say_yes(loop, SESSION, "y2")
    still = await turn(deps)
    assert isinstance(still, Waiting) and still.question.session_id == child
    assert world.posted == []
    await _say_yes(loop, child, "y3")
    ended = await turn(deps)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    assert world.posted == [(POSTED["to"], POSTED["text"])]
    # The parent takes the yes it was sent as a message, once the child is done.
    assert await loop.pending() == ()


async def _say_yes(loop: Loop, session: str, native_id: str) -> None:
    now = utc_text(loop.clock.now())
    yes = Inbound(
        channel="terminal",
        native_id=native_id,
        conversation=session,
        sender=Sender(id="local", verified=True),
        kind="message",
        text="yes",
        sent_at=now,
        received_at=now,
    )
    assert not isinstance(await loop.inbox.accept(yes), Failure)


def test_a_child_spec_is_the_same_for_the_same_parent_and_brief() -> None:
    brief = _brief()
    first, second = child_spec(PARENT_SPEC, brief), child_spec(PARENT_SPEC, brief)
    assert first == second
    assert first.config_id != PARENT_SPEC.config_id
    assert first.sub_runs == () and first.max_sub_runs == 0
    assert first.sub_run_kind == "read_pages" and first.depth == 1
    assert (first.max_seconds, first.max_tokens) == (100, 1000)
    private = dataclasses.replace(PARENT_SPEC, private=True)
    assert child_spec(private, brief).private is True
    # Only the job's own run says how the job went.
    assert not child_spec(dataclasses.replace(PARENT_SPEC, for_job=True), brief).for_job
    changed = dataclasses.replace(PARENT_SPEC, config_id="d" * 64)
    assert child_spec(changed, brief).config_id != first.config_id
    longer = dataclasses.replace(brief, max_seconds=101)
    assert child_spec(PARENT_SPEC, longer).config_id != first.config_id
    signed_in = dataclasses.replace(brief, settings={"site": "shop"})
    assert child_spec(PARENT_SPEC, signed_in).config_id != first.config_id
    frozen = (FrozenPath("file", "/made-up/copy/tests/test_notes.py"),)
    coding = dataclasses.replace(PARENT_SPEC, frozen=frozen)
    assert child_spec(coding, brief).frozen == frozen


@pytest.mark.parametrize("by_settings", [True, False])
def test_a_child_of_a_private_run_or_of_private_settings_is_private(
    by_settings: bool,
) -> None:
    view = view_of(History().start(private=not by_settings).events)
    assert isinstance(view, RunView)
    spec = dataclasses.replace(PARENT_SPEC, private=by_settings)
    origin = SubRunOrigin(SESSION, "run-1", 3, "read_pages", 1)
    assert brief_row("child", origin, _brief(), view, spec, AT).private is True


def test_a_child_has_no_memory_even_when_its_parent_does() -> None:
    memory = MemorySettings(
        enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
    )
    parent = dataclasses.replace(PARENT_SPEC, memory=memory)
    brief = _brief()
    assert child_spec(parent, brief).memory is None


def _brief() -> SubRunBrief:
    intent = SavedIntent(
        event_id="e",
        seq=7,
        action_class="read",
        payload={
            "sub_run": {
                "child": "c" + "0" * 24,
                "kind": "read_pages",
                "text": "x",
                "max_steps": 30,
                "max_seconds": 100,
                "max_tokens": 1000,
                "max_micro_dollars": 50,
                "depth": 1,
                "settings": {"site": None},
            }
        },
    )
    brief = brief_of(intent)
    assert brief is not None
    return brief
