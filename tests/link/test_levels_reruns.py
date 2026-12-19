"""The level of asking again: at once on this Mac, a press when the model is paid."""

from lamplighter.core.link import Difference, level_of
from lamplighter.core.link.levels import LEVELS
from lamplighter.core.link.levels_reruns import MODEL, PAID

ROW = LEVELS["rerun.ask_again"]
ASKED = (Difference(MODEL, None, "made-up"),)


def test_a_model_on_this_mac_is_done_at_once() -> None:
    assert level_of(ROW, ASKED, {PAID: False}).level == "none"


def test_a_paid_model_is_a_press_and_a_missing_fact_reads_as_paid() -> None:
    assert level_of(ROW, ASKED, {PAID: True}).level == "press"
    assert level_of(ROW, ASKED, {}).level == "press"
