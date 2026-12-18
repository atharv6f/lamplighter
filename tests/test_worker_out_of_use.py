"""A run on a config out of use ends: each pass reads it, and a parked run is woken."""

import asyncio
from dataclasses import replace

from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.harness_texts import CONFIG_REVERTED_NOTICE
from lamplighter.ports import RUN_END, Failure, utc_text
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.question_kit import asks, put, scene_of
from tests.run_history import PORTABLE, SESSION, SPEC, inbound
from tests.test_service_caps import answer_at_once
from tests.test_service_worker import ASKING, AT_1, Service, chat

STORE_DOWN = Failure(kind="unavailable", effect="none", message="Down.", source="m")


class Rollout:
    """The configs out of use, as the rollout ledger would give them now."""

    def __init__(self) -> None:
        self.answer: frozenset[str] | Failure = frozenset()
        self.reads = 0

    async def __call__(self) -> frozenset[str] | Failure:
        self.reads += 1
        return self.answer


def parked_service() -> tuple[Service, Rollout]:
    scene = scene_of(asks(put("notes", "made-up")))
    rollout = Rollout()
    scene.loop.out_of_use = rollout
    return Service(scene.loop, spec=ASKING), rollout


async def parked(made: Service) -> None:
    await made.say(chat("n1", "sess-a", "telegram", AT_1))
    await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))


async def run_end(made: Service) -> dict[str, object]:
    events = await made.loop.events("sess-a")
    (ended,) = [event for event in events if event.type == RUN_END]
    return dict(ended.payload)


def test_a_parked_run_ends_soon_after_its_config_is_taken_out_of_use() -> None:
    made, rollout = parked_service()

    async def scenario() -> dict[str, object]:
        await parked(made)
        (until,) = made.ready.parked.values()
        assert until is not None
        rollout.answer = frozenset({PORTABLE})
        await made.work_until(lambda: not made.ready.parked, most_s=60)
        await made.work_until(lambda: len(made.phone.sent) >= 2, most_s=60)
        # Woken by the revert within the worker's look time, long before
        # the question closes.
        assert utc_text(made.loop.clock.now()) < until
        # Once ended, it is not taken up again and again.
        reads = rollout.reads
        await made.work_until(lambda: False, most_s=120)
        assert rollout.reads == reads
        return await run_end(made)

    ended = asyncio.run(scenario())
    assert (ended["reason"], ended["detail"]) == ("failed", "config_reverted")
    assert made.questions.of("sess-a") is None
    assert made.phone.sent[-1].text.startswith(CONFIG_REVERTED_NOTICE)


def test_a_parked_run_on_a_config_still_in_use_stays_parked() -> None:
    made, rollout = parked_service()

    async def scenario() -> None:
        await parked(made)
        rollout.answer = frozenset({"q" * 64})
        await made.work_until(lambda: False, most_s=120)

    asyncio.run(scenario())
    assert "sess-a" in made.ready.parked
    assert len(made.phone.sent) == 1


def test_a_rollout_that_cannot_be_read_stops_the_worker() -> None:
    made, rollout = parked_service()

    async def scenario() -> tuple[Failure, bool]:
        await parked(made)
        (until,) = made.ready.parked.values()
        assert until is not None
        rollout.answer = STORE_DOWN
        failed = await made.worker.run()
        # At the next pick, not at the run's next turn when the question closes.
        return failed, utc_text(made.loop.clock.now()) < until

    assert asyncio.run(scenario()) == (STORE_DOWN, True)


def test_a_turn_on_a_config_out_of_use_ends_its_run_with_no_model_call() -> None:
    async def scene() -> tuple[object, object, int]:
        model = ModelByRequest(answer_at_once)
        loop = in_memory(model)
        rollout = Rollout()
        rollout.answer = frozenset({PORTABLE})
        accepted = await loop.inbox.accept(inbound("m1", "Hello.", SESSION))
        assert not isinstance(accepted, Failure), accepted
        got = await run_turn(SESSION, SPEC, replace(loop.deps, out_of_use=rollout))
        events = await loop.events(SESSION)
        (ended,) = [event for event in events if event.type == RUN_END]
        return got, ended.payload["detail"], len(model.requests)

    got, detail, calls = asyncio.run(scene())
    assert isinstance(got, TurnEnd) and got.reason == "failed"
    assert (detail, calls) == ("config_reverted", 0)


def test_a_turn_whose_rollout_cannot_be_read_fails_with_nothing_done() -> None:
    async def scene() -> tuple[object, int, int]:
        model = ModelByRequest(answer_at_once)
        loop = in_memory(model)
        rollout = Rollout()
        rollout.answer = STORE_DOWN
        accepted = await loop.inbox.accept(inbound("m1", "Hello.", SESSION))
        assert not isinstance(accepted, Failure), accepted
        got = await run_turn(SESSION, SPEC, replace(loop.deps, out_of_use=rollout))
        return got, len(model.requests), len(await loop.events(SESSION))

    assert asyncio.run(scene()) == (STORE_DOWN, 0, 0)
