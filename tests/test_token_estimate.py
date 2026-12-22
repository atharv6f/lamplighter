"""The estimate of a request's tokens: each case by hand, and its anchor."""

from typing import Any

import pytest

from lamplighter.core.token_estimate import (
    Anchor,
    Rate,
    estimate,
    find_anchor,
    fixed_rate,
    front_bytes,
    messages_bytes,
    tokens_at,
)
from lamplighter.ports import (
    BlobHandle,
    Event,
    ImagePart,
    Message,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
)
from tests.run_history import History

FIXED = fixed_rate(2)


@pytest.mark.parametrize(
    ("rate", "size", "tokens"),
    [(FIXED, 0, 0), (FIXED, 4, 2), (FIXED, 5, 3), (Rate(3, 10), 11, 4)],
)
def test_a_count_is_rounded_up_only_at_its_end(
    rate: Rate, size: int, tokens: int
) -> None:
    assert tokens_at(rate, size) == tokens


@pytest.mark.parametrize(
    ("size", "anchor", "tokens"),
    [
        # No anchor: 1,001 bytes at 2 bytes a token.
        (1_001, None, 501),
        # A sparse session, 0.3 tokens a byte: the 2,000 new bytes are at the
        # fixed rate, which gives more, 1,000.
        (12_000, Anchor(10_000, 3_000), 4_000),
        # A dense session, 0.8 tokens a byte: the new bytes at its own rate,
        # 1,600.
        (12_000, Anchor(10_000, 8_000), 9_600),
        # The same size as the anchor is the anchor's count.
        (10_000, Anchor(10_000, 3_000), 3_000),
        # Not extended, in a dense session: 5,000 bytes at 0.8 a byte is
        # 4,000, and a tenth more.
        (5_000, Anchor(10_000, 8_000, extended=False), 4_400),
        # Not extended, in a sparse session: 5,000 at 0.3 and a tenth more is
        # 1,650, so the fixed rate, which gives more, 2,500.
        (5_000, Anchor(10_000, 3_000, extended=False), 2_500),
        # Not extended and larger than the anchor: the anchor's count does
        # not stand for any of its bytes.
        (12_000, Anchor(10_000, 8_000, extended=False), 10_560),
        # Extended but smaller, as when the pinned part shrinks: as if not
        # extended.
        (5_000, Anchor(10_000, 8_000), 4_400),
        # 7 bytes at 0.8 a byte and a tenth more is 6.16, rounded up.
        (7, Anchor(10, 8, extended=False), 7),
    ],
)
def test_each_case_of_the_estimate(
    size: int, anchor: Anchor | None, tokens: int
) -> None:
    assert estimate(size, anchor, FIXED) == tokens


def test_numbers_past_what_a_float_holds_stay_exact() -> None:
    # Worked with floats, (n * t * 11) / (b * 10) rounds to one less.
    n, b, t = 2**53 + 1, 2**53 + 3, 2**53 + 5
    assert estimate(n, Anchor(b, t), FIXED) == 9_907_919_180_215_095


def test_the_size_of_a_front_counts_every_tool_field_and_every_text() -> None:
    tool = ToolSpec("ab", "cde", {"type": "object"})
    # 2 + 3 + the 17 bytes of {"type":"object"}, and 4 + 2 bytes of "é" twice.
    assert front_bytes((tool,), ("four", "éé")) == 2 + 3 + 17 + 4 + 4


def test_the_size_of_messages_counts_each_kind_of_part() -> None:
    messages = (
        Message("user", (TextPart("héllo"),)),
        Message(
            "assistant",
            (
                ReasoningPart(text="hm", made_by="anthropic", opaque={"s": 1}),
                ToolCallPart(id="c1", name="wait", arguments={"seconds": 1}),
                ToolCallPart(
                    id="c2",
                    name="wait",
                    arguments=None,
                    raw_arguments='{"sec',
                    parse_error="not JSON",
                ),
            ),
        ),
        Message("user", (ToolResultPart(call_id="c1", text="ok", is_error=False),)),
    )
    text = 6
    reasoning = 2 + len('{"s":1}')
    parsed = 2 + 4 + len('{"seconds":1}')
    unparsed = 2 + 4 + 5
    result = 2 + 2
    assert messages_bytes(messages) == text + reasoning + parsed + unparsed + result


def test_an_image_counts_as_its_squares_at_the_settings_rate() -> None:
    handle = BlobHandle("0" * 64, 900_000, "image/png")
    # 81 squares across and 59 down, two bytes for each one's token.
    image = Message("user", (ImagePart(handle, 2241, 1652),))
    assert messages_bytes((image,)) == 81 * 59 * 2
    assert estimate(messages_bytes((image,)), None, fixed_rate(2)) == 81 * 59


def asked(history: History, model: str, size: Any) -> Event:
    history.step = (history.step or 0) + 1
    payload = {"deadline_ms": 1, "model_name": model, "size_bytes": size}
    return history.add("model_request", payload)


def answered(history: History, request: Event, **usage: int | None) -> None:
    counts: dict[str, int | None] = {
        "input_uncached": 10,
        "cache_read": 20,
        "cache_write": 30,
        "output": 5,
    }
    counts.update(usage)
    history.add("model_response", {"usage": counts}, cause=request.event_id)


def test_the_newest_counted_request_of_the_model_is_the_anchor() -> None:
    history = History().start()
    answered(history, asked(history, "made-up", 1_000))
    answered(history, asked(history, "made-up", 2_000), cache_read=900)
    # The output count is not needed, since the reply is not sent back word
    # for word.
    assert find_anchor(history.events, "made-up", 0) == Anchor(2_000, 940)
    answered(history, asked(history, "made-up", 3_000), output=None)
    assert find_anchor(history.events, "made-up", 0) == Anchor(3_000, 60)


def test_another_models_request_is_passed_over() -> None:
    history = History().start()
    answered(history, asked(history, "made-up", 1_000))
    answered(history, asked(history, "other", 2_000))
    assert find_anchor(history.events, "made-up", 0) == Anchor(1_000, 60)
    assert find_anchor(history.events, "missing", 0) is None


@pytest.mark.parametrize("missing", ["input_uncached", "cache_read", "cache_write"])
def test_a_reply_with_an_input_count_missing_gives_no_anchor(missing: str) -> None:
    history = History().start()
    answered(history, asked(history, "made-up", 1_000))
    answered(history, asked(history, "made-up", 2_000), **{missing: None})
    assert find_anchor(history.events, "made-up", 0) == Anchor(1_000, 60)


@pytest.mark.parametrize("size", [None, 0, "1000", 1_000.0, True])
def test_a_request_with_no_whole_size_is_passed_over(size: Any) -> None:
    history = History().start()
    answered(history, asked(history, "made-up", size))
    assert find_anchor(history.events, "made-up", 0) is None


def test_a_reply_that_names_no_request_is_passed_over() -> None:
    history = History().start()
    asked(history, "made-up", 1_000)
    history.add(
        "model_response",
        {
            "usage": {
                "input_uncached": 1,
                "cache_read": 0,
                "cache_write": 0,
                "output": 0,
            }
        },
    )
    assert find_anchor(history.events, "made-up", 0) is None


def summary_asked(history: History, size: int) -> Event:
    history.step = (history.step or 0) + 1
    payload = {"cut": 1, "deadline_ms": 1, "model_name": "made-up", "size_bytes": size}
    return history.add("compaction_request", payload)


def summed_up(history: History, request: Event) -> None:
    counts = {"input_uncached": 50, "cache_read": 0, "cache_write": 0, "output": 5}
    payload = {"usage": counts, "cut": 1}
    history.add("compaction", payload, cause=request.event_id)


def test_a_request_saved_before_the_newest_reduction_gives_only_the_rate() -> None:
    history = History().start()
    answered(history, asked(history, "made-up", 1_000))
    reduced = history.trimmed(1)
    assert find_anchor(history.events, "made-up", reduced.seq) == Anchor(
        1_000, 60, extended=False
    )
    answered(history, asked(history, "made-up", 800))
    assert find_anchor(history.events, "made-up", reduced.seq) == Anchor(800, 60)


def test_a_summary_request_gives_only_the_rate_and_never_hides_an_extended_one() -> (
    None
):
    history = History().start()
    answered(history, asked(history, "made-up", 1_000))
    summed_up(history, summary_asked(history, 400))
    # Newer than the step's request, but no step's request holds it.
    assert find_anchor(history.events, "made-up", 0) == Anchor(1_000, 60)
    reduced = history.trimmed(1)
    assert find_anchor(history.events, "made-up", reduced.seq) == Anchor(
        400, 50, extended=False
    )


def test_a_summary_being_estimated_reads_the_newest_count_as_a_rate() -> None:
    history = History().start()
    summed_up(history, summary_asked(history, 400))
    answered(history, asked(history, "made-up", 1_000))
    assert find_anchor(history.events, "made-up", None) == Anchor(
        1_000, 60, extended=False
    )


def test_a_summary_request_after_the_newest_reduction_gives_only_the_rate() -> None:
    # As when the summary failed, so no compaction is in force.
    history = History().start()
    reduced = history.trimmed(1)
    summed_up(history, summary_asked(history, 400))
    assert find_anchor(history.events, "made-up", reduced.seq) == Anchor(
        400, 50, extended=False
    )
