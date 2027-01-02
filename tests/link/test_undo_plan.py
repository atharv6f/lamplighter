"""Tests of `undo.plan`: the plan of an undo as the link gives it, kept as shown."""

import dataclasses
from pathlib import Path

from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.link.undo_lines import undo_line
from lamplighter.app.link.undo_plan import (
    NO_FOLDER,
    NO_RUN,
    NO_RUN_NUMBER,
    NO_SESSION,
    NO_TURN_BESIDE,
    RUN_TWICE,
    undo_plan,
)
from lamplighter.core import UndoScope, plan_hash
from lamplighter.core.link import marked
from lamplighter.core.undo_plan import UndoItem
from lamplighter.ports import Failure, Reminder, remove_reminder
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.test_quiet_lanes import Lane, lanes_of
from tests.link.undo_link_kit import NEW, OLD, UndoLink, undo_link
from tests.run_history import SESSION, History
from tests.test_undo_made_up import connector_change
from tests.undo_kit import Undoing, run, seed, undoing


def _wrote(tmp_path: Path) -> tuple[UndoLink, int]:
    """A session whose one run's command changed a file the folder had."""
    undo = undoing(tmp_path)
    (undo.work / "notes.txt").write_bytes(OLD)
    # Of a reply in the run, so a later run's start comes after it.
    started = next(e.seq for e in undo.history.events if e.type == "run_started")
    effect = undo.command(lambda work: (work / "notes.txt").write_bytes(NEW), started)
    return undo_link(undo, tmp_path), effect.effect_id


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.effect) == (reason, "none")
    return found


def _second_run(undo: Undoing, ended: bool = True) -> None:
    """Add a second run to the session, ended or still open."""
    count = len(undo.history.events)
    undo.history.start(text="Again.", native_id="m2", run_id="run-2")
    if ended:
        undo.history.answered()
    seed(undo.loop, undo.history.events[count:])


def test_the_plan_puts_back_the_newest_run_and_is_kept_as_shown(
    tmp_path: Path,
) -> None:
    link, effect_id = _wrote(tmp_path)
    found = link.plan()
    assert isinstance(found, records.UndoPlanReturns), found
    plan = found.plan
    [line] = plan.lines
    assert (line.effect, line.tool, line.heading) == (effect_id, "shell", "will_undo")
    assert line.command == marked("made-up command 1", "model")
    assert line.target == marked(".", "model")
    assert (line.reason, line.makes_up, line.unsure) == (None, False, False)
    [path] = line.paths
    assert path.path == "notes.txt"
    assert path.before is not None and path.after is not None
    assert path.before.hash != path.after.hash
    # The hash is the core plan's, which a yes passes back to be found.
    scope = UndoScope(run=1, and_later=False, effect_id=None)
    core_plan = link.undo.plan(scope)
    assert plan.plan_hash == plan_hash(core_plan)
    assert link.parts.shown.find(SESSION, plan.plan_hash) == core_plan
    assert plan.session == SESSION
    assert found.at_pos == run(link.undo.loop.log.head())
    # Working out the plan changed nothing.
    assert link.file("notes.txt") == NEW


def test_a_run_is_named_by_its_id_and_later_runs_come_with_it(tmp_path: Path) -> None:
    link, effect_id = _wrote(tmp_path)
    _second_run(link.undo)
    later = link.undo.command(lambda work: (work / "more.txt").write_bytes(NEW), 500)
    assert [line.effect for line in link.shown(run="run-2").lines] == [later.effect_id]
    assert link.shown(run="run-1").lines[0].effect == effect_id
    both = link.shown(run="run-1", and_later=True)
    assert [line.effect for line in both.lines] == [later.effect_id, effect_id]
    assert link.shown(all=True) == both
    # Left out, the scope is the newest run.
    assert link.shown().plan_hash == link.shown(run="run-2").plan_hash


def test_a_run_is_named_by_its_number_as_a_footer_gives_it(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    _second_run(link.undo)
    link.undo.command(lambda work: (work / "more.txt").write_bytes(NEW), 500)
    assert link.shown(run_number=2) == link.shown(run="run-2")
    assert link.shown(run_number=1) == link.shown(run="run-1")
    both = link.shown(run_number=1, and_later=True)
    assert both == link.shown(run="run-1", and_later=True)
    for number in (0, 3, -1):
        missing = _refused(link.plan(run_number=number), "no_such")
        assert missing.message.text == NO_RUN_NUMBER
    twice = _refused(link.plan(run="run-1", run_number=1), "bad_request")
    assert twice.message.text == RUN_TWICE


def test_one_action_alone_is_planned_whatever_else_is_named(tmp_path: Path) -> None:
    link, effect_id = _wrote(tmp_path)
    other = link.undo.command(lambda work: (work / "more.txt").write_bytes(NEW))
    for scope in ({}, {"run": "run-1"}, {"all": True}):
        alone = link.shown(effect=effect_id, **scope)
        assert [line.effect for line in alone.lines] == [effect_id]
    assert other.effect_id != effect_id


def test_what_names_nothing_is_no_such(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    assert _refused(link.plan(run="run-9"), "no_such").message.text == NO_RUN
    assert _refused(link.plan("sess-z"), "no_such").message.text == NO_SESSION
    assert _refused(link.plan("not an id"), "no_such").message.text == NO_SESSION
    missing = _refused(link.plan(effect=999), "no_such")
    assert missing.message.text == f"Session {SESSION} has no effect 999."


def test_a_session_with_no_run_has_an_empty_plan(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    history = History("sess-z")
    history.add("session_started", {"channel": "terminal", "conversation": "z"})
    seed(link.undo.loop, history.events)
    for scope in ({}, {"all": True}):
        found = link.plan("sess-z", **scope)
        assert isinstance(found, records.UndoPlanReturns), found
        assert found.plan.lines == ()


def test_a_changed_file_is_left_alone_and_nothing_is_kept_to_say_yes_to(
    tmp_path: Path,
) -> None:
    link, effect_id = _wrote(tmp_path)
    (link.undo.work / "notes.txt").write_bytes(b"made-up later words\n")
    plan = link.shown()
    [line] = plan.lines
    assert (line.effect, line.heading, line.paths) == (effect_id, "changed_since", ())
    assert line.reason == marked("notes.txt changed after the run", "harness")
    assert link.parts.shown.find(SESSION, plan.plan_hash) is None


def test_a_connector_change_is_made_up_for(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    change = connector_change(undo)
    [line] = undo_link(undo, tmp_path).shown().lines
    assert (line.effect, line.heading, line.makes_up) == (
        change.effect_id,
        "will_undo",
        True,
    )
    # The call a yes allows, and your note on it, are shown before the yes.
    assert line.makes_up_by == marked('notes delete_note {"id":"n-7"}', "outside")
    assert line.makes_up_note == marked("Made up: the note the call made.", "you")


def test_a_reminder_is_taken_out_again_as_if_it_was_never_set(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    set_to = Reminder("k-1", "Call the dentist", "2026-12-28", "12:30", "UTC", None)
    connector_change(undo, remove_reminder(set_to))
    [line] = undo_link(undo, tmp_path).shown().lines
    assert (line.heading, line.makes_up, line.makes_up_by) == ("will_undo", False, None)
    assert line.reminder == records.ReminderSet(
        title=marked("Call the dentist", "model"), day="2026-12-28", time="12:30"
    )


def test_a_skill_is_named_by_the_name_you_know_it_by() -> None:
    made = ("propose_skill", "skill:short-letters", None, "will_undo", None)
    assert undo_line(UndoItem(1, "key", *made)).target.text == "short-letters"


def test_a_line_that_is_not_made_up_for_carries_no_call(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    [line] = link.shown().lines
    assert (line.makes_up_by, line.makes_up_note) == (None, None)


def test_an_open_run_refuses_with_its_words(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    _second_run(link.undo, ended=False)
    refused = _refused(link.plan(run="run-1"), "run_open")
    assert refused.message.text == (
        "This session has a run working. Wait for it to end, or stop it, then undo."
    )


def test_with_no_work_folder_no_plan_is_worked_out(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    link.parts = dataclasses.replace(link.parts, own=None, service=lambda: None)
    link.with_lanes(QuietLanes(workers=lambda: None, working=tuple, clock=link.clock))
    assert _refused(link.plan(), "not_ready").message.text == NO_FOLDER


def test_a_turn_going_on_too_long_refuses_the_plan(tmp_path: Path) -> None:
    link, _ = _wrote(tmp_path)
    chat, code = Lane(), Lane()
    lanes = lanes_of(chat=chat, code=code)
    link.with_lanes(
        QuietLanes(workers=lambda: lanes, working=lambda: (SESSION,), clock=FakeClock())
    )

    async def scene() -> object:
        async with code.turn:
            params = records.UndoPlanParams(session=SESSION)
            return await undo_plan(link.context, params)

    refused = _refused(run(scene()), "work_going_on")
    assert NO_TURN_BESIDE.why is not None
    assert refused.message.text.startswith(NO_TURN_BESIDE.why)
    assert "this chat" in refused.message.text
    assert not isinstance(link.plan(), Failure)
