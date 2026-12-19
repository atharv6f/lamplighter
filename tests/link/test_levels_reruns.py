"""The level of asking again: at once on this Mac, a press when the model is paid."""

import pytest

from lamplighter.core.link import Difference, level_of
from lamplighter.core.link.levels import LEVELS
from lamplighter.core.link.levels_reruns import MODEL, PAID

# Asking a step again and running again from a step are levelled alike.
CALLS = ("rerun.ask_again", "rerun.from_step")
ASKED = (Difference(MODEL, None, "made-up"),)


@pytest.mark.parametrize("call", CALLS)
def test_a_model_on_this_mac_is_done_at_once(call: str) -> None:
    assert level_of(LEVELS[call], ASKED, {PAID: False}).level == "none"


@pytest.mark.parametrize("call", CALLS)
def test_a_paid_model_is_a_press_and_a_missing_fact_reads_as_paid(call: str) -> None:
    assert level_of(LEVELS[call], ASKED, {PAID: True}).level == "press"
    assert level_of(LEVELS[call], ASKED, {}).level == "press"
