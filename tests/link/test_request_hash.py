"""The hash of an act's arguments: the same act gives one hash, another act another."""

from typing import get_type_hints

from lamplighter.core.link.request_hash import request_hash
from lamplighter.ports import owner_records, owner_wire
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import (
    Confirm,
    PresenceProof,
    QuestionAnswerParams,
    SessionSetModeParams,
)


def _set_mode(**changes: JsonValue) -> dict[str, JsonValue]:
    return {"session": "s-1", "mode": "ask", "request_id": "r-1", **changes}


def test_the_request_id_and_the_confirmation_are_left_out() -> None:
    first = request_hash("session.set_mode", _set_mode())
    confirmed = request_hash(
        "session.set_mode",
        _set_mode(request_id="r-2", confirm={"challenge": "ch-1"}),
    )
    assert first == confirmed


def test_another_value_or_another_call_is_another_hash() -> None:
    first = request_hash("session.set_mode", _set_mode())
    assert first != request_hash("session.set_mode", _set_mode(mode="auto"))
    assert first != request_hash("session.rename", _set_mode())


def test_a_repeated_answer_is_compared_without_its_proof() -> None:
    # A yes that got no answer can be sent again without its old proof.
    with_proof = QuestionAnswerParams(
        question="q-1",
        answer="yes",
        shown="h-1",
        proof=PresenceProof(by="touch_id"),
        request_id="r-1",
    )
    without = QuestionAnswerParams(
        question="q-1", answer="yes", shown="h-1", request_id="r-1"
    )
    assert request_hash("question.answer", owner_wire.to_wire(with_proof)) == (
        request_hash("question.answer", owner_wire.to_wire(without))
    )


def test_the_record_s_wire_form_says_one_thing_one_way() -> None:
    # A field left out and the same field sent as its default read into
    # one record, whose wire form gives one hash.
    left_out = owner_wire.read_request(SessionSetModeParams, _set_mode())
    sent = owner_wire.read_request(SessionSetModeParams, _set_mode(confirm=None))
    assert isinstance(left_out, SessionSetModeParams)
    assert isinstance(sent, SessionSetModeParams)
    assert request_hash("session.set_mode", owner_wire.to_wire(left_out)) == (
        request_hash("session.set_mode", owner_wire.to_wire(sent))
    )
    confirmed = SessionSetModeParams(
        session="s-1", mode="ask", request_id="r-9", confirm=Confirm(challenge="c")
    )
    assert request_hash("session.set_mode", owner_wire.to_wire(confirmed)) == (
        request_hash("session.set_mode", owner_wire.to_wire(left_out))
    )


def test_the_order_the_fields_came_in_does_not_matter() -> None:
    forward = request_hash("session.set_mode", {"session": "s-1", "mode": "ask"})
    backward = request_hash("session.set_mode", {"mode": "ask", "session": "s-1"})
    assert forward == backward


def test_only_a_question_s_answer_has_a_proof_of_its_own() -> None:
    # The hash leaves a top-level `proof` out by its name. A new act with a
    # field of that name must be looked at before it joins this rule.
    with_proof = [
        row.name
        for row in owner_records.CALLS.values()
        if row.kind == "act" and "proof" in _field_names(row.params)
    ]
    assert with_proof == ["question.answer"]


def _field_names(record: type[object]) -> set[str]:
    return set(get_type_hints(record))
