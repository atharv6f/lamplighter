"""The two lanes of the service: chats and coding sessions, carried on at once."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.app.service import ServiceStores, run_service
from lamplighter.app.worker_lanes import WorkerLanes, working_sessions
from lamplighter.core import NO_CODE_SETTINGS
from lamplighter.core.coding_start import CopyDeps, CopyParts
from lamplighter.core.harness_texts import STOPPED_NOTICE
from lamplighter.core.session_lanes import CHAT_LANE, CODE_LANE, Lane
from lamplighter.ports import (
    Accepted,
    Action,
    Failure,
    Inbound,
    Inbox,
    InboxEntry,
    SubRunOrigin,
    WorkspaceHandle,
    effect_key,
    to_plain,
)
from tests.footer_kit import passed, passed_in_copy
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import MODEL_NAME, History, inbound, stop
from tests.service_kit import (
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.test_coding_start import (
    ASK,
    DONE,
    IN_COPY,
    ONE,
    coding_chat,
    parts_of,
    wall_of,
)
from tests.test_service_worker import AT_1, AT_2, AT_3, Service, chat
from tests.undo_kit import seed
from tests.waiting_clock import JumpingClock
from tests.workspace_kit import CODE_RULES, REPOS

# How long each model call in a copy takes on the clock: a long coding turn.
SLOW_S = 300.0
BOTH = (CHAT_LANE, CODE_LANE)


def slow_copies(loop: Loop) -> CopyParts:
    """Give a copy's ports whose model takes `SLOW_S` on the clock for each call."""
    model = ModelByRequest(in_order(*[IN_COPY] * 10), loop.clock, SLOW_S)

    def ports(handle: WorkspaceHandle) -> CopyDeps | Failure:
        deps = dataclasses.replace(loop.deps, models={MODEL_NAME: model})
        return CopyDeps(deps, wall_of(handle))

    return CopyParts(shown=ports, private=ports)


def service(
    tmp_path: Path, lanes: tuple[Lane, ...], loop: Loop | None = None
) -> Service:
    loop = loop or in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    return Service(
        loop,
        coding=parts_of(workspace),
        copies=slow_copies(loop),
        lanes=lanes,
    )


def test_a_chat_is_answered_while_a_coding_turn_runs(tmp_path: Path) -> None:
    made = service(tmp_path, BOTH)

    async def scenario() -> None:
        # The coding session's message comes first, so one worker would
        # carry it on first and keep the chat waiting for its whole turn.
        await made.say(
            coding_chat("n1", "sess-a"), chat("n2", "sess-b", "telegram", AT_2)
        )
        await made.work_until(lambda: len(made.phone.sent) >= 2)

    asyncio.run(scenario())
    assert [out.text for out in made.phone.sent] == [
        passed("Done."),
        passed_in_copy("Done in the copy.", ONE),
    ]
    chat_at, copy_at = made.phone.sent_at
    assert chat_at < SLOW_S <= copy_at


def test_the_chat_lane_leaves_a_coding_session_alone(tmp_path: Path) -> None:
    made = service(tmp_path, (CHAT_LANE,))

    async def scenario() -> tuple[str, ...]:
        await made.say(
            coding_chat("n1", "sess-a"), chat("n2", "sess-b", "telegram", AT_2)
        )
        await made.work_until(lambda: bool(made.phone.sent))
        # Long after the chat's answer, the coding session is still waiting.
        await made.work_until(lambda: False, most_s=2 * SLOW_S)
        return tuple(row.inbound.native_id for row in await made.loop.pending())

    assert asyncio.run(scenario()) == ("n1",)
    assert [out.text for out in made.phone.sent] == [passed("Done.")]


def test_the_coding_lane_leaves_a_chat_alone(tmp_path: Path) -> None:
    made = service(tmp_path, (CODE_LANE,))

    async def scenario() -> tuple[str, ...]:
        await made.say(
            chat("n2", "sess-b", "telegram", AT_2), coding_chat("n1", "sess-a")
        )
        await made.work_until(lambda: bool(made.phone.sent))
        await made.work_until(lambda: False, most_s=2 * SLOW_S)
        return tuple(row.inbound.native_id for row in await made.loop.pending())

    assert asyncio.run(scenario()) == ("n2",)
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ]


ORIGIN = SubRunOrigin("sess-a", "run-1", 3, "explore", 1)


def coding_run_left_open(made: Service) -> None:
    """Save sess-a's open coding run, and a child of it with its run open too."""
    root = History("sess-a")
    root.add("session_started", {"channel": "telegram", "conversation": "c"})
    root.run_id = "run-1"
    asked = {"config_id": "c", "trigger": "message", "asked": to_plain(ASK)}
    root.add("run_started", asked)
    root.said("Add a discount.", "n1")
    seed(made.loop, root.events)
    child = History("c-made-up")
    child.add("session_started", {"channel": "sub_run", "parent": to_plain(ORIGIN)})
    child.run_id = "run-c"
    child.add("run_started", {"config_id": "c", "trigger": "sub_run"})
    seed(made.loop, child.events)


def test_each_lane_makes_ready_only_its_own_runs_left_open(tmp_path: Path) -> None:
    made = service(tmp_path, BOTH)
    seed(made.loop, History("sess-b").start().events)
    coding_run_left_open(made)

    assert asyncio.run(WorkerLanes(*made.workers).mark_unfinished()) is None
    chat_ready, code_ready = made.readies
    # The child's open run makes its root ready, in its root's lane.
    assert chat_ready.is_ready("sess-b") and not chat_ready.is_ready("sess-a")
    assert code_ready.is_ready("sess-a") and not code_ready.is_ready("sess-b")
    assert not chat_ready.is_ready("c-made-up")


def test_a_child_s_row_is_its_root_s_lane_s_work(tmp_path: Path) -> None:
    made = service(tmp_path, (CHAT_LANE,))
    coding_run_left_open(made)
    brief = dataclasses.replace(
        inbound("b1", "Find the prices.", session="c-made-up"), sub_run=ORIGIN
    )

    async def scenario() -> tuple[int, tuple[str, ...]]:
        before = len(await made.events("sess-a"))
        await made.say(brief, chat("n2", "sess-b", "telegram", AT_2))
        await made.work_until(lambda: bool(made.phone.sent))
        await made.work_until(lambda: False, most_s=2 * SLOW_S)
        after = len(await made.events("sess-a"))
        pending = tuple(row.inbound.native_id for row in await made.loop.pending())
        return after - before, pending

    # The chat lane carries on the chat alone: the coding root and its
    # child's row are left to the coding lane.
    assert asyncio.run(scenario()) == (0, ("b1",))


def test_a_wake_wakes_both_lanes(tmp_path: Path) -> None:
    made = service(tmp_path, BOTH)
    WorkerLanes(*made.workers).wake()
    assert all(worker.wake.raised for worker in made.workers)


def test_between_turns_waits_for_the_coding_lane_s_turn_too(tmp_path: Path) -> None:
    made = service(tmp_path, BOTH)
    lanes = WorkerLanes(*made.workers)
    code_ready = made.readies[1]
    clock = made.loop.clock

    async def at_work() -> float:
        return clock.monotonic()

    async def mid_turn() -> float:
        while code_ready.working is None:
            await asyncio.sleep(0)
        return await lanes.between_turns(at_work)

    async def scenario() -> float:
        await made.say(coding_chat("n1", "sess-a"))
        waiting = asyncio.ensure_future(mid_turn())
        await made.work_until(lambda: waiting.done())
        return waiting.result()

    assert asyncio.run(scenario()) >= SLOW_S


def test_the_sessions_working_for_a_channel_come_chat_lane_first(
    tmp_path: Path,
) -> None:
    clock = JumpingClock()
    slow = ModelByRequest(in_order(*[DONE] * 10), clock, SLOW_S)
    made = service(tmp_path, BOTH, in_memory(slow, clock))
    lanes = WorkerLanes(*made.workers)

    async def both_working() -> tuple[tuple[str, ...], tuple[str, ...]]:
        while not all(ready.working for ready in made.readies):
            await asyncio.sleep(0)
        return lanes.working_for("telegram"), working_sessions(tuple(made.readies))

    async def scenario() -> tuple[tuple[str, ...], tuple[str, ...]]:
        await made.say(
            coding_chat("n1", "sess-a"), chat("n2", "sess-b", "telegram", AT_2)
        )
        seen = asyncio.ensure_future(both_working())
        await made.work_until(lambda: seen.done())
        return seen.result()

    working, both = asyncio.run(scenario())
    assert working == ("sess-b", "sess-a")
    assert both == ("sess-b", "sess-a")


class CodingAsks:
    """An inbox whose "Code this." messages ask for a copy. Satisfies Inbox."""

    def __init__(self, inner: Inbox) -> None:
        self._inner = inner

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        if inbound.kind == "message" and inbound.text == "Code this.":
            inbound = dataclasses.replace(inbound, workspace=ASK)
        return await self._inner.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        return await self._inner.pending()

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        return await self._inner.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        return await self._inner.session_of(channel, native_id)


def test_the_service_answers_a_coding_session_while_a_chat_s_call_is_out(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, held=True)
    opened = made.parts.open_stores

    def open_stores(at: Path) -> ServiceStores | Failure:
        stores = opened(at)
        if isinstance(stores, Failure):
            return stores
        inbox = CodingAsks(stores.stores.inbox)
        return dataclasses.replace(
            stores, stores=dataclasses.replace(stores.stores, inbox=inbox)
        )

    parts = dataclasses.replace(made.parts, open_stores=open_stores)
    refusal = f"This coding session cannot work in its copy: {NO_CODE_SETTINGS}"

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        # A new session, whose first message asks for a copy. With coding
        # off, the coding lane refuses it while the chat's call is still out.
        made.api.message("/new")
        made.api.message("Code this.")
        # Two sends to Telegram are a second apart on the clock.
        await until_in_time(
            lambda: bool(sent_starting(made.api, refusal)), made.clock, "refuse"
        )
        assert made.model.begun == 1 and not sent_starting(made.api, "Answer 1.")
        made.model.release()
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 1.")), made.clock, "answer"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_the_service_routes_a_stop_to_the_run_working_not_to_a_new_chat(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, held=True)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        # The chat's current session is no longer the one working, so only
        # the workers' word can bring the stop to the run.
        made.api.message("/new")
        made.api.message("/stop")
        await until_in_time(
            lambda: bool(sent_starting(made.api, STOPPED_NOTICE)), made.clock, "stop"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_a_session_told_late_as_a_coding_one_is_carried_in_the_coding_lane(
    tmp_path: Path,
) -> None:
    clock = JumpingClock()
    slow = ModelByRequest(in_order(*[DONE] * 10), clock, SLOW_S)
    made = service(tmp_path, BOTH, in_memory(slow, clock))
    chat_ready = made.readies[0]
    # A stop for a new session that has no run: its lane cannot be told,
    # so it is the chat lane's for now, and made ready there.
    a_stop = dataclasses.replace(
        stop("s1", "sess-a"), channel="telegram", sent_at=AT_2, received_at=AT_2
    )

    async def coding_message_mid_chat() -> None:
        while chat_ready.working != "sess-c":
            await asyncio.sleep(0)
        # The session's first message asks for a copy while a chat runs.
        await made.say(coding_chat("n1", "sess-a", AT_3))
        for worker in made.workers:
            worker.wake.wake()

    async def scenario() -> tuple[str, ...]:
        await made.say(chat("n3", "sess-c", "telegram", AT_1), a_stop)
        side = asyncio.ensure_future(coding_message_mid_chat())
        await made.work_until(lambda: len(made.phone.sent) >= 2)
        await side
        return tuple(row.inbound.native_id for row in await made.loop.pending())

    # Neither worker failed, and the stop was used up by the coding lane's
    # turn, which its first message started.
    assert asyncio.run(scenario()) == ()
    assert sorted(out.text for out in made.phone.sent) == sorted(
        [passed("Done."), passed_in_copy("Done in the copy.", ONE)]
    )


def test_a_coding_message_that_comes_while_the_chat_lane_uses_up_a_stop_waits(
    tmp_path: Path,
) -> None:
    made = service(tmp_path, BOTH)
    chat_ready = made.readies[0]
    # A stop for a new session: the chat lane's, as its lane cannot be told.
    a_stop = dataclasses.replace(
        stop("s1", "sess-a"), channel="telegram", sent_at=AT_1, received_at=AT_1
    )

    async def coding_message_mid_stop() -> bool:
        while chat_ready.working != "sess-a":
            await asyncio.sleep(0)
        await made.say(coding_chat("n1", "sess-a", AT_2))
        # The coding lane looks at once, while the chat lane's turn goes on.
        made.workers[1].wake.wake()
        return made.session_lanes.is_carried("sess-a")

    async def scenario() -> tuple[bool, tuple[str, ...]]:
        await made.say(a_stop)
        side = asyncio.ensure_future(coding_message_mid_stop())
        await made.work_until(lambda: bool(made.phone.sent))
        pending = await made.loop.pending()
        return await side, tuple(row.inbound.native_id for row in pending)

    # The chat lane's turn held its claim, and left the message, which the
    # coding lane ran in its copy once that turn was over.
    assert asyncio.run(scenario()) == (True, ())
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ]


def test_the_chat_lane_drops_a_session_told_as_the_coding_lane_s_since(
    tmp_path: Path,
) -> None:
    clock = JumpingClock()
    slow = ModelByRequest(in_order(*[DONE] * 10), clock, SLOW_S)
    # The chat lane alone, so no coding turn takes the session first.
    made = service(tmp_path, (CHAT_LANE,), in_memory(slow, clock))
    a_stop = dataclasses.replace(
        stop("s1", "sess-a"), channel="telegram", sent_at=AT_2, received_at=AT_2
    )

    async def coding_message_mid_chat() -> None:
        while made.ready.working != "sess-c":
            await asyncio.sleep(0)
        await made.say(coding_chat("n1", "sess-a", AT_3))

    async def scenario() -> tuple[str, ...]:
        # The stop makes sess-a ready in the chat lane, behind the chat.
        await made.say(chat("n3", "sess-c", "telegram", AT_1), a_stop)
        side = asyncio.ensure_future(coding_message_mid_chat())
        await made.work_until(lambda: False, most_s=2 * SLOW_S)
        await side
        return tuple(row.inbound.native_id for row in await made.loop.pending())

    # Only the chat had a turn, and sess-a's rows wait for the coding lane,
    # which may take it.
    assert asyncio.run(scenario()) == ("s1", "n1")
    assert made.specs == [False]
    assert not made.ready.is_ready("sess-a")
    assert not made.session_lanes.is_carried("sess-a")


def test_a_lone_stop_for_a_new_session_is_used_up_by_the_chat_lane(
    tmp_path: Path,
) -> None:
    made = service(tmp_path, BOTH)
    a_stop = dataclasses.replace(
        stop("s1", "sess-a"), channel="telegram", sent_at=AT_1, received_at=AT_1
    )

    async def scenario() -> tuple[tuple[InboxEntry, ...], list[str]]:
        await made.say(a_stop)
        await made.work_until(lambda: False, most_s=60)
        pending = await made.loop.pending()
        return pending, [event.type for event in await made.events("sess-a")]

    # The stop starts the session with no run, as it does with one lane.
    assert asyncio.run(scenario()) == ((), ["session_started"])


def test_a_session_the_other_lane_carries_is_passed_over_until_put_down(
    tmp_path: Path,
) -> None:
    made = service(tmp_path, BOTH)
    code_ready = made.readies[1]
    # As the chat lane holds it while it uses up a stop that came before
    # the session's lane could be told.
    made.session_lanes.claim("sess-a")

    async def scenario() -> tuple[bool, int, int]:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: False, most_s=60)
        held = code_ready.is_ready("sess-a")
        logged = len(await made.events("sess-a"))
        made.session_lanes.release("sess-a")
        await made.work_until(lambda: bool(made.phone.sent))
        return held, logged, len(made.phone.sent)

    # Ready all the while, and carried on only once put down.
    assert asyncio.run(scenario()) == (True, 0, 1)
    assert made.phone.sent[0].text == passed_in_copy("Done in the copy.", ONE)


def test_a_chat_goes_on_while_an_undo_waits_for_a_coding_turn(tmp_path: Path) -> None:
    made = service(tmp_path, BOTH)
    lanes = WorkerLanes(*made.workers)
    code_ready = made.readies[1]

    async def nothing() -> None:
        return None

    async def undo_mid_turn() -> None:
        while code_ready.working is None:
            await asyncio.sleep(0)
        undo = asyncio.ensure_future(lanes.between_turns(nothing))
        await asyncio.sleep(0)
        await made.say(chat("n2", "sess-b", "telegram", AT_2))
        lanes.wake()
        await undo

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        side = asyncio.ensure_future(undo_mid_turn())
        await made.work_until(lambda: len(made.phone.sent) >= 2)
        await side

    asyncio.run(scenario())
    assert [out.text for out in made.phone.sent] == [
        passed("Done."),
        passed_in_copy("Done in the copy.", ONE),
    ]
    assert made.phone.sent_at[0] < SLOW_S


def test_an_unsettled_change_of_an_ended_coding_run_is_the_coding_lane_s(
    tmp_path: Path,
) -> None:
    made = service(tmp_path, BOTH)
    root = History("sess-a")
    root.add("session_started", {"channel": "telegram", "conversation": "c"})
    root.run_id = "run-1"
    asked = {"config_id": "c", "trigger": "message", "asked": to_plain(ASK)}
    root.add("run_started", asked)
    root.said("Add a discount.", "n1")
    root.end()
    seed(made.loop, root.events)
    action = Action(
        session_id="sess-a",
        reply_seq=3,
        call_index=0,
        attempt=0,
        tool="write_file",
        args={"path": "made-up.txt", "content": "made-up"},
        action_class="reversible_write",
        target="made-up.txt",
        effect_key=effect_key("sess-a", 3, 0, 0),
        action_hash="b" * 64,
        outward=False,
        seen_by_others=False,
    )

    async def scenario() -> None:
        begun = await made.loop.ledger.begin(action, None, None)
        assert not isinstance(begun, Failure), begun
        assert await WorkerLanes(*made.workers).mark_unfinished() is None

    asyncio.run(scenario())
    chat_ready, code_ready = made.readies
    assert code_ready.is_ready("sess-a") and not chat_ready.is_ready("sess-a")


def test_the_coding_lane_s_session_is_working_for_its_channel_alone(
    tmp_path: Path,
) -> None:
    made = service(tmp_path, BOTH)
    lanes = WorkerLanes(*made.workers)

    async def coding_working() -> tuple[str, ...]:
        while made.readies[1].working is None:
            await asyncio.sleep(0)
        return lanes.working_for("telegram")

    async def scenario() -> tuple[str, ...]:
        await made.say(coding_chat("n1", "sess-a"))
        seen = asyncio.ensure_future(coding_working())
        await made.work_until(lambda: seen.done())
        return seen.result()

    assert asyncio.run(scenario()) == ("sess-a",)


def test_between_turns_waits_for_the_chat_lane_s_turn_too(tmp_path: Path) -> None:
    clock = JumpingClock()
    slow = ModelByRequest(in_order(*[DONE] * 10), clock, SLOW_S)
    made = service(tmp_path, BOTH, in_memory(slow, clock))
    lanes = WorkerLanes(*made.workers)
    chat_ready = made.readies[0]

    async def at_work() -> float:
        return clock.monotonic()

    async def mid_turn() -> float:
        while chat_ready.working is None:
            await asyncio.sleep(0)
        return await lanes.between_turns(at_work)

    async def scenario() -> float:
        await made.say(chat("n2", "sess-b", "telegram", AT_2))
        waiting = asyncio.ensure_future(mid_turn())
        await made.work_until(lambda: waiting.done())
        return waiting.result()

    assert asyncio.run(scenario()) >= SLOW_S
