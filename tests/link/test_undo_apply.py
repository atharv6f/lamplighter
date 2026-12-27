"""Tests of `undo.apply`: exactly the plan shown is carried out, or nothing is."""

import asyncio
from pathlib import Path
from typing import cast

from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.link.undo_apply import CANNOT_PUT_BACK, CHANGED, NOT_HELD
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import Worker
from lamplighter.core.event_types import EFFECTS_UNDONE
from lamplighter.core.link import marked
from lamplighter.ports import Failure, PutBack, owner_wire
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.test_quiet_lanes import Lane
from tests.link.undo_link_kit import NEW, OLD, UndoLink, undo_link
from tests.test_undo_made_up import connector_change
from tests.undo_kit import FailingPutBack, undoing


def _wrote(tmp_path: Path, service: bool = True) -> tuple[UndoLink, int]:
    """A session whose one run's command changed a file the folder had."""
    undo = undoing(tmp_path)
    (undo.work / "notes.txt").write_bytes(OLD)
    effect = undo.command(lambda work: (work / "notes.txt").write_bytes(NEW))
    return undo_link(undo, tmp_path, service), effect.effect_id


def _undone(found: object) -> records.UndoApplyReturns:
    assert isinstance(found, dict), found
    read = owner_wire.read_result(records.UndoApplyReturns, cast(JsonObject, found))
    assert isinstance(read, records.UndoApplyReturns), read
    return read


def _refused(found: object, reason: str, text: str | None = None) -> Refusal:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.effect) == (reason, "none")
    if text is not None:
        assert found.message.text == text
    return found


def test_the_plan_shown_is_carried_out_and_noted(tmp_path: Path) -> None:
    link, effect_id = _wrote(tmp_path)
    plan = link.shown()
    done = _undone(link.apply(plan.plan_hash))
    assert (done.undone, done.left) == ((effect_id,), ())
    assert link.file("notes.txt") == OLD
    assert [e.type for e in link.undo.events()][-1] == EFFECTS_UNDONE
    assert link.requests() == 1
    # A repeat gives the first answer, and undoes nothing again.
    again = _undone(link.apply(plan.plan_hash))
    assert (again.undone, again.left) == ((effect_id,), ())
    assert len(link.undo.of_type(EFFECTS_UNDONE)) == 1


def test_a_plan_not_held_is_refused_with_nothing_done(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    plan = link.shown()
    _refused(link.apply("0" * 64), "changed_since_shown", NOT_HELD)
    # A plan is held for the session it was shown for only.
    _refused(link.apply(plan.plan_hash, session="sess-z"), "changed_since_shown")
    assert link.file("notes.txt") == NEW
    assert link.requests() == 0


def test_a_file_changed_since_the_plan_is_refused_with_nothing_done(
    tmp_path: Path,
) -> None:
    link, _ = _wrote(tmp_path)
    plan = link.shown()
    (link.undo.work / "notes.txt").write_bytes(b"made-up later words\n")
    _refused(link.apply(plan.plan_hash), "changed_since_shown", CHANGED)
    assert link.file("notes.txt") == b"made-up later words\n"
    assert link.undo.of_type(EFFECTS_UNDONE) == []
    assert link.requests() == 0


def test_a_second_yes_to_a_plan_carried_out_is_refused(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    plan = link.shown()
    _undone(link.apply(plan.plan_hash))
    # With a new request id: nothing in scope is left to put back.
    _refused(link.apply(plan.plan_hash, "req-2"), "changed_since_shown", CHANGED)
    assert len(link.undo.of_type(EFFECTS_UNDONE)) == 1


def test_what_it_could_not_put_back_is_left_with_its_reason(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    (undo.work / "notes.txt").write_bytes(OLD)
    kept = undo.command(lambda work: (work / "notes.txt").write_bytes(NEW))
    message = connector_change(undo)
    link = undo_link(undo, tmp_path)
    # No connectors: the change cannot be made up for, and stops.
    plan = link.shown(all=True)
    done = _undone(link.apply(plan.plan_hash))
    assert done.undone == (kept.effect_id,)
    [left] = done.left
    assert (left.effect, left.heading, left.makes_up) == (
        message.effect_id,
        "will_undo",
        True,
    )
    assert left.reason is not None and left.reason.source == "outside"
    assert left.reason.text != ""


def test_a_file_that_stops_is_left_with_the_harness_words(tmp_path: Path) -> None:
    stop = PutBack("failed", "Made-up refusal.")
    undo = undoing(tmp_path, lambda inner: FailingPutBack(inner, "notes.txt", stop))
    (undo.work / "notes.txt").write_bytes(OLD)
    effect = undo.command(lambda work: (work / "notes.txt").write_bytes(NEW))
    link = undo_link(undo, tmp_path)
    done = _undone(link.apply(link.shown().plan_hash))
    assert done.undone == ()
    [left] = done.left
    assert left.effect == effect.effect_id
    assert left.reason is not None and left.reason.source == "harness"
    assert "Made-up refusal." in left.reason.text
    assert left.reason == marked(left.reason.text, "harness")


def test_safe_mode_refuses_it(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    plan = link.shown()
    link.safe = True
    _refused(link.apply(plan.plan_hash), "safe_mode")
    assert link.file("notes.txt") == NEW


def test_a_service_that_cannot_put_back_refuses_it(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path, service=False)
    plan = link.shown()
    _refused(link.apply(plan.plan_hash), "not_ready", CANNOT_PUT_BACK)
    assert link.file("notes.txt") == NEW


def test_a_turn_going_on_too_long_refuses_it_with_nothing_saved(
    tmp_path: Path,
) -> None:
    link, _ = _wrote(tmp_path)
    plan = link.shown()
    chat, code = Lane(), Lane()
    lanes = WorkerLanes({"chat": cast(Worker, chat), "code": cast(Worker, code)})
    link.with_lanes(
        QuietLanes(workers=lambda: lanes, working=lambda: (), clock=FakeClock())
    )

    async def scene() -> object:
        async with chat.turn:
            return await link.runner().run(
                "undo.apply",
                records.UndoApplyParams(
                    session=plan.session, plan_hash=plan.plan_hash, request_id="r"
                ),
                "made-up client",
            )

    _refused(asyncio.run(scene()), "work_going_on")
    assert link.file("notes.txt") == NEW
    assert link.requests() == 0
    # With the lanes quiet, the same request is carried out.
    done = link.apply(plan.plan_hash, "r")
    assert not isinstance(done, Refusal | Failure), done
    assert link.file("notes.txt") == OLD
