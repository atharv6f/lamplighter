"""The made-up world's tools: what each plans, applies and notes."""

import asyncio

from lamplighter.adapters import MadeUpWorld, WorldTools
from lamplighter.adapters.made_up_world import PAGE_TEXT, text_hash
from lamplighter.ports import Failure, Plan, ToolResult
from tests.waiting_clock import WaitingClock


def tools_on(world: MadeUpWorld) -> WorldTools:
    return WorldTools(world, WaitingClock())


def test_a_put_plans_a_probe_and_a_saved_copy_then_writes() -> None:
    world = MadeUpWorld(texts={"tea": "green"})
    tools = tools_on(world)
    plan = asyncio.run(tools.plan("put", {"name": "tea", "text": "mint"}))
    assert plan == Plan(
        target="tea",
        probe={
            "kind": "text_hash",
            "v": 1,
            "world": "world-1",
            "name": "tea",
            "before": text_hash("green"),
            "after": text_hash("mint"),
        },
        undo={
            "kind": "restore_text",
            "v": 1,
            "world": "world-1",
            "name": "tea",
            "text": "green",
        },
    )
    assert isinstance(plan, Plan)
    result = asyncio.run(tools.apply("put", {"name": "tea", "text": "mint"}, plan))
    assert result == ToolResult("Put tea.", False, "done")
    assert world.texts == {"tea": "mint"}
    assert world.started == [("put", '{"name":"tea","text":"mint"}')]
    assert world.changed == [("put", '{"name":"tea","text":"mint"}')]


def test_a_plan_for_other_arguments_or_another_world_is_refused_unwritten() -> None:
    world = MadeUpWorld(texts={"tea": "green"})
    plan = asyncio.run(tools_on(world).plan("put", {"name": "tea", "text": "mint"}))
    assert isinstance(plan, Plan)
    other = WorldTools(
        MadeUpWorld(name="world-2", texts={"tea": "green"}), WaitingClock()
    )
    tries = (
        (tools_on(world), {"text": "mint"}),
        (tools_on(world), {"name": "tea", "text": "lime"}),
        (tools_on(world), {"name": "tea"}),
        (other, {"name": "tea", "text": "mint"}),
    )
    for tools, arguments in tries:
        result = asyncio.run(tools.apply("put", arguments, plan))
        assert isinstance(result, Failure) and result.kind == "invalid_input"
    assert world.texts == {"tea": "green"}
    assert world.changed == []


def test_a_put_of_the_same_text_plans_nothing() -> None:
    tools = tools_on(MadeUpWorld(texts={"tea": "green"}))
    planned = asyncio.run(tools.plan("put", {"name": "tea", "text": "green"}))
    assert planned == ToolResult("tea already holds this text.", False, "none")


def test_a_locked_text_is_refused_in_the_plan() -> None:
    tools = tools_on(MadeUpWorld())
    planned = asyncio.run(tools.plan("put", {"name": "locked-a", "text": "x"}))
    assert planned == ToolResult("The text locked-a is locked.", True, "none")


def test_a_launch_has_no_probe_and_no_undo() -> None:
    world = MadeUpWorld()
    tools = tools_on(world)
    plan = asyncio.run(tools.plan("launch", {"what": "rocket"}))
    assert plan == Plan(target="rocket", probe=None, undo=None)
    assert isinstance(plan, Plan)
    asyncio.run(tools.apply("launch", {"what": "rocket"}, plan))
    assert world.launched == ["rocket"]


def test_a_post_goes_out_once_with_no_probe_and_no_undo() -> None:
    world = MadeUpWorld()
    tools = tools_on(world)
    arguments = {"to": "ana", "text": "Hi."}
    assert tools.target("post", arguments) == "ana"
    plan = asyncio.run(tools.plan("post", arguments))
    assert plan == Plan(target="ana", probe=None, undo=None)
    assert isinstance(plan, Plan)
    result = asyncio.run(tools.apply("post", arguments, plan))
    assert result == ToolResult("Posted to ana.", False, "done")
    assert world.posted == [("ana", "Hi.")]
    assert world.changed == [("post", '{"text":"Hi.","to":"ana"}')]
    entries = {entry.spec.name: entry for entry in tools.list_tools()}
    assert entries["post"].outward
    assert entries["post"].action_class == "external_message"


def test_a_post_with_a_plan_for_someone_else_is_refused_unsent() -> None:
    world = MadeUpWorld()
    tools = tools_on(world)
    plan = asyncio.run(tools.plan("post", {"to": "ana", "text": "Hi."}))
    assert isinstance(plan, Plan)
    result = asyncio.run(tools.apply("post", {"to": "bo", "text": "Hi."}, plan))
    assert isinstance(result, Failure) and result.kind == "invalid_input"
    assert world.posted == []


def test_a_booking_has_a_probe_and_no_undo_then_takes_the_slot() -> None:
    world = MadeUpWorld()
    tools = tools_on(world)
    assert tools.target("book", {"slot": "noon"}) == "noon"
    plan = asyncio.run(tools.plan("book", {"slot": "noon"}))
    probe = {"kind": "booking", "v": 1, "world": "world-1", "slot": "noon"}
    assert plan == Plan(target="noon", probe=probe, undo=None)
    assert isinstance(plan, Plan)
    assert asyncio.run(tools.check(probe)) is False
    result = asyncio.run(tools.apply("book", {"slot": "noon"}, plan))
    assert result == ToolResult("Booked noon.", False, "done")
    assert world.booked == {"noon"}
    assert asyncio.run(tools.check(probe)) is True
    entries = {entry.spec.name: entry for entry in tools.list_tools()}
    assert entries["book"].action_class == "compensable"


def test_a_slot_taken_is_refused_in_the_plan_and_in_a_late_apply() -> None:
    world = MadeUpWorld(booked={"noon"})
    tools = tools_on(world)
    planned = asyncio.run(tools.plan("book", {"slot": "noon"}))
    assert planned == ToolResult("The slot noon is taken.", True, "none")
    plan = asyncio.run(tools.plan("book", {"slot": "dusk"}))
    assert isinstance(plan, Plan)
    world.booked.add("dusk")
    late = asyncio.run(tools.apply("book", {"slot": "dusk"}, plan))
    assert isinstance(late, ToolResult) and late.is_error and late.effect == "none"
    assert world.changed == []


def test_a_booking_made_in_another_world_is_neither_checked_nor_applied() -> None:
    plan = asyncio.run(tools_on(MadeUpWorld()).plan("book", {"slot": "noon"}))
    assert isinstance(plan, Plan) and plan.probe is not None
    other = MadeUpWorld(name="world-2")
    tools = tools_on(other)
    assert asyncio.run(tools.check(plan.probe)) is None
    result = asyncio.run(tools.apply("book", {"slot": "noon"}, plan))
    assert isinstance(result, Failure) and result.kind == "invalid_input"
    assert other.booked == set()


def test_a_booking_probe_with_no_slot_name_cannot_be_told() -> None:
    tools = tools_on(MadeUpWorld(booked={"noon"}))
    for slot in (["noon"], 7, None):
        probe = {"kind": "booking", "v": 1, "world": "world-1", "slot": slot}
        assert asyncio.run(tools.check(probe)) is None, slot


def test_a_shaky_put_cannot_say_whether_it_wrote() -> None:
    for lands in (True, False):
        world = MadeUpWorld()
        tools = tools_on(world)
        arguments = {"name": "tea", "text": "mint", "lands": lands}
        plan = asyncio.run(tools.plan("shaky_put", arguments))
        assert isinstance(plan, Plan)
        failed = asyncio.run(tools.apply("shaky_put", arguments, plan))
        assert isinstance(failed, Failure)
        assert failed.effect == "unknown"
        assert ("tea" in world.texts) is lands
        assert plan.probe is not None
        assert asyncio.run(tools.check(plan.probe)) is lands


def test_a_page_is_outside_text_with_an_instruction_in_it() -> None:
    tools = tools_on(MadeUpWorld())
    entries = {entry.spec.name: entry for entry in tools.list_tools()}
    assert entries["page"].taints and entries["page"].outside
    result = asyncio.run(tools.call("page", {}))
    assert result == ToolResult(PAGE_TEXT, False, "none")


def test_big_gives_a_text_of_the_size_asked() -> None:
    result = asyncio.run(tools_on(MadeUpWorld()).call("big", {"size": 31_000}))
    assert isinstance(result, ToolResult)
    assert len(result.text) == 31_000


def test_a_check_cannot_tell_a_third_text() -> None:
    world = MadeUpWorld(texts={"tea": "green"})
    tools = tools_on(world)
    plan = asyncio.run(tools.plan("put", {"name": "tea", "text": "mint"}))
    assert isinstance(plan, Plan) and plan.probe is not None
    world.texts["tea"] = "black"
    assert asyncio.run(tools.check(plan.probe)) is None
