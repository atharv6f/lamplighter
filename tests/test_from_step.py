"""A re-run from a step: the first run's past, seen before the re-run's own events."""

import dataclasses
from collections.abc import Sequence
from datetime import UTC, datetime

from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.from_step import (
    Fork,
    FromStep,
    as_its_turn_saw,
    from_step_inbound,
    from_step_key,
    own_start_seq,
)
from lamplighter.core.from_step_turn import NotStarted, RunParts, from_step_parts
from lamplighter.core.log_as_seen import log_as_seen
from lamplighter.core.run_compare import calls_saved
from lamplighter.core.run_configs import TurnParts
from lamplighter.core.run_deps import Deps
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    ModelRequest,
    NewEvent,
    OccurrenceRow,
    event_id_for,
    rehearsal_session_id,
)
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, Scene, acted, asks, of_type, put, results, scene_of
from tests.run_history import SPEC, inbound, stop
from tests.test_shadow_run import note

# A kept chat's spec, with its one model on this Mac.
PRIVATE = dataclasses.replace(
    SPEC,
    kept_here=True,
    models=tuple(
        dataclasses.replace(
            model, profile=dataclasses.replace(model.profile, stays_on_mac=True)
        )
        for model in SPEC.models
    ),
)
ASKED_AT = datetime(2026, 11, 26, 7, 35, 12, tzinfo=UTC)


async def first_run(scene: Scene) -> tuple[Event, ...]:
    await scene.say(inbound("m1", "Note two numbers."))
    ended = await scene.turn(SPEC)
    assert isinstance(ended, TurnEnd), ended
    return await scene.events()


async def re_run(scene: Scene, step: int) -> tuple[str, TurnEnd]:
    # The re-run's brief, then one turn of its session on the forked log.
    source = await scene.events()
    (started,) = of_type(source, "run_started")
    assert started.run_id is not None
    key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, step))
    session_id = rehearsal_session_id(key)
    await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
    turn = await from_step_parts(
        session_id,
        await own_events(scene, session_id),
        key,
        scene.loop.deps,
        parts_of(scene),
    )
    assert isinstance(turn, TurnParts), turn
    assert (turn.spec.kind, turn.spec.reads_off_mac) == ("shadow", True)
    ended = await run_turn(session_id, turn.spec, turn.deps)
    assert isinstance(ended, TurnEnd), ended
    return session_id, ended


def parts_of(scene: Scene, deps: Deps | None = None) -> RunParts:
    # The parts any turn of the scene runs on. The kept ones are the same.
    async def run_parts(
        events: Sequence[Event], job: OccurrenceRow | None, kept_here: bool
    ) -> TurnParts | Failure:
        del events, job
        spec = dataclasses.replace(SPEC, kept_here=kept_here)
        return TurnParts(spec, deps or scene.loop.deps, None)

    return run_parts


def requests_of(scene: Scene) -> list[ModelRequest]:
    model = scene.loop.model
    assert isinstance(model, ModelByRequest)
    return model.requests


async def own_events(scene: Scene, session_id: str) -> tuple[Event, ...]:
    found = await scene.loop.deps.log.read(session_id, 0)
    assert not isinstance(found, Failure), found
    return found


def test_a_re_run_sends_again_the_request_its_step_sent() -> None:
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, DONE)

    async def body(scene: Scene) -> None:
        await first_run(scene)
        await re_run(scene, 2)

    acted(scene, body)
    requests = requests_of(scene)
    assert len(requests) == 4
    # The re-run's first call is the first run's second, as it was sent.
    assert requests[3].messages == requests[1].messages


def test_a_re_run_saves_only_its_own_events_and_leaves_the_first_run_as_it_was() -> (
    None
):
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, asks(put("a", "b")))

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        session_id, _ = await re_run(scene, 2)
        assert await scene.events() == first
        own = await own_events(scene, session_id)
        kinds = [event.type for event in own[:4]]
        assert kinds == [
            "session_started",
            "run_started",
            "user_message",
            "model_request",
        ]
        (started,) = of_type(own, "run_started")
        assert started.payload["trigger"] == "shadow"
        # Its calls count on from the step, and only its own replies are saved.
        assert [e.step for e in of_type(own, "model_request")] == [2, 3]
        assert len(of_type(own, "model_response")) == 2
        assert [r["harness"] for r in results(own)] == ["shadow_skipped"]
        assert scene.world.texts == {}

    acted(scene, body)


class FailingAppend:
    """A log that fails the append after `allowed` more, as a kill would stop it."""

    def __init__(self, log: EventLog, allowed: int) -> None:
        self._log = log
        self.allowed = allowed

    def __getattr__(self, name: str) -> object:
        return getattr(self._log, name)

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if self.allowed == 0:
            return Failure(kind="fatal", effect="none", message="killed", source="t")
        self.allowed -= 1
        return await self._log.append(session_id, events, expected_seq)


def causes_as_first_run(
    own: Sequence[Event], first: Sequence[Event], step: int
) -> None:
    # The re-run does what its first run did from the step on, so each of
    # its events names as its cause the twin of the event the first run's
    # twin names, by its id in the re-run's own log.
    def place(events: Sequence[Event]) -> int:
        (request,) = [e for e in of_type(events, "model_request") if e.step == step]
        return request.seq

    shift = place(first) - place(own)
    first_at = {event.event_id: event.seq for event in first}
    own_id = {event.seq: event.event_id for event in own}
    later = [event for event in own if event.seq >= place(own)]
    twins = [(e, f) for e in later for f in first if f.seq == e.seq + shift]
    assert len(twins) == len(later)
    for event, twin in twins:
        assert event.type == twin.type
        want = None if twin.cause is None else own_id[first_at[twin.cause] - shift]
        assert event.cause == want, (event, twin)
    assert any(event.cause is not None for event, _ in twins)


def test_a_cause_is_saved_as_the_id_its_event_has_where_it_is_saved() -> None:
    before = tuple(
        Event(
            event_id=event_id_for("first", seq),
            session_id="first",
            seq=seq,
            pos=seq,
            type="user_message",
            v=1,
            payload={},
            at="2026-11-26T07:35:12.000Z",
            run_id=None,
            step=None,
            duration_ms=None,
            cause=None,
        )
        for seq in (1, 2, 3)
    )
    fork = Fork("again", "first", before, start_seq=5)
    named = [
        NewEvent("tool_result", 1, {}, "2026-11-26T07:35:12.000Z", cause=cause)
        for cause in (
            event_id_for("again", 2),
            event_id_for("again", 4),
            event_id_for("again", 5),
            "message-1",
        )
    ]
    # Saved after the fork's place 4, which is the re-run's own place 6.
    saved = fork.to_save(named, expected_seq=4)
    assert [event.cause for event in saved] == [
        event_id_for("first", 2),
        event_id_for("again", 6),
        event_id_for("again", 7),
        "message-1",
    ]


def test_a_re_run_names_each_cause_as_its_own_log_keeps_it() -> None:
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, asks(note("n3")))

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        session_id, _ = await re_run(scene, 2)
        causes_as_first_run(await own_events(scene, session_id), first, 2)

    acted(scene, body)


def test_a_re_run_cut_off_part_way_carries_on_from_what_it_saved() -> None:
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, asks(note("n3")), DONE)

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        (started,) = of_type(first, "run_started")
        assert started.run_id is not None
        key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, 2))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        cut = FailingAppend(scene.loop.deps.log, 3)
        deps = dataclasses.replace(scene.loop.deps, log=cut)  # type: ignore[arg-type]
        own = await own_events(scene, session_id)
        turn = await from_step_parts(session_id, own, key, deps, parts_of(scene, deps))
        assert isinstance(turn, TurnParts), turn
        assert isinstance(await run_turn(session_id, turn.spec, turn.deps), Failure)
        # A new process: the same fork, from what was saved.
        own = await own_events(scene, session_id)
        assert own_start_seq(own) is not None
        turn = await from_step_parts(
            session_id, own, key, scene.loop.deps, parts_of(scene)
        )
        assert isinstance(turn, TurnParts), turn
        ended = await run_turn(session_id, turn.spec, turn.deps)
        assert isinstance(ended, TurnEnd), ended
        assert ended.reason == "done"
        own = await own_events(scene, session_id)
        assert len(of_type(own, "run_started")) == 1
        assert [e.step for e in of_type(own, "model_request")] == [2, 3]
        causes_as_first_run(own, first, 2)

    acted(scene, body)
    requests = requests_of(scene)
    assert requests[3].messages == requests[1].messages


def test_a_re_run_from_the_first_call_sees_only_what_came_before_it() -> None:
    scene = scene_of(asks(note("n1")), DONE, DONE)

    async def body(scene: Scene) -> None:
        await first_run(scene)
        await re_run(scene, 1)

    acted(scene, body)
    requests = requests_of(scene)
    assert requests[2].messages == requests[0].messages


def test_a_re_run_from_the_last_call_sends_it_again() -> None:
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, DONE)

    async def body(scene: Scene) -> None:
        await first_run(scene)
        await re_run(scene, 3)

    acted(scene, body)
    requests = requests_of(scene)
    assert len(requests) == 4
    assert requests[3].messages == requests[2].messages


def test_a_re_run_from_past_the_last_call_does_not_start() -> None:
    scene = scene_of(asks(note("n1")), DONE)

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        (started,) = of_type(first, "run_started")
        assert started.run_id is not None
        key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, 3))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        own = await own_events(scene, session_id)
        turn = await from_step_parts(
            session_id, own, key, scene.loop.deps, parts_of(scene)
        )
        assert isinstance(turn, NotStarted), turn

    acted(scene, body)


def test_a_kept_first_run_is_re_run_kept() -> None:
    scene = scene_of(DONE, DONE)
    asked: list[bool] = []
    parts = parts_of(scene)

    async def noted(
        events: Sequence[Event], job: OccurrenceRow | None, kept_here: bool
    ) -> TurnParts | Failure:
        asked.append(kept_here)
        return await parts(events, job, kept_here)

    async def body(scene: Scene) -> None:
        await scene.say(dataclasses.replace(inbound("m1", "Hello."), kept_here=True))
        assert isinstance(await scene.turn(PRIVATE), TurnEnd)
        (started,) = of_type(await scene.events(), "run_started")
        assert started.run_id is not None
        key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, 1))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", True))
        own = await own_events(scene, session_id)
        turn = await from_step_parts(session_id, own, key, scene.loop.deps, noted)
        assert isinstance(turn, TurnParts), turn
        assert turn.spec.kept_here

    acted(scene, body)
    assert asked == [True]


def test_a_re_run_whose_first_run_is_gone_before_it_starts_does_not_start() -> None:
    scene = scene_of(DONE)

    async def body(scene: Scene) -> None:
        key = from_step_key("chat", ASKED_AT, FromStep("run-gone", 1))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        turn = await from_step_parts(
            session_id, (), key, scene.loop.deps, parts_of(scene)
        )
        assert isinstance(turn, NotStarted), turn

    acted(scene, body)


def test_a_re_run_whose_first_run_went_after_it_started_ends_before_its_next_call() -> (
    None
):
    scene = scene_of(asks(note("n1")), DONE, DONE)

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        (started,) = of_type(first, "run_started")
        assert started.run_id is not None
        key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, 2))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        # Started, and killed before its turn's first call.
        turn = await from_step_parts(
            session_id, (), key, scene.loop.deps, parts_of(scene)
        )
        assert isinstance(turn, TurnParts), turn
        own = await own_events(scene, session_id)
        assert own_start_seq(own) is not None
        # The first run's session is deleted.
        gone = GoneRun(scene.loop.deps.log, started.run_id)
        deps = dataclasses.replace(scene.loop.deps, log=gone)  # type: ignore[arg-type]
        turn = await from_step_parts(session_id, own, key, deps, parts_of(scene))
        assert isinstance(turn, TurnParts), turn
        assert turn.spec.kept_here
        ended = await run_turn(session_id, turn.spec, turn.deps)
        assert isinstance(ended, TurnEnd), ended
        assert ended.reason == "cancelled"
        own = await own_events(scene, session_id)
        assert of_type(own, "model_request") == []

    acted(scene, body)
    assert len(requests_of(scene)) == 2


class GoneRun:
    """A log in which one run's session is gone, as after a delete."""

    def __init__(self, log: EventLog, run_id: str) -> None:
        self._log = log
        self._run_id = run_id

    def __getattr__(self, name: str) -> object:
        return getattr(self._log, name)

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        if run_id == self._run_id:
            return None
        return await self._log.session_of_run(run_id)


def test_a_stop_ends_a_re_run_before_its_next_call() -> None:
    scene = scene_of(asks(note("n1")), DONE, DONE)

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        (started,) = of_type(first, "run_started")
        assert started.run_id is not None
        key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, 2))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        turn = await from_step_parts(
            session_id, (), key, scene.loop.deps, parts_of(scene)
        )
        assert isinstance(turn, TurnParts), turn
        await scene.say(stop("x1", session_id))
        ended = await run_turn(session_id, turn.spec, turn.deps)
        assert isinstance(ended, TurnEnd), ended
        assert ended.reason == "cancelled"

    acted(scene, body)


def test_a_stop_before_a_re_run_starts_keeps_it_from_starting() -> None:
    scene = scene_of(asks(note("n1")), DONE)

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        (started,) = of_type(first, "run_started")
        assert started.run_id is not None
        key = from_step_key("chat", ASKED_AT, FromStep(started.run_id, 2))
        session_id = rehearsal_session_id(key)
        await scene.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        await scene.say(stop("x1", session_id))
        turn = await from_step_parts(
            session_id, (), key, scene.loop.deps, parts_of(scene)
        )
        assert isinstance(turn, NotStarted), turn
        assert await own_events(scene, session_id) == ()

    acted(scene, body)


def test_a_re_run_is_compared_as_its_turn_saw_it() -> None:
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, asks(note("n2")), DONE)

    async def body(scene: Scene) -> None:
        first = await first_run(scene)
        session_id, ended = await re_run(scene, 2)
        own = await own_events(scene, session_id)
        seen = as_its_turn_saw(own, first)
        (started,) = of_type(first, "run_started")
        assert started.run_id is not None
        # Its first call is the first run's own, and the same requests were
        # answered the same way until the third.
        again = calls_saved(seen, ended.run_id)
        assert len(again) == 3
        assert again[:2] == calls_saved(first, started.run_id)[:2]
        # Seen alone, its log has only the calls it made.
        assert len(calls_saved(own, ended.run_id)) == 2
        assert as_its_turn_saw(first, first) == first
        # The first run's start stands in for the re-run's, with its words.
        (own_start,) = of_type(own, "run_started")
        (seen_start,) = of_type(seen, "run_started")
        assert seen_start.run_id == ended.run_id
        assert seen_start.payload == own_start.payload
        assert seen_start.payload["trigger"] == "shadow"
        assert seen_start.seq == started.seq
        # The log as its runs saw it, as the record's pages read it.
        assert await log_as_seen(scene.loop.deps.log, session_id) == seen
        assert await log_as_seen(scene.loop.deps.log, first[0].session_id) == first

    acted(scene, body)
