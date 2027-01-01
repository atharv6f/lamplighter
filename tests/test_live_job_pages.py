"""Runs the code that measures a job's page against a made-up model.

A mistake in it would else first show after an hour on the model of the owner's
Mac. Each job is run once as it should be, and once by a model that does nothing.
"""

import dataclasses
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.app.model_set import ModelSet
from lamplighter.ports import JsonObject, ToolCallPart
from tests.job_life_kit import ends, says
from tests.live import live_chat
from tests.live.kept_pages import EVERY, PageCase
from tests.live.live_chat import LiveChat
from tests.live.test_job_pages import next_run
from tests.look_up_kit import fills, looks
from tests.model_by_request import ModelByRequest, model_set
from tests.model_samples import PROFILE
from tests.page_kit import SHEET_ID, TABLE_PART

HEAVIEST = '{"rows": [{"Day": "2026-01-13", "Exercise": "Heaviest", "Weight": 80}]}'


def writing(case: PageCase) -> ToolCallPart:
    """Give the call that a right run of the job writes the rows with."""
    if case.id == "worked out":
        add: JsonObject = {"do": "add", "after": TABLE_PART, "text": HEAVIEST}
        version = 1 if case.corrected is None else 2
        arguments: JsonObject = {"id": SHEET_ID, "version": version, "changes": [add]}
        return ToolCallPart("c2", "change_artifact", arguments)
    return fills(**({"take_out_rest": True} if case.id == "only this week" else {}))


def played(*replies: ScriptedReply) -> Callable[[LiveChat], ModelSet]:
    left = list(replies)
    # As much as the settings let a run write.
    profile = dataclasses.replace(PROFILE, max_output=64_000)
    return lambda chat: model_set(
        chat.config, ModelByRequest(lambda request: left.pop(0), profile=profile)
    )


def one(call: ToolCallPart) -> ScriptedReply:
    return ScriptedReply((call,), "tool_calls")


@pytest.mark.parametrize("case", EVERY, ids=lambda case: case.id)
def test_a_right_run_is_counted_as_right(tmp_path: Path, case: PageCase) -> None:
    model = live_chat.load_config(live_chat.SETTINGS).default_model().name
    replies = (one(looks({"week": 0})), one(writing(case)), ends(), says("Done."))
    row = next_run(tmp_path, model, case, played(*replies))
    assert row["right_rows"] and row["right_tool"], row
    assert not row["made_another"]


def test_a_run_that_writes_nothing_is_not(tmp_path: Path) -> None:
    model = live_chat.load_config(live_chat.SETTINGS).default_model().name
    row = next_run(tmp_path, model, EVERY[0], played(ends(), says("Done.")))
    assert not row["right_rows"] and not row["right_tool"], row
