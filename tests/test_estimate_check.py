"""The estimate check's rule and the requests it rebuilds, with made-up data."""

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from lamplighter.app.config import load_config
from lamplighter.core.context_build import Built, build_request
from lamplighter.core.prompt_front import Front
from lamplighter.ports import (
    Failure,
    FailureKind,
    Message,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
)
from scripts.estimate_check import (
    Pair,
    Rejected,
    counted,
    shape,
    step_requests,
    verdict,
)
from tests.run_history import SPEC, History, call

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
FRONT = Front(
    (ToolSpec("wait", "Wait a while.", {"type": "object"}),), ("Made-up help.",)
)
MODEL = SPEC.models[0]


def pairs(safe: int, under: int, by: int = 1) -> list[Pair]:
    return [Pair(100, 90)] * safe + [Pair(100, 100 + by)] * under


@pytest.mark.parametrize(
    ("given", "passed"),
    [
        (pairs(196, 4), True),
        (pairs(195, 5), False),
        (pairs(200, 0), True),
        (pairs(199, 1, by=2_000), True),
        (pairs(199, 1, by=2_001), False),
        ([], False),
    ],
)
def test_the_rule_needs_98_in_100_safe_and_none_far_under(
    given: list[Pair], passed: bool
) -> None:
    assert verdict(given, 0, 200).passed is passed


def test_one_request_the_count_rejects_fails_the_rule() -> None:
    assert verdict(pairs(200, 0), 0, 200).passed
    assert not verdict(pairs(200, 0), 1, 200).passed


def test_fewer_requests_than_the_rule_needs_fail_however_safe() -> None:
    assert not verdict(pairs(3, 0), 0, 200).passed
    assert verdict(pairs(3, 0), 0, 3).passed


def test_the_verdict_counts_those_under_and_the_worst() -> None:
    found = verdict([Pair(100, 90), Pair(100, 130), Pair(100, 110)], 2, 3)
    assert (found.compared, found.under, found.worst_under, found.rejected) == (
        3,
        2,
        30,
        2,
    )


def test_the_shape_names_roles_and_kinds_and_no_text() -> None:
    request = ModelRequest(
        system=("A made-up secret rule.",),
        messages=(
            Message("user", (TextPart("A made-up secret ask."),)),
            Message(
                "assistant",
                (
                    ReasoningPart("A made-up secret thought.", "anthropic", {}),
                    ToolCallPart("call_a", "wait", {"seconds": 1}),
                ),
            ),
            Message("user", (ToolResultPart("call_a", "A made-up secret.", False),)),
        ),
        tools=(),
        max_output=10,
        cache_hints=(),
        deadline_ms=1,
        retries=0,
    )
    found = shape(request)
    assert found == (
        "0 user: text; 1 assistant: reasoning tool_call; 2 user: tool_result"
    )
    assert "secret" not in found


class Counts:
    """Answers each count in turn from a list. Satisfies ModelClient."""

    def __init__(self, answers: list[int | Failure]) -> None:
        self._answers = answers

    @property
    def profile(self) -> ModelProfile:
        return MODEL.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        raise AssertionError("the check never streams")
        yield

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return self._answers.pop(0)


def refusal(kind: FailureKind) -> Failure:
    return Failure(
        kind=kind,
        effect="none",
        message="Made-up refusal.",
        source="ModelClient/made-up",
        retry_after_ms=None,
        detail={"provider_message": "messages.1: made up", "request_id": "req_a"},
    )


def three_requests() -> list[Built]:
    config = load_config(SETTINGS)
    history = History().start("Look.")
    for name in ("call_a", "call_b"):
        made = call(name)
        history.request()
        history.reply(made, reason="tool_calls")
        history.ran(made)
    history.request()
    built, _ = step_requests(history.events, FRONT, config, MODEL, 100_000)
    assert len(built) == 3
    return built


def test_a_rejected_count_is_kept_aside_and_the_rest_still_run() -> None:
    config = load_config(SETTINGS)
    built = three_requests()
    answers: list[int | Failure] = [50, refusal("invalid_input"), 70]
    found = asyncio.run(counted(Counts(answers), built, config))
    assert not isinstance(found, Failure)
    pairs_found, rejected = found
    assert [pair.count for pair in pairs_found] == [50, 70]
    run = config.run
    second = built[1].request(
        run.model_max_output, run.model_deadline_ms, run.model_retries
    )
    assert rejected == [Rejected(shape(second), "messages.1: made up", "req_a")]


def test_any_other_failed_count_stops_the_check() -> None:
    config = load_config(SETTINGS)
    built = three_requests()
    stop = refusal("needs_user")
    answers: list[int | Failure] = [50, stop, 70]
    assert asyncio.run(counted(Counts(answers), built, config)) == stop


def test_each_step_request_of_the_model_is_rebuilt_from_the_events_before_it() -> None:
    config = load_config(SETTINGS)
    history = History().start("What time is it?")
    made = call("call_a")
    history.request()
    history.reply(made, reason="tool_calls")
    history.ran(made)
    history.step = 2
    history.add("model_request", {"deadline_ms": 1, "model_name": "other"})
    history.request()
    built, refused = step_requests(history.events, FRONT, config, MODEL, 100_000)
    # The first request and the last: the one that names another model is
    # left out.
    wanted = [
        build_request(history.events[:place], FRONT, config.context, MODEL, 100_000)
        for place, event in enumerate(history.events)
        if event.type == "model_request" and "model_name" not in event.payload
    ]
    assert len(wanted) == 2
    assert (built, refused) == (wanted, 0)


def test_a_request_the_builder_refuses_is_counted_and_left_out() -> None:
    config = load_config(SETTINGS)
    history = History().start("Look.")
    history.add("user_message", {"text": 3})
    history.request()
    built, refused = step_requests(history.events, FRONT, config, MODEL, 100_000)
    assert (built, refused) == ([], 1)
