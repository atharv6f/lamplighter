"""Text from outside marks the whole session, and only a tool's own result marks it."""

import asyncio

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.core import TurnEnd, Waiting, run_turn
from lamplighter.core.policy import Rule
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.folder_scenarios import run
from tests.kill_kit import Scenario, ended, killed_once, new_world, points, run_process
from tests.kill_scenarios import calls, text
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import (
    DONE,
    PAGE,
    SEND,
    Scene,
    acted,
    asks,
    of_type,
    page,
    results,
    scene_of,
    send,
    with_rules,
)
from tests.run_history import CLAIMS_CHECK, SESSION, SPEC, History, call, inbound
from tests.waiting_clock import JumpingClock


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def outside_read(history: History, text: str = "A made-up page.") -> None:
    made = call("p1", "page")
    history.step_with(made)
    history.intent(made, "read", "page")
    history.add(
        "tool_result",
        {"call_id": "p1", "text": text, "is_error": False, "tainted": True},
    )


def test_a_session_with_no_outside_read_is_not_tainted() -> None:
    history = History().start()
    made = call()
    history.step_with(made)
    history.ran(made)
    assert view(history).tainted is False


def started_in_copy(tainted: object) -> History:
    """A session whose run starts in a copy whose record has `tainted` as given."""
    history = History()
    history.add("session_started", {"channel": "terminal", "conversation": "s"})
    history.run_id = "run-1"
    started = {
        "config_id": SPEC.config_id,
        "portable_config_id": SPEC.portable_config_id,
        "trigger": "message",
        "attempt": 0,
        "kept_here": False,
        "check": CLAIMS_CHECK,
        "workspace": {"workspace_id": "w0123456789abcdef", "tainted": tainted},
    }
    history.add("run_started", started)
    history.said("Hello.", "m1")
    return history


def test_a_run_started_in_a_tainted_copy_is_tainted_from_its_start() -> None:
    made = view(started_in_copy(True))
    assert (made.tainted, made.tainted_from) == (True, 2)


def test_a_run_started_in_a_clean_copy_is_not_tainted() -> None:
    assert view(started_in_copy(False)).tainted is False


def test_an_outside_read_taints_the_run_that_made_it() -> None:
    history = History().start()
    outside_read(history)
    assert view(history).tainted is True


def test_the_taint_outlives_the_run_and_marks_the_next_one() -> None:
    history = History().start()
    outside_read(history)
    history.answered()
    assert view(history).tainted is True
    history.start("Again.", "m2", run_id="run-2")
    assert view(history).tainted is True


def test_the_taint_outlives_a_compaction_and_a_trim_of_the_result() -> None:
    history = History().start()
    outside_read(history)
    history.summarized(history.events[-1].seq)
    history.trimmed(history.events[-1].seq)
    assert view(history).tainted is True


def test_a_result_marked_false_or_not_at_all_does_not_taint() -> None:
    history = History().start()
    made = call("p1", "page")
    history.step_with(made)
    history.intent(made, "read", "page")
    history.add(
        "tool_result",
        {"call_id": "p1", "text": "Made up.", "is_error": False, "tainted": False},
    )
    assert view(history).tainted is False


def test_after_an_outside_read_in_an_earlier_run_a_send_asks() -> None:
    scene = scene_of(asks(page()), DONE, asks(send("weather")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read the page."))
        assert isinstance(await scene.turn(), TurnEnd)
        await scene.say(inbound("m2", "Now send."))
        assert isinstance(await scene.turn(), Waiting)

    events = acted(scene, body)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["rule_id"] == "tainted_outward"
    assert scene.sent == []


def test_a_refused_outside_read_does_not_taint_so_a_send_runs() -> None:
    scene = scene_of(asks(page()), asks(send("weather")))
    spec = with_rules(Rule("deny_page", "deny", tool="page"))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read the page, then send."))
        assert isinstance(await scene.turn(spec), TurnEnd)

    events = acted(scene, body)
    refused, sent = results(events)
    assert refused["harness"] == "denied"
    assert "tainted" not in refused
    assert sent["call_id"] == "s1" and "harness" not in sent
    assert of_type(events, "approval_asked") == []
    assert scene.sent == ["weather"]


async def no_page(arguments: JsonObject) -> Failure:
    del arguments
    return Failure(kind="unavailable", effect="none", message="Gone.", source="t")


def test_a_result_its_tool_says_is_clean_is_not_marked_or_wrapped() -> None:
    async def old_chat(arguments: JsonObject) -> ToolResult:
        # The first find holds only your own words, and the next a page's.
        clean = arguments["q"] == "yours"
        return ToolResult("A made-up passage.", False, "none", clean=clean)

    tools = ScriptedTools([ScriptedTool(PAGE, old_chat, taints=True, outside=True)])
    finds = [asks(ToolCallPart(f"p-{q}", "page", {"q": q})) for q in ("yours", "page")]
    loop = in_memory(ModelByRequest(in_order(*finds, DONE)), JumpingClock(), tools)

    async def body() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(inbound("m1", "Look twice."))
        assert not isinstance(accepted, Failure), accepted
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)
        return await loop.events(SESSION)

    clean, marked = results(asyncio.run(body()))
    assert clean["text"] == "A made-up passage."
    assert "tainted" not in clean and "outside" not in clean
    assert marked["tainted"] and marked["outside"]
    assert str(marked["text"]).startswith('{"from": "page"')


def test_a_tool_that_taints_taints_with_its_failure_too() -> None:
    tools = ScriptedTools([ScriptedTool(PAGE, no_page, taints=True, outside=True)])
    loop = in_memory(
        ModelByRequest(in_order(asks(page()), DONE)), JumpingClock(), tools
    )

    async def body() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(inbound("m1", "Read the page."))
        assert not isinstance(accepted, Failure), accepted
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)
        return await loop.events(SESSION)

    (result,) = results(asyncio.run(body()))
    assert (result["failure_kind"], result["tainted"]) == ("unavailable", True)


ONE_COMMAND = Scenario(
    "one command that prints",
    waiting=(inbound("m1", "Print."),),
    tools="folder",
    clock="still",
    script={"Print.": (calls(run("c1", "echo made-up")), text("Printed."))},
)


def test_a_command_settled_from_its_ledger_row_after_a_kill_keeps_its_flag() -> None:
    probe = new_world(ONE_COMMAND)
    count = run_process(probe, ONE_COMMAND).calls
    from_row = 0
    for point in points(count):
        world = killed_once(ONE_COMMAND, point)
        (result,) = results(ended(world).events)
        if "harness" in result:
            # Cut off before its output was saved: no outside text is shown.
            assert "tainted" not in result, point
            continue
        assert result["tainted"] is True, point
        (event,) = [e for e in ended(world).events if e.type == "tool_result"]
        # A result written from the row has no time of its own.
        from_row += event.duration_ms is None
    assert from_row > 0


def test_after_someone_elses_skill_a_read_off_this_mac_asks_in_every_later_run() -> (
    None
):
    async def load(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("Made up.", False, "none", clean=True, others_skill="sorting")

    skill = ToolSpec("load_skill", "Load a made-up skill.", SEND.arguments_schema)
    tools = ScriptedTools(
        [
            ScriptedTool(skill, load, taints=True),
            ScriptedTool(SEND, no_page, outward=True),
        ]
    )
    loads = asks(ToolCallPart("l1", "load_skill", {}))
    model = ModelByRequest(in_order(loads, DONE, asks(send("weather"))))
    loop = in_memory(model, JumpingClock(), tools)

    async def body() -> tuple[Event, ...]:
        for at, expected in (("m1", TurnEnd), ("m2", Waiting)):
            accepted = await loop.inbox.accept(inbound(at, f"Go on, {at}."))
            assert not isinstance(accepted, Failure), accepted
            assert isinstance(await run_turn(SESSION, SPEC, loop.deps), expected)
        return await loop.events(SESSION)

    events = asyncio.run(body())
    (loaded,) = results(events)
    assert loaded["others_skill"] == "sorting" and "tainted" not in loaded
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["rule_id"] == "others_skill"
