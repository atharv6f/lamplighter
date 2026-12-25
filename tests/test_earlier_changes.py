"""What a repair is told of the changes the attempts before it made."""

from lamplighter.core.earlier_changes import (
    MOST_ARGUMENT_CHARS,
    MOST_TOLD,
    changes_told,
)
from lamplighter.core.harness_texts import MAY_HAVE_HAPPENED
from lamplighter.ports import ToolCallPart
from tests.run_history import History, call


def drafted(subject: str, call_id: str = "call_a") -> ToolCallPart:
    return call(call_id, "made_up_draft", subject=subject)


def changed(history: History, made: ToolCallPart, harness: str | None = None) -> None:
    history.intent(made, "write")
    history.result(made, harness=harness)


def test_a_change_is_told_as_its_tool_and_what_it_was_asked_with() -> None:
    history = History().start()
    made = drafted("Café menu")
    history.step_with(made)
    changed(history, made)
    assert changes_told(history.events) == ['- made_up_draft {"subject": "Café menu"}']


def test_a_read_and_a_change_that_did_not_happen_are_left_out() -> None:
    history = History().start()
    looked, refused, never_ran = (
        call("call_a", "made_up_search", words="menu"),
        drafted("Refused", "call_b"),
        drafted("Never started", "call_c"),
    )
    history.step_with(looked, refused, never_ran)
    history.intent(looked, "read")
    history.result(looked)
    changed(history, refused, harness="failed")
    # A call the policy refused has a result and no intent.
    history.result(never_ran)
    assert changes_told(history.events) == []


def test_a_change_whose_outcome_is_not_known_says_so() -> None:
    history = History().start()
    made = drafted("Menu")
    history.step_with(made)
    changed(history, made, harness="interrupted")
    assert changes_told(history.events) == [
        f'- made_up_draft {{"subject": "Menu"}} {MAY_HAVE_HAPPENED}'
    ]


def test_calls_that_share_an_id_are_each_told_with_their_own_arguments() -> None:
    history = History().start()
    # Twice in one reply, and once more in the next, as a local server may.
    first, second, third = drafted("One"), drafted("Two"), drafted("Three")
    history.step_with(first, second)
    changed(history, first)
    changed(history, second)
    history.step_with(third)
    changed(history, third)
    looked = call("call_a", "made_up_search", words="menu")
    history.step_with(looked)
    history.intent(looked, "read")
    history.result(looked)
    assert changes_told(history.events) == [
        '- made_up_draft {"subject": "One"}',
        '- made_up_draft {"subject": "Two"}',
        '- made_up_draft {"subject": "Three"}',
    ]


def test_long_arguments_are_cut_and_old_changes_are_only_counted() -> None:
    history = History().start()
    subjects = [str(place) for place in range(MOST_TOLD + 1)]
    for subject in (*subjects, "x" * 1_000):
        made = drafted(subject)
        history.step_with(made)
        changed(history, made)
    first, second, *_, last = changes_told(history.events)
    assert first == "- 2 older changes, not listed"
    assert second == '- made_up_draft {"subject": "2"}'
    assert last.endswith("x...")
    assert len(last) == len("- made_up_draft ") + MOST_ARGUMENT_CHARS + len("...")
