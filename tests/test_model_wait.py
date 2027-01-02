"""A run with no model to call waits for one that is being downloaded."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import AwaitingModel, RunSpec, TurnEnd, run_turn
from lamplighter.ports import Event, ModelRequest
from tests.ladder_kit import (
    DOWN,
    FRONTIER,
    FRONTIER_PROFILE,
    LADDER,
    LOCAL,
    LOCAL_PROFILE,
    SteeredHealth,
    kept_here,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.model_samples import PROFILE
from tests.question_kit import DONE, of_type
from tests.run_history import MODEL_NAME, SESSION, SPEC, inbound, stop
from tests.sub_run_kit import (
    CHILD_TURNS,
    PARENT_SPEC,
    PARENT_TURNS,
    ChildLoop,
    by_run,
    child_loop,
    is_child,
)
from tests.test_service_worker import AT_1, AT_2, Service, chat

ONE = frozenset({PROFILE.model})
NONE = frozenset[str]()


class Download:
    """A model on its way: `ends` says it is over, with the model here or not."""

    def __init__(self, loop: Loop) -> None:
        self.health = SteeredHealth(DOWN)
        self.names = ONE
        loop.health = {MODEL_NAME: self.health}
        loop.coming = lambda: self.names

    def ends(self, here: bool) -> None:
        self.names = NONE
        self.health.answer = None if here else DOWN


def waiting() -> tuple[Loop, Download]:
    loop = in_memory(ModelByRequest(in_order(DONE, DONE, DONE)))
    return loop, Download(loop)


def events_of(loop: Loop, session_id: str = SESSION) -> tuple[Event, ...]:
    return asyncio.run(loop.events(session_id))


def endings(events: tuple[Event, ...]) -> list[tuple[object, object]]:
    ends = of_type(events, "run_end")
    return [(end.payload["reason"], end.payload["detail"]) for end in ends]


def test_a_run_waits_for_its_model_and_answers_once_it_is_here() -> None:
    loop, download = waiting()

    async def body() -> None:
        await loop.inbox.accept(inbound("m1", "Hello."))
        first = await run_turn(SESSION, SPEC, loop.deps)
        assert first == AwaitingModel(SESSION, ONE, SPEC.portable_config_id)
        saved = await loop.events(SESSION)
        assert await run_turn(SESSION, SPEC, loop.deps) == first
        # Waiting longer saves nothing more.
        assert await loop.events(SESSION) == saved
        download.ends(here=True)
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)

    asyncio.run(body())
    assert endings(events_of(loop)) == [("done", "")]


def ladder_loop(coming: str) -> Loop:
    loop = in_memory(ModelByRequest(in_order(DONE)))
    loop.coming = lambda: frozenset({coming})
    loop.health = {LOCAL: SteeredHealth(DOWN), FRONTIER: SteeredHealth()}
    return loop


def ladder_turn(loop: Loop, spec: RunSpec) -> object:
    async def body() -> object:
        await loop.inbox.accept(inbound("m1", "Hello."))
        models = dict.fromkeys((LOCAL, FRONTIER), loop.model)
        deps = dataclasses.replace(loop.deps, models=models)
        return await run_turn(SESSION, spec, deps)

    return asyncio.run(body())


def test_a_backup_that_is_up_answers_with_no_wait() -> None:
    loop = ladder_loop(LOCAL_PROFILE.model)
    assert isinstance(ladder_turn(loop, LADDER), TurnEnd)
    assert endings(events_of(loop)) == [("done", "")]


def test_a_kept_run_waits_and_is_not_given_the_backup() -> None:
    found = ladder_turn(ladder_loop(LOCAL_PROFILE.model), kept_here())
    assert isinstance(found, AwaitingModel)
    assert found.models == {LOCAL_PROFILE.model}


def test_a_model_the_run_may_not_use_is_not_waited_for() -> None:
    loop = ladder_loop(FRONTIER_PROFILE.model)
    assert isinstance(ladder_turn(loop, kept_here()), TurnEnd)
    assert endings(events_of(loop)) == [("failed", "no_model")]


def test_a_rehearsal_never_waits() -> None:
    loop, _download = waiting()

    async def body() -> None:
        await loop.inbox.accept(inbound("m1", "Hello."))
        shadow = dataclasses.replace(SPEC, kind="shadow")
        assert isinstance(await run_turn(SESSION, shadow, loop.deps), TurnEnd)

    asyncio.run(body())
    assert endings(events_of(loop)) == [("failed", "no_model")]


def test_a_stop_ends_a_run_that_waits() -> None:
    loop, _download = waiting()

    async def body() -> None:
        await loop.inbox.accept(inbound("m1", "Hello."))
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), AwaitingModel)
        await loop.inbox.accept(stop("s1"))
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)

    asyncio.run(body())
    assert [reason for reason, _ in endings(events_of(loop))] == ["cancelled"]


def test_a_wait_is_over_once_one_of_its_models_is_here() -> None:
    wait = AwaitingModel(SESSION, frozenset({"main", "backup"}), None)
    assert not wait.is_over(frozenset({"main", "backup", "another"}))
    assert wait.is_over(frozenset({"backup"}))


# The service's worker.


async def parked(made: Service) -> None:
    await made.say(chat("n1", "sess-a", "telegram", AT_1))
    await made.work_until(lambda: bool(made.ready.parked))


def test_the_worker_parks_the_run_and_asks_no_more_until_the_download_ends() -> None:
    loop, download = waiting()
    made = Service(loop, spec=SPEC)

    async def body() -> None:
        await parked(made)
        asked = download.health.asked
        await made.work_until(lambda: False, most_s=120)
        assert made.ready.parked == {"sess-a": None}
        assert download.health.asked == asked

    asyncio.run(body())
    assert endings(events_of(loop, "sess-a")) == []


@pytest.mark.parametrize(
    ("here", "ending"), [(True, ("done", "")), (False, ("failed", "no_model"))]
)
def test_the_worker_goes_on_once_the_download_is_over(
    here: bool, ending: tuple[object, object]
) -> None:
    loop, download = waiting()
    made = Service(loop, spec=SPEC)

    async def body() -> None:
        await parked(made)
        download.ends(here)
        await made.work_until(lambda: not made.ready.parked, most_s=60)
        await made.work_until(lambda: bool(made.phone.sent), most_s=60)

    asyncio.run(body())
    assert endings(events_of(loop, "sess-a")) == [ending]


def test_a_message_to_a_chat_that_waits_joins_the_same_run() -> None:
    loop, download = waiting()
    made = Service(loop, spec=SPEC)

    async def body() -> None:
        await parked(made)
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: False, most_s=60)
        assert await loop.pending() == ()
        assert made.ready.parked == {"sess-a": None}
        download.ends(here=True)
        await made.work_until(lambda: bool(made.phone.sent), most_s=60)

    asyncio.run(body())
    events = events_of(loop, "sess-a")
    assert len(of_type(events, "user_message")) == 2
    assert endings(events) == [("done", "")]


def test_a_run_stopped_while_it_waited_is_not_carried_on_when_the_model_comes() -> None:
    loop, download = waiting()
    made = Service(loop, spec=SPEC)

    async def body() -> None:
        await parked(made)
        await made.say(stop("s1", "sess-a"))
        await made.work_until(lambda: False, most_s=60)
        turns = len(made.specs)
        download.ends(here=True)
        await made.work_until(lambda: False, most_s=60)
        assert len(made.specs) == turns

    asyncio.run(body())
    assert [reason for reason, _ in endings(events_of(loop, "sess-a"))] == ["cancelled"]


def child_waiting() -> tuple[ChildLoop, Download]:
    # The model goes as the parent has started its child.
    choose = by_run(PARENT_TURNS, CHILD_TURNS)
    loop = child_loop(in_memory(ModelByRequest(lambda request: play(request))))
    download = Download(loop)
    download.health.answer = None

    def play(request: ModelRequest) -> ScriptedReply:
        if not is_child(request) and download.names == ONE:
            download.health.answer = DOWN
        return choose(request)

    return loop, download


def test_a_child_that_waits_parks_its_root_which_a_message_does_not_wake() -> None:
    loop, download = child_waiting()
    made = Service(loop, spec=PARENT_SPEC)

    async def body() -> None:
        await parked(made)
        asked = download.health.asked
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: False, most_s=60)
        assert download.health.asked == asked
        download.ends(here=True)
        await made.work_until(lambda: bool(made.phone.sent), most_s=120)

    asyncio.run(body())
    assert ("done", "") in endings(events_of(loop, "sess-a"))
