"""The capability `undo`: a run's actions put back, from a plan the owner saw."""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.context import ReadHandler
from lamplighter.app.link.undo_apply import undo_apply
from lamplighter.app.link.undo_plan import NO_TURN_BESIDE, undo_plan

READS: Mapping[str, ReadHandler] = {"undo.plan": undo_plan}

ACTS: Mapping[str, ActRow] = {
    "undo.apply": ActRow(handler=undo_apply, waits_for=NO_TURN_BESIDE),
}
