"""Owner link records to JSON and back: strict reader, lenient reader, round trip."""

import dataclasses
import json
import types
from typing import (
    Any,
    TypeAliasType,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

import pytest

from lamplighter.ports import owner_records as r
from lamplighter.ports import owner_wire
from tests.owner_link.samples import sample_record

Unfit = owner_wire.Unfit
UnknownCase = owner_wire.UnknownCase
read_request = owner_wire.read_request
read_result = owner_wire.read_result
to_wire = owner_wire.to_wire


def every_record() -> list[type]:
    """Give every record of the contract: its own, and each call's and message's."""
    rows = {r.Tagged, r.CallRow, r.CapabilityRow, r.ReasonRow}
    named = [value for value in vars(r).values() if dataclasses.is_dataclass(value)]
    return [kind for kind in named if isinstance(kind, type) and kind not in rows]


@pytest.mark.parametrize("record", every_record(), ids=lambda kind: kind.__name__)
def test_every_record_comes_back_the_same_from_plain_json(record: type) -> None:
    made = sample_record(record)
    wire = json.loads(json.dumps(to_wire(made)))

    assert read_request(record, wire) == made
    assert read_result(record, wire) == made


def test_a_field_named_with_a_python_word_keeps_its_own_name_on_the_wire() -> None:
    params = r.JobRunsParams(job="j1", from_="2026-01-02T03:04:05Z")

    wire = to_wire(params)

    assert wire["from"] == "2026-01-02T03:04:05Z"
    assert "from_" not in wire
    assert read_request(r.JobRunsParams, wire) == params


MODE_ASK = {"session": "s1", "mode": "ask", "request_id": "q1"}


def test_strict_takes_a_request_that_fits() -> None:
    read = read_request(r.SessionSetModeParams, MODE_ASK)

    assert read == r.SessionSetModeParams(session="s1", mode="ask", request_id="q1")


def test_strict_refuses_a_field_the_record_lacks_and_names_it() -> None:
    read = read_request(r.SessionSetModeParams, {**MODE_ASK, "mood": "calm"})

    assert read == Unfit("mood", "is not a field here")


def test_strict_refuses_a_value_the_list_lacks_and_names_the_field() -> None:
    read = read_request(r.SessionSetModeParams, {**MODE_ASK, "mode": "yolo"})

    assert isinstance(read, Unfit)
    assert read.where == "mode"


def test_strict_refuses_a_case_the_union_lacks_and_names_the_tag() -> None:
    answer = {"question": "a1", "answer": "yes", "shown": "h1", "request_id": "q1"}

    read = read_request(r.QuestionAnswerParams, {**answer, "proof": {"kind": "smile"}})

    assert read == Unfit(
        "proof.kind", "'smile' is not one of ('presence', 'signature', 'code')"
    )


def test_strict_refuses_a_missing_field_that_is_needed() -> None:
    read = read_request(r.SessionSetModeParams, {"session": "s1", "request_id": "q1"})

    assert read == Unfit("mode", "is needed and missing")


def test_strict_refuses_true_where_a_number_is_needed() -> None:
    read = read_request(r.LinkLimits, {"frame_bytes": True, "page": 1, "text_chars": 1})

    assert read == Unfit("frame_bytes", "expected int, got bool")


def test_an_optional_field_may_be_left_out_or_null() -> None:
    left_out = read_request(
        r.SessionRenameParams, {"session": "s1", "request_id": "q1"}
    )
    null = read_request(
        r.SessionRenameParams, {"session": "s1", "name": None, "request_id": "q1"}
    )

    assert left_out == null == r.SessionRenameParams(session="s1", request_id="q1")


def test_lenient_ignores_a_field_a_newer_service_added() -> None:
    limits = {"frame_bytes": 9, "page": 2, "text_chars": 3, "made_up_later": 1}

    assert read_result(r.LinkLimits, limits) == r.LinkLimits(
        frame_bytes=9, page=2, text_chars=3
    )


def test_a_question_from_a_service_older_than_its_label_is_still_read() -> None:
    # A newer client meets an older service, which sent no label: the
    # client shows the tool instead, and must not fail on the question.
    question = to_wire(sample_record(r.Question))
    del question["label"]

    read = read_result(r.Question, question)

    assert isinstance(read, r.Question)
    assert read.label is None


def test_lenient_keeps_a_value_it_does_not_know_as_its_text() -> None:
    hello = to_wire(sample_record(r.LinkHelloReturns))

    read = read_result(r.LinkHelloReturns, {**hello, "role": "made_up_role"})

    assert isinstance(read, r.LinkHelloReturns)
    assert read.role == "made_up_role"


def test_lenient_skips_a_case_it_does_not_know_from_its_list() -> None:
    timeline = to_wire(sample_record(r.SessionTimelineReturns))
    known = timeline["items"]
    assert isinstance(known, list)
    unknown = {"kind": "made_up_item", "id": "i9"}

    read = read_result(
        r.SessionTimelineReturns, {**timeline, "items": [unknown, *known]}
    )

    assert isinstance(read, r.SessionTimelineReturns)
    assert len(read.items) == len(known)


def test_lenient_still_needs_the_fields_a_record_cannot_do_without() -> None:
    read = read_result(r.LinkLimits, {"page": 2, "text_chars": 3})

    assert read == Unfit("frame_bytes", "is needed and missing")


def test_a_message_of_a_case_it_does_not_know_is_skipped_whole() -> None:
    signal = {"signal": {"kind": "made_up_signal", "made_up_field": 1}}

    read = read_result(r.WatchSignalParams, signal)

    assert read == UnknownCase("signal.kind", "made_up_signal")


def test_a_change_whose_item_is_a_case_it_does_not_know_is_left_out_whole() -> None:
    known = r.SessionChange(session=sample_record(r.Session))
    unknown = {"kind": "item", "session": "s1", "item": {"kind": "made_up_item"}}
    message = {
        "pos": 3,
        "at": "2026-01-02T03:04:05Z",
        "changes": [unknown, to_wire(known)],
    }

    read = read_result(r.WatchChangesParams, message)

    assert isinstance(read, r.WatchChangesParams)
    assert read.changes == (known,)


def test_a_tag_that_is_not_text_is_unfit_for_the_lenient_reader() -> None:
    read = read_result(r.WatchSignalParams, {"signal": {"kind": 4}})

    assert read == Unfit("signal.kind", "expected str, got int")


def test_strict_refuses_a_field_the_record_lacks_deep_inside_and_names_where() -> None:
    proof = {"kind": "presence", "by": "touch_id", "made_up": 1}

    read = read_request(r.Confirm, {"challenge": "c1", "proof": proof})

    assert read == Unfit("proof.made_up", "is not a field here")


def holds(hint: Any, union: str) -> bool:
    """Say whether a field's type is the union, maybe optional or in a list."""
    while get_origin(hint) in (Union, types.UnionType, tuple):
        hint = get_args(hint)[0]
    return isinstance(hint, TypeAliasType) and hint.__name__ == union


def holders() -> list[tuple[type, str, type]]:
    """Give, for each case of each union, a record with a field that holds the union."""
    found: list[tuple[type, str, type]] = []
    for name, tagged in r.UNIONS.items():
        holder, field = next(
            (kind, f.name)
            for kind in every_record()
            for f in dataclasses.fields(kind)
            if holds(get_type_hints(kind)[f.name], name)
        )
        found += [(holder, field, case) for case in tagged.cases.values()]
    return found


@pytest.mark.parametrize(
    ("holder", "field", "case"),
    holders(),
    ids=lambda part: getattr(part, "__name__", part),
)
def test_every_case_of_every_union_comes_back_as_its_own_record(
    holder: type, field: str, case: type
) -> None:
    made = sample_record(case)
    hint = get_type_hints(holder)[field]
    # A list may be optional, and is then one part of the field's type.
    in_list = any(get_origin(part) is tuple for part in (hint, *get_args(hint)))
    held = sample_record(holder, **{field: (made,) if in_list else made})
    wire = json.loads(json.dumps(to_wire(held)))

    assert read_request(holder, wire) == held
    assert read_result(holder, wire) == held


def test_a_fraction_takes_a_whole_number_and_a_whole_number_takes_no_fraction() -> None:
    row = {"measure": "made-up", "tried": 3, "in_use": 2.5, "unit": "s"}

    taken = read_request(r.ComparisonRow, row)
    refused = read_request(
        r.LinkLimits, {"frame_bytes": 1.5, "page": 1, "text_chars": 1}
    )

    whole = read_request(r.LinkLimits, {"frame_bytes": 9, "page": 1, "text_chars": 1})

    assert isinstance(taken, r.ComparisonRow)
    assert type(taken.tried) is float
    assert isinstance(whole, r.LinkLimits)
    assert type(whole.frame_bytes) is int
    assert refused == Unfit("frame_bytes", "expected int, got float")
