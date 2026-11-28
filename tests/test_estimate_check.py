"""The estimate check's rule and the requests it rebuilds, with made-up data."""

from pathlib import Path

import pytest

from lamplighter.app.config import load_config
from lamplighter.core.context_build import build_request
from lamplighter.core.prompt_front import Front
from lamplighter.ports import ToolSpec
from scripts.estimate_check import Pair, step_requests, verdict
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
    assert verdict(given).passed is passed


def test_the_verdict_counts_those_under_and_the_worst() -> None:
    found = verdict([Pair(100, 90), Pair(100, 130), Pair(100, 110)])
    assert (found.compared, found.under, found.worst_under) == (3, 2, 30)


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
