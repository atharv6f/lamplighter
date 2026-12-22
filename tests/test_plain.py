from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

import pytest

from lamplighter.ports import (
    Approval,
    JsonValue,
    Message,
    ModelRequest,
    MoveRow,
    RevertedMove,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    Usage,
    from_plain,
    from_stored,
    to_plain,
)
from lamplighter.ports import plain as plain_module
from tests.model_samples import REQUEST, TEXT, TOOL_CALL, TOOL_RESULT, USAGE

type _Colour = Literal["red", "green"]
type _Shape = Literal["round"]
type _Word = _Colour | _Shape | Literal["none"]


@dataclass(frozen=True, slots=True)
class _Words:
    word: _Word | None
    words: tuple[_Word, ...]


def _plain_object(record: object) -> dict[str, JsonValue]:
    plain = to_plain(record)
    assert isinstance(plain, dict)
    return plain


def test_lists_come_back_as_tuples() -> None:
    again = from_plain(ModelRequest, to_plain(REQUEST))
    assert isinstance(again.system, tuple)
    assert isinstance(again.messages[1].parts, tuple)


def test_a_part_is_rebuilt_as_the_record_its_kind_names() -> None:
    plain = to_plain(Message(role="assistant", parts=(TEXT, TOOL_CALL)))
    again = from_plain(Message, plain)
    assert [type(part) for part in again.parts] == [TextPart, ToolCallPart]


def test_an_unknown_kind_is_rejected() -> None:
    plain = _plain_object(Message(role="assistant", parts=(TEXT,)))
    plain["parts"] = [{"kind": "picture", "text": "x"}]
    with pytest.raises(ValueError, match="picture"):
        from_plain(Message, plain)


def test_a_union_of_records_with_no_kind_is_told_apart_by_its_fixed_word() -> None:
    # A move's body is told apart by its stage, the field each fixes.
    body = RevertedMove(
        stage="reverted",
        candidate=None,
        approved_by=Approval(kind="you", rule=None),
        to="a" * 64,
        leaves="b" * 64,
    )
    row = MoveRow(
        kind="move",
        row_id="row-1",
        at="2026-11-29T10:00:00.000Z",
        by="you",
        code_revision="unknown",
        body=body,
    )
    assert from_plain(MoveRow, to_plain(row)) == row
    plain = _plain_object(row)
    plain["body"] = {**_plain_object(body), "stage": "paused"}
    with pytest.raises(ValueError, match="stage 'paused'"):
        from_plain(MoveRow, plain)


def test_a_value_outside_a_closed_list_is_rejected() -> None:
    plain = _plain_object(Message(role="user", parts=(TEXT,)))
    plain["role"] = "narrator"
    with pytest.raises(ValueError, match="narrator"):
        from_plain(Message, plain)


def test_a_missing_field_is_rejected() -> None:
    plain = _plain_object(USAGE)
    del plain["output"]
    with pytest.raises(ValueError, match="Usage"):
        from_plain(Usage, plain)


def test_an_extra_field_is_rejected() -> None:
    plain = _plain_object(USAGE)
    plain["cost"] = 3
    with pytest.raises(ValueError, match="Usage"):
        from_plain(Usage, plain)


@pytest.mark.parametrize("wrong", ["500", 5.0, True, [500]])
def test_a_value_of_the_wrong_type_is_rejected(wrong: JsonValue) -> None:
    plain = _plain_object(USAGE)
    plain["input_uncached"] = wrong
    with pytest.raises(ValueError, match="expected int"):
        from_plain(Usage, plain)


def test_an_empty_count_stays_empty_and_does_not_become_zero() -> None:
    usage = Usage(input_uncached=None, cache_read=0, cache_write=None, output=None)
    again = from_plain(Usage, to_plain(usage))
    assert again.input_uncached is None
    assert again.cache_read == 0


def test_a_saved_record_with_a_field_this_code_does_not_know_still_reads() -> None:
    plain = _plain_object(USAGE)
    plain["added_by_newer_code"] = 3
    assert from_stored(Usage, plain) == USAGE


def test_a_saved_record_missing_a_field_with_a_default_takes_the_default() -> None:
    plain = _plain_object(TOOL_RESULT)
    del plain["kind"]
    assert from_stored(ToolResultPart, plain) == TOOL_RESULT


def test_a_saved_record_missing_a_field_with_no_default_does_not_fit() -> None:
    plain = _plain_object(TOOL_RESULT)
    del plain["call_id"]
    with pytest.raises(ValueError, match="call_id"):
        from_stored(ToolResultPart, plain)


def test_records_inside_a_saved_record_are_read_by_the_same_rules() -> None:
    plain = _plain_object(Message(role="assistant", parts=(TEXT, TOOL_CALL)))
    parts = plain["parts"]
    assert isinstance(parts, list)
    for part in parts:
        assert isinstance(part, dict)
        part["added_by_newer_code"] = True
    again = from_stored(Message, plain)
    assert again.parts == (TEXT, TOOL_CALL)


def test_a_saved_value_of_the_wrong_type_does_not_fit() -> None:
    plain = _plain_object(USAGE)
    plain["output"] = "40"
    with pytest.raises(ValueError, match="expected int"):
        from_stored(Usage, plain)


@pytest.mark.parametrize("word", ["red", "round", "none", None])
def test_a_union_of_sets_of_words_reads_each_of_its_words(word: _Word | None) -> None:
    record = _Words(word=word, words=("green", "round"))
    assert from_plain(_Words, to_plain(record)) == record


def test_a_word_of_no_set_in_the_union_is_rejected() -> None:
    with pytest.raises(ValueError, match="square"):
        from_plain(_Words, {"word": "square", "words": []})


@pytest.fixture
def types_worked_out(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    """Count each record type whose field types are worked out from its annotations."""
    asked: list[Any] = []
    real = plain_module.get_type_hints

    def counted(record_type: Any) -> dict[str, Any]:
        asked.append(record_type)
        return real(record_type)

    monkeypatch.setattr(plain_module, "get_type_hints", counted)
    plain_module._field_types.cache_clear()  # pyright: ignore[reportPrivateUsage]
    plain_module._tag.cache_clear()  # pyright: ignore[reportPrivateUsage]
    yield asked
    # The next test works the types out again with the real function.
    plain_module._field_types.cache_clear()  # pyright: ignore[reportPrivateUsage]
    plain_module._tag.cache_clear()  # pyright: ignore[reportPrivateUsage]


def test_the_field_telling_a_union_apart_is_found_once(
    monkeypatch: pytest.MonkeyPatch, types_worked_out: list[Any]
) -> None:
    looked_at: list[Any] = []
    real = plain_module._one_word  # pyright: ignore[reportPrivateUsage]

    def counted(hint: Any) -> object | None:
        looked_at.append(hint)
        return real(hint)

    monkeypatch.setattr(plain_module, "_one_word", counted)
    plain = to_plain(Message(role="assistant", parts=(TEXT, TOOL_CALL)))
    from_plain(Message, plain)
    looked = len(looked_at)
    from_plain(Message, plain)
    from_stored(Message, plain)
    assert looked > 0
    assert len(looked_at) == looked


def test_each_record_type_is_worked_out_once_however_many_records_are_read(
    types_worked_out: list[Any],
) -> None:
    # A long session's events are read record by record, and working the
    # types out at each record made its first reading several times slower.
    plain = to_plain(Message(role="assistant", parts=(TEXT, TOOL_CALL)))
    from_plain(Message, plain)
    worked_out = len(types_worked_out)
    for _ in range(3):
        from_plain(Message, plain)
        from_stored(Message, plain)
    assert len(types_worked_out) == worked_out
    # The message, and each kind of part its union could hold, once each.
    assert Message in types_worked_out
    assert TextPart in types_worked_out
    assert len(types_worked_out) == len(set(types_worked_out))
