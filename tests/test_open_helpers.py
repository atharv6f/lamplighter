"""The helpers a session has at work, read from its own log."""

from lamplighter.core import open_helpers
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.ports import Event
from lamplighter.ports.json_value import JsonObject, JsonValue

SESSION = "sess-chat"


def _event(seq: int, kind: str, payload: JsonObject, run_id: str) -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=f"e-{seq}",
        type=kind,
        v=1,
        payload=payload,
        at="2026-12-01T09:00:00.000Z",
        run_id=run_id,
        step=None,
        duration_ms=None,
        cause=None,
    )


def _intent(seq: int, call_id: str, child: str | None, run_id: str = "run-1") -> Event:
    payload: dict[str, JsonValue] = {"call_id": call_id}
    if child is not None:
        payload["sub_run"] = {"child": child, "kind": "explorer"}
    return _event(seq, TOOL_INTENT, payload, run_id)


def _result(seq: int, call_id: str, run_id: str = "run-1") -> Event:
    return _event(seq, TOOL_RESULT, {"call_id": call_id, "text": "Done."}, run_id)


def test_a_helper_is_at_work_until_its_call_has_a_result() -> None:
    started = [_intent(1, "c-1", "child-a"), _intent(2, "c-2", "child-b")]
    assert open_helpers(started) == ("child-a", "child-b")
    assert open_helpers([*started, _result(3, "c-1")]) == ("child-b",)


def test_a_call_that_starts_no_helper_is_not_one() -> None:
    assert open_helpers([_intent(1, "c-1", None)]) == ()


def test_a_call_is_known_by_its_run_as_well_as_its_id() -> None:
    # A model may give a call in a later run the id of an earlier one.
    events = [
        _intent(1, "c-1", "child-a", "run-1"),
        _intent(2, "c-1", "child-b", "run-2"),
        _result(3, "c-1", "run-1"),
    ]
    assert open_helpers(events) == ("child-b",)
