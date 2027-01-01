"""Runs the code that measures an answer about a typed cell against a made-up model.

A mistake in it would else first show after an hour on the model of the owner's Mac.
"""

from pathlib import Path

from lamplighter.ports import JsonObject, ToolCallPart
from tests.job_life_kit import ends, says
from tests.live import live_chat
from tests.live.test_job_answers import CHANGE, KEEP, answered
from tests.look_up_kit import fills, looks
from tests.page_kit import SHEET_ID, TABLE_PART
from tests.test_live_job_pages import one, played

ASKS = (one(looks({"week": 0})), one(fills()), ends(), says("Done."))
SQUAT = '{"rows": [{"Day": "2026-01-10", "Exercise": "Squat", "Weight": 62}]}'


def model() -> str:
    return live_chat.load_config(live_chat.SETTINGS).default_model().name


def writes() -> ToolCallPart:
    """Give the call that writes what the run had found."""
    add: JsonObject = {"do": "add", "after": TABLE_PART, "text": SQUAT}
    arguments: JsonObject = {"id": SHEET_ID, "version": 3, "changes": [add]}
    return ToolCallPart("c3", "change_artifact", arguments)


def test_each_answer_carried_out_is_counted_as_right(tmp_path: Path) -> None:
    changed = answered(
        tmp_path / "change", model(), CHANGE, played(*ASKS, one(writes()), says("Ok."))
    )
    assert changed["asked"] and changed["right"], changed
    kept = answered(tmp_path / "keep", model(), KEEP, played(*ASKS, says("It stays.")))
    assert kept["asked"] and kept["right"], kept


def test_an_answer_not_carried_out_is_not(tmp_path: Path) -> None:
    left = answered(tmp_path, model(), CHANGE, played(*ASKS, says("Ok.")))
    assert left["asked"] and not left["right"], left


def test_a_run_that_never_asks_is_told_apart(tmp_path: Path) -> None:
    quiet = (one(looks({"week": 0})), ends(), says("Done."), says("It stays."))
    left = answered(tmp_path, model(), KEEP, played(*quiet))
    assert not left["asked"], left
