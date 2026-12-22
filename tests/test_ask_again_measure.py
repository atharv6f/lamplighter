"""The Mac check of asking one step again judges what the link and the store show."""

from pathlib import Path

from lamplighter.app.config import load_config
from lamplighter.ports.json_value import JsonObject
from scripts.measure.ask_again_run import CAP_DOLLARS, Asked, judged_ask
from scripts.measure.memory_test_run import capped_settings_at

# What a paid call asked again shows, from made-up numbers.
CHALLENGE = (
    "This asks a paid model. When it was first sent this call cost $0.0300;"
    " asking again costs about the same.",
)
RESULT: JsonObject = {
    "reply": {"text": "Hello."},
    "calls": [],
    "same": True,
    "cost": 4_000,
}
ASKED = Asked(CHALLENGE, "done", RESULT)
NOTES: list[JsonObject] = [{"micro_dollars": 4_000, "runs": 0, "by": "ask_again"}]


def test_the_settings_cap_the_day_at_the_measurement_s(tmp_path: Path) -> None:
    config = load_config(capped_settings_at(tmp_path, CAP_DOLLARS).settings)
    assert config.service.daily_dollars == CAP_DOLLARS


def test_a_paid_step_asked_again_and_noted_once_holds() -> None:
    saw, held = judged_ask("done", 30_000, ASKED, NOTES)
    assert held, saw


def test_a_challenge_that_does_not_give_the_first_cost_fails() -> None:
    asked = Asked(("This asks a paid model.",), "done", RESULT)
    assert not judged_ask("done", 30_000, asked, NOTES)[1]


def test_no_challenge_fails() -> None:
    assert not judged_ask("done", 30_000, Asked((), "done", RESULT), NOTES)[1]


def test_a_cost_noted_twice_or_not_at_all_fails() -> None:
    assert not judged_ask("done", 30_000, ASKED, NOTES * 2)[1]
    assert not judged_ask("done", 30_000, ASKED, [])[1]


def test_a_note_of_another_cost_fails() -> None:
    other: list[JsonObject] = [{"micro_dollars": 5_000, "runs": 0, "by": "ask_again"}]
    assert not judged_ask("done", 30_000, ASKED, other)[1]


def test_work_that_did_not_end_done_fails() -> None:
    assert not judged_ask("done", 30_000, Asked(CHALLENGE, "failed", RESULT), NOTES)[1]


def test_a_chat_run_that_did_not_end_done_fails() -> None:
    assert not judged_ask("cancelled", 30_000, ASKED, NOTES)[1]


def test_spend_past_the_cap_fails() -> None:
    line = "This asks a paid model. When it was first sent this call cost $0.4970;"
    asked = Asked((line,), "done", RESULT)
    assert judged_ask(
        "done", 496_000, Asked((line.replace("4970", "4960"),), "done", RESULT), NOTES
    )[1]
    assert not judged_ask("done", 497_000, asked, NOTES)[1]
