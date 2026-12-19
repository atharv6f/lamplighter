"""Where two runs first differ, call by call, from what each saved."""

from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.run_compare import CallSaved, calls_saved, first_difference
from lamplighter.ports import Event, ToolCallPart
from tests.link.made_events import Log

READ = ToolCallPart(id="c1", name="read_file", arguments={"path": "notes.md"})


def asked(log: Log, called: str = "made-up-a") -> Event:
    payload = {
        "model_name": "main",
        "model": called,
        "provider": "made-up-provider",
        "built_under": "u" * 64,
        "size_bytes": 900,
    }
    return log.in_run(MODEL_REQUEST, payload)


CALL = CallSaved("made-up-model", "u" * 64, 900, ())


def test_each_call_holds_its_request_and_the_tool_calls_of_its_reply() -> None:
    log = Log()
    events = [
        log.run(),
        asked(log),
        # A call whose reply was not saved, as when it failed, and the one
        # asked after it.
        asked(log),
        log.replied(READ),
        log.in_run(COMPACTION_REQUEST, {"model_name": "made-up-small"}),
        log.in_run(COMPACTION, {}),
        asked(log),
    ]
    found = calls_saved(
        events,
        "run-1",
    )
    # A model is named by its provider and the model asked, or for a
    # request saved before those were, by its settings entry.
    assert [call.model for call in found] == [
        "made-up-provider/made-up-a",
        "made-up-provider/made-up-a",
        "made-up-small",
        "made-up-provider/made-up-a",
    ]
    assert found[0].calls == ()
    assert found[1].calls == (("read_file", '{"path": "notes.md"}'),)
    # A summary asks for no tool, and a call cut off before its reply
    # saved none.
    assert found[2].calls == found[3].calls == ()


def test_another_run_s_calls_are_not_counted() -> None:
    log = Log()
    events = [log.run(), asked(log), log.replied(), log.run("run-2")]
    assert (
        calls_saved(
            events,
            "run-2",
        )
        == ()
    )
    assert (
        len(
            calls_saved(
                events,
                "run-1",
            )
        )
        == 1
    )


def test_the_same_calls_differ_nowhere() -> None:
    assert first_difference((CALL, CALL), (CALL, CALL)) is None


def test_the_model_is_named_first() -> None:
    other = CallSaved("made-up-other", "v" * 64, 1, ())
    found = first_difference((CALL, CALL), (CALL, other))
    assert found is not None
    assert found.call == 2
    # Its name is not in the line: your settings wrote it, not the harness.
    assert found.line == "At model call 2, the runs asked different models."


def test_a_request_built_under_other_texts_is_named_before_its_size() -> None:
    other = CallSaved("made-up-model", "v" * 64, 1, ())
    found = first_difference((CALL,), (other,))
    assert found is not None and "built under different texts" in found.line


def test_a_size_is_named_with_both_sizes() -> None:
    other = CallSaved("made-up-model", "u" * 64, 950, ())
    found = first_difference((CALL,), (other,))
    assert found is not None
    assert found.line.endswith("900 bytes against 950.")


def test_a_reply_that_asks_for_other_tools_names_them() -> None:
    reading = CallSaved("made-up-model", "u" * 64, 900, (("read_file", "{}"),))
    found = first_difference((reading,), (CALL,))
    assert found is not None
    # The tool's name is not in the line: the model wrote it.
    assert found.line == (
        "At model call 1, the first reply asked for 1 tool call and the second"
        " for 0 tool calls."
    )


def test_the_same_tool_with_other_input_differs() -> None:
    one = CallSaved("made-up-model", "u" * 64, 900, (("read_file", '{"a": 1}'),))
    two = CallSaved("made-up-model", "u" * 64, 900, (("read_file", '{"a": 2}'),))
    found = first_difference((one,), (two,))
    assert found is not None and found.call == 1
    assert found.line.endswith("different tool calls, or other input.")


def test_the_same_entry_pointed_at_another_model_differs() -> None:
    log = Log()
    events = [log.run(), asked(log), log.replied(), log.run("run-2")]
    events += [log.in_run(MODEL_REQUEST, {**asked(log, "made-up-b").payload}, "run-2")]
    found = first_difference(calls_saved(events, "run-1"), calls_saved(events, "run-2"))
    assert found is not None and found.call == 1


def test_input_that_did_not_parse_is_compared_as_received() -> None:
    log = Log()
    one = ToolCallPart(id="c1", name="shell", arguments=None, raw_arguments='{"c": "ls')
    two = ToolCallPart(id="c1", name="shell", arguments=None, raw_arguments='{"c": "rm')
    events = [log.run(), asked(log), log.replied(one), log.run("run-2")]
    events += [
        log.in_run(MODEL_REQUEST, {**asked(log).payload}, "run-2"),
        log.in_run(MODEL_RESPONSE, {**log.replied(two).payload}, "run-2"),
    ]
    found = first_difference(calls_saved(events, "run-1"), calls_saved(events, "run-2"))
    assert found is not None and found.call == 1


def test_a_run_that_made_fewer_calls_differs_at_the_call_after_its_last() -> None:
    found = first_difference((CALL, CALL, CALL), (CALL,))
    assert found is not None
    assert found.call == 2
    assert found.line == (
        "The first run made 3 model calls and the second 1 model call."
    )
