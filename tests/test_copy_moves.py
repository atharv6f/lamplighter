"""The loop's moves on a coding session's copy: when it is marked, and when saved."""

import dataclasses
from collections.abc import Mapping

from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.next_move import (
    STOPPED,
    CallModel,
    CarryChild,
    CloseRun,
    EndRun,
    MarkWorkspace,
    Move,
    RunCall,
    RunCheck,
    SaveWorkspace,
    SettleEffect,
    next_move,
)
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.save_step import saved_payload
from lamplighter.ports import (
    InboxEntry,
    Snapshot,
    TextPart,
    ToolEntry,
    WorkspaceHandle,
)
from tests.run_history import (
    AT,
    SPEC,
    TOOLS,
    History,
    call,
    row,
    stop,
)

COPY = "/made-up/copies/w0123456789abcdef"
HANDLE = WorkspaceHandle(
    workspace_id="w0123456789abcdef",
    repo="shop",
    folder=COPY,
    scratch="/made-up/scratch/w0123456789abcdef",
    branch="lamplighter/w0123456789abcdef",
    base="a" * 40,
    head="a" * 40,
    mode="code",
    pull=None,
    tainted=False,
    private=False,
    head_is_own=True,
    frozen=(),
)
IN_COPY = dataclasses.replace(SPEC, workspace=HANDLE, work_dir=COPY)
# A save of a copy that nothing changed.
SAVED = saved_payload(
    HANDLE.workspace_id,
    Snapshot("c" * 40, "t" * 40, (), 0, 0, "", False, None, ()),
    None,
)


def move(
    history: History,
    spec: RunSpec = IN_COPY,
    rows: tuple[InboxEntry, ...] = (),
    tools: Mapping[str, ToolEntry] = TOOLS,
) -> Move:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return next_move(made, rows, spec, tools, AT, NONE_REACHED, frozenset())


def answered() -> History:
    """A run in the copy whose model has given its whole reply."""
    history = History().start(config_id=IN_COPY.config_id)
    history.request()
    history.reply(TextPart(text="Done."))
    return history


def checked() -> History:
    """A run in the copy whose reply is checked, so only its end is left."""
    history = answered()
    history.checked()
    return history


def saved(history: History) -> None:
    history.add("workspace_saved", SAVED)


def marked(history: History, mark: str) -> None:
    payload = {"workspace_id": HANDLE.workspace_id, "mark": mark}
    history.add("workspace_marked", payload)


def outside() -> History:
    """A run in the copy whose message you forwarded, so it is tainted."""
    history = History()
    history.start(config_id=IN_COPY.config_id)
    history.said("Forwarded text.", "m2", outside=True)
    return history


# The save at the run's end.


def test_a_checked_run_in_a_copy_saves_it_before_it_ends() -> None:
    assert move(checked()) == SaveWorkspace()


def test_the_check_comes_before_the_save() -> None:
    # The claim check reads the run's effects and not the copy, so the
    # verdict is saved first and the save is the last thing before the end.
    assert isinstance(move(answered()), RunCheck)


def test_a_run_saved_after_its_last_call_ends() -> None:
    history = checked()
    saved(history)
    assert isinstance(move(history), EndRun)


def test_a_call_after_the_save_needs_another() -> None:
    history = History().start(config_id=IN_COPY.config_id)
    saved(history)
    history.request()
    history.reply(call("call_a"), reason="tool_calls")
    history.ran(call("call_a"))
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    assert move(history) == SaveWorkspace()


def test_a_stopped_run_saves_its_copy_before_it_ends() -> None:
    history = History().start(config_id=IN_COPY.config_id)
    assert move(history, rows=(row(2, stop("s2")),)) == SaveWorkspace()


def test_an_ending_after_the_save_is_closed() -> None:
    history = checked()
    saved(history)
    history.ready()
    assert isinstance(move(history), CloseRun)


def test_a_call_closed_as_not_run_needs_no_second_save() -> None:
    # A call closed as not run never started: it changed nothing, so the
    # save before it stands.
    history = History().start(config_id=IN_COPY.config_id)
    history.request()
    history.reply(call("call_a"), reason="tool_calls")
    saved(history)
    history.result(call("call_a"), "Not run.", harness="not_run")
    assert move(history, rows=(row(2, stop("s2")),)) == STOPPED


def test_a_call_cut_off_while_it_ran_needs_a_save_after_it() -> None:
    # A call stopped as it ran may have changed the copy before it was cut.
    history = History().start(config_id=IN_COPY.config_id)
    history.request()
    history.reply(call("call_a"), reason="tool_calls")
    saved(history)
    history.intent(call("call_a"))
    history.result(call("call_a"), "Stopped.", harness="stopped")
    assert move(history, rows=(row(2, stop("s2")),)) == SaveWorkspace()


def test_a_run_in_no_copy_ends_without_a_save() -> None:
    assert isinstance(move(checked(), spec=SPEC), EndRun)


# The marks.


def test_a_tainted_session_marks_its_copy_before_the_next_model_call() -> None:
    assert move(outside()) == MarkWorkspace("tainted")


def test_a_copy_marked_tainted_by_the_session_is_not_marked_again() -> None:
    history = outside()
    marked(history, "tainted")
    assert move(history) == CallModel()


def test_a_copy_whose_record_is_tainted_is_not_marked_again() -> None:
    spec = dataclasses.replace(
        IN_COPY, workspace=dataclasses.replace(HANDLE, tainted=True)
    )
    assert move(outside(), spec=spec) == CallModel()


def test_an_untainted_session_marks_nothing() -> None:
    history = History().start(config_id=IN_COPY.config_id)
    assert move(history) == CallModel()


def test_a_private_run_marks_its_copy_private() -> None:
    spec = dataclasses.replace(IN_COPY, private=True)
    history = History().start(config_id=IN_COPY.config_id)
    assert move(history, spec=spec) == MarkWorkspace("private")


def test_a_copy_private_on_its_record_is_not_marked_again() -> None:
    copy = dataclasses.replace(HANDLE, private=True)
    spec = dataclasses.replace(IN_COPY, private=True, workspace=copy)
    history = History().start(config_id=IN_COPY.config_id)
    assert move(history, spec=spec) == CallModel()


def test_a_private_mark_of_the_session_is_not_put_again() -> None:
    spec = dataclasses.replace(IN_COPY, private=True)
    history = History().start(config_id=IN_COPY.config_id)
    marked(history, "private")
    assert move(history, spec=spec) == CallModel()


def test_the_mark_comes_before_a_stop_and_the_save() -> None:
    assert move(outside(), rows=(row(2, stop("s2")),)) == MarkWorkspace("tainted")


def test_a_change_begun_is_settled_before_the_mark() -> None:
    history = outside()
    history.request()
    history.reply(call("call_a"), reason="tool_calls")
    history.intent(call("call_a"), "irreversible")
    assert isinstance(move(history), SettleEffect)


def test_a_child_started_is_carried_on_before_the_mark() -> None:
    history = outside()
    history.request()
    history.reply(call("call_a", "explore", task="Look."), reason="tool_calls")
    payload = {"call_id": "call_a", "name": "explore", "sub_run": {"kind": "explore"}}
    history.add("tool_intent", payload)
    assert isinstance(move(history), CarryChild)


def test_a_run_in_no_copy_marks_nothing() -> None:
    assert move(outside(), spec=SPEC) == CallModel()


def test_a_tainted_result_marks_the_copy_before_the_reply_s_next_call() -> None:
    history = History().start(config_id=IN_COPY.config_id)
    history.request()
    history.reply(call("call_a"), call("call_b"), reason="tool_calls")
    history.intent(call("call_a"), "read")
    payload = {"call_id": "call_a", "text": "Page.", "is_error": False}
    history.add("tool_result", {**payload, "tainted": True})
    assert move(history) == MarkWorkspace("tainted")
    marked(history, "tainted")
    assert isinstance(move(history), RunCall)


# The save before a tool that works on the copy as it is.

# The stub's `wait`, as a tool that saves first.
SAVING = {**TOOLS, "wait": dataclasses.replace(TOOLS["wait"], saves_first=True)}


def asked_for(*calls: str) -> History:
    """A run in the copy whose reply asks for these calls of `wait`."""
    history = History().start(config_id=IN_COPY.config_id)
    history.request()
    history.reply(*(call(each) for each in calls), reason="tool_calls")
    return history


def test_a_tool_that_saves_first_gets_a_save_before_its_call() -> None:
    assert move(asked_for("call_a"), tools=SAVING) == SaveWorkspace()


def test_a_tool_that_does_not_save_first_is_called_at_once() -> None:
    assert isinstance(move(asked_for("call_a")), RunCall)


def test_after_the_save_the_tool_is_called() -> None:
    history = asked_for("call_a")
    saved(history)
    assert isinstance(move(history, tools=SAVING), RunCall)


def test_a_read_run_again_after_a_kill_is_not_saved_again() -> None:
    history = asked_for("call_a")
    saved(history)
    history.intent(call("call_a"), "read")
    found = move(history, tools=SAVING)
    assert isinstance(found, RunCall)
    assert found.call.intents


def test_a_second_call_after_the_first_s_result_is_saved_again() -> None:
    history = asked_for("call_a", "call_b")
    saved(history)
    history.ran(call("call_a"))
    assert move(history, tools=SAVING) == SaveWorkspace()


def test_a_tool_that_saves_first_in_no_copy_is_called_at_once() -> None:
    assert isinstance(move(asked_for("call_a"), SPEC, tools=SAVING), RunCall)
