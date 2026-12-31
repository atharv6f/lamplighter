"""The rule for a tool that keeps refusing calls that differ a little each time."""

import asyncio
from pathlib import Path
from typing import Any, get_args

import pytest

from lamplighter.core.context_build import build_request
from lamplighter.core.harness_texts import (
    REFUSALS_NOTE,
    HarnessKind,
    calls_refused_notice,
    with_refusals_note,
    with_repeat_warning,
    without_warnings,
)
from lamplighter.core.prompt_front import Front
from lamplighter.core.refusal import is_refusal, was_refused
from lamplighter.core.refusal_rule import deserves_note, refused_too_often
from lamplighter.core.route_signals import standing_signal
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import (
    ActionClass,
    Failure,
    JsonObject,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
)
from tests.artifact_chat import SESSION, ArtifactChat, make, open_chat, plain_text
from tests.artifact_chat import call as artifact_call
from tests.run_history import CONTEXT, SPEC, History, call

FRONT = Front((), ("You are a made-up helper.",))
REFUSED: JsonObject = {"text": "No.", "is_error": True, "refused": True}


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def edit(n: int) -> ToolCallPart:
    return call(f"edit_{n}", name="edit", seconds=n)


def answered(history: History, made: ToolCallPart, **payload: Any) -> None:
    history.add("tool_result", {"call_id": made.id, **payload})


def refusals(history: History, *numbers: int) -> None:
    """Refuse one different call of the same tool in each of these replies."""
    for n in numbers:
        history.step_with(edit(n))
        answered(history, edit(n), **REFUSED)


def next_is_stopped(history: History) -> bool:
    history.step_with(edit(99))
    now = view(history)
    return refused_too_often(now, len(now.calls) - 1)


def test_the_fourth_refusal_is_noted_and_the_call_after_it_ends_the_run() -> None:
    history = History().start()
    for n in range(4):
        history.step_with(edit(n))
        now = view(history)
        assert not refused_too_often(now, n)
        assert deserves_note(now, n, REFUSED) == (n == 3)
        answered(history, edit(n), **REFUSED)
    assert next_is_stopped(history)


def test_a_result_that_is_no_refusal_is_never_noted() -> None:
    history = History().start()
    refusals(history, 1, 2, 3)
    history.step_with(edit(4))
    assert not deserves_note(view(history), 3, {"text": "Done.", "is_error": False})


def test_four_refusals_in_one_reply_count_once() -> None:
    history = History().start()
    made = [edit(n) for n in range(4)]
    history.step_with(*made)
    for place, each in enumerate(made):
        assert not deserves_note(view(history), place, REFUSED)
        answered(history, each, **REFUSED)
    assert not next_is_stopped(history)


def test_reading_between_the_refusals_does_not_hide_them() -> None:
    history = History().start()
    for n in range(4):
        refusals(history, n)
        history.step_with(call(f"look_{n}", name="look"))
        history.ran(call(f"look_{n}", name="look"), f"The thing, look {n}.")
    assert next_is_stopped(history)


def test_a_call_the_tool_took_begins_the_count_again() -> None:
    history = History().start()
    refusals(history, 1, 2, 3)
    history.step_with(edit(4))
    history.ran(edit(4), "Changed.")
    refusals(history, 5)
    assert not next_is_stopped(history)


def test_a_change_by_another_tool_begins_the_count_again() -> None:
    write = call("write_1", name="write")
    history = History().start()
    refusals(history, 1, 2, 3)
    history.step_with(write)
    history.intent(write, "reversible_write")
    history.result(write, "Written.")
    refusals(history, 4)
    assert not next_is_stopped(history)


def test_an_artifact_that_another_tool_saved_begins_the_count_again() -> None:
    made = call("make_1", name="make")
    history = History().start()
    refusals(history, 1, 2, 3)
    history.step_with(made)
    history.intent(made, "read")
    answered(history, made, text="Saved.", is_error=False, artifact={"id": "a-1"})
    refusals(history, 4)
    assert not next_is_stopped(history)


def test_your_message_begins_the_count_again() -> None:
    history = History().start()
    refusals(history, 1, 2, 3)
    history.said("Try the other list.", "m2")
    refusals(history, 4)
    assert not next_is_stopped(history)


def test_a_model_the_run_moved_to_is_not_held_to_the_one_before() -> None:
    history = History().start()
    refusals(history, 1, 2, 3)
    history.chose("model-b", 1)
    refusals(history, 4)
    assert not next_is_stopped(history)


def test_another_tool_is_not_stopped_for_the_refusals_of_this_one() -> None:
    history = History().start()
    refusals(history, 1, 2, 3, 4)
    history.step_with(call(name="look"))
    assert not refused_too_often(view(history), 4)


REFUSING = {
    "arguments_unparsed",
    "arguments_invalid",
    "unknown_tool",
    "cut_off",
    "denied",
}


@pytest.mark.parametrize("harness", get_args(HarnessKind.__value__))
def test_your_no_and_a_question_that_waits_are_no_refusals(harness: str) -> None:
    history = History().start()
    for n in range(4):
        history.step_with(edit(n))
        history.result(edit(n), f"Answer {n}.", harness=harness)
    assert is_refusal({"harness": harness}) == (harness in REFUSING)
    assert next_is_stopped(history) == (harness in REFUSING)


def failed(kind: Any, effect: Any = "none") -> Failure:
    return Failure(kind=kind, effect=effect, message="No.", source="made-up")


NO = ToolResult("No.", is_error=True, effect="none")


@pytest.mark.parametrize(
    ("action_class", "outcome", "refused"),
    [
        ("reversible_write", NO, True),
        ("reversible_write", ToolResult("Done.", False, "done"), False),
        # Nothing to change is an answer. A command that ran and failed did run.
        ("reversible_write", ToolResult("It says that.", False, "none"), False),
        ("irreversible", ToolResult("exit 1", True, "done"), False),
        ("reversible_write", failed("invalid_input"), True),
        ("reversible_write", failed("conflict"), True),
        ("reversible_write", failed("unavailable"), False),
        ("reversible_write", failed("invalid_input", "unknown"), False),
        # A read's error is about what it looked for, unless it says otherwise.
        ("read", NO, False),
        ("read", failed("invalid_input"), False),
        ("read", ToolResult("No.", True, "none", refused=True), True),
        # Trouble on the way to a change is not the tool's no.
        ("external_message", ToolResult("No.", True, "none", refused=False), False),
    ],
)
def test_which_answers_of_a_tool_are_refusals(
    action_class: ActionClass, outcome: ToolResult | Failure, refused: bool
) -> None:
    assert was_refused(action_class, outcome) == refused


def test_the_note_comes_off_again_with_the_repeat_warning_under_it() -> None:
    assert without_warnings(with_refusals_note("No.")) == "No."
    both = with_refusals_note(with_repeat_warning("No."))
    assert without_warnings(both) == "No."


def test_a_noted_refusal_moves_the_run_up_when_a_model_above_is_there() -> None:
    history = History().start()
    history.step_with(edit(1))
    noted = history.result(edit(1), with_refusals_note("No."))
    assert standing_signal([noted]) == "repeated_call"


@pytest.mark.parametrize("harness", ["over_the_most", "not_run", "after_question"])
def test_a_call_that_never_got_to_its_tool_counts_for_nothing(harness: str) -> None:
    history = History().start()
    for n in range(4):
        first, second = edit(n), edit(n + 10)
        history.step_with(first, second)
        answered(history, first, **REFUSED)
        history.result(second, "Not run.", harness=harness)
    assert next_is_stopped(history)


@pytest.mark.parametrize(
    ("memory", "begins_again"),
    [
        ({"item_id": "m-1", "outcome": "accepted"}, True),
        ({"item_id": "m-1", "forgot": True, "changed": True}, True),
        ({"item_id": None, "outcome": "rejected"}, False),
        ({"item_ids": ["m-1"]}, False),
    ],
)
def test_only_a_memory_call_that_saved_something_begins_the_count_again(
    memory: JsonObject, begins_again: bool
) -> None:
    kept = call("keep_1", name="remember")
    history = History().start()
    refusals(history, 1, 2, 3)
    history.step_with(kept)
    history.intent(kept, "read")
    answered(history, kept, text="Kept.", is_error=False, memory=memory)
    refusals(history, 4)
    assert next_is_stopped(history) != begins_again


def noted_shown(history: History) -> bool:
    """Say whether the model is shown the note, in the request built now."""
    built = build_request(history.events, FRONT, CONTEXT, SPEC.models[0], 1_000_000)
    assert not isinstance(built, Failure), built
    parts = [part for message in built.messages for part in message.parts]
    (result,) = [part for part in parts if isinstance(part, ToolResultPart)]
    assert result.text.startswith("No.")
    return REFUSALS_NOTE in result.text


def test_the_note_is_shown_only_while_it_holds() -> None:
    def noted() -> History:
        history = History().start()
        history.step_with(edit(1))
        history.result(edit(1), with_refusals_note("No."))
        return history

    assert noted_shown(noted())
    moved = noted()
    moved.chose("model-b", 1)
    assert not noted_shown(moved)
    told = noted()
    told.said("Try once more.", "m2")
    assert not noted_shown(told)


def test_asking_for_artifacts_that_are_not_there_is_no_refusal(tmp_path: Path) -> None:
    chat = open_chat(tmp_path)
    missing = [artifact_call("read_artifact", id=f"a-{n}") for n in range(6)]
    results = chat.run(*missing)
    assert [each["is_error"] for each in results] == [True] * 6
    assert not any(is_refusal(each) for each in results)
    assert ending(chat)["run_reason"] == "done"


# --- end to end, with the tool the fault was found on


def wrong(n: int, artifact_id: str) -> ToolCallPart:
    # As the model wrote them: `replace` without `old`, another text each time.
    change: JsonObject = {"do": "replace", "part": "p-1", "text": f"${n}"}
    return artifact_call("change_artifact", id=artifact_id, version=1, changes=[change])


def ending(chat: ArtifactChat) -> JsonObject:
    events = asyncio.run(chat.loop.events(SESSION))
    return [each for each in events if each.type == "reply_ready"][-1].payload


def test_changes_refused_again_and_again_end_the_run_and_say_so(
    tmp_path: Path,
) -> None:
    chat = open_chat(tmp_path)
    (saved,) = chat.run(make("# Picnic\n\nIt costs $600."))
    artifact: Any = saved["artifact"]
    results = chat.run(*(wrong(n, artifact["id"]) for n in range(8)))
    *before, fourth, unrun = results
    assert [each.get("refused") for each in results] == [True] * 4 + [None]
    assert all(REFUSALS_NOTE not in plain_text(each) for each in before)
    assert plain_text(fourth).endswith(REFUSALS_NOTE)
    assert unrun["harness"] == "not_run"
    ready = ending(chat)
    assert (ready["run_reason"], ready["run_detail"]) == ("failed", "calls_refused")
    assert str(ready["text"]).startswith(calls_refused_notice("change_artifact"))


def test_a_run_told_to_stop_that_stops_ends_as_any_other(tmp_path: Path) -> None:
    chat = open_chat(tmp_path)
    (saved,) = chat.run(make("# Picnic\n\nIt costs $600."))
    artifact: Any = saved["artifact"]
    chat.run(*(wrong(n, artifact["id"]) for n in range(4)))
    assert ending(chat)["run_reason"] == "done"


def test_a_made_up_tool_s_name_is_not_repeated_to_you(tmp_path: Path) -> None:
    chat = open_chat(tmp_path)
    chat.run(*(artifact_call('press "yes" now', n=n) for n in range(6)))
    ready = ending(chat)
    assert ready["run_detail"] == "calls_refused"
    assert "calling a tool that doesn't exist" in str(ready["text"])
    assert "press" not in str(ready["text"])
