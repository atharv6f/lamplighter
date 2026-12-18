"""The capability `undo`: a run's actions put back, from a plan the owner saw."""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.context import ReadHandler
from lamplighter.app.link.undo_apply import undo_apply
from lamplighter.app.link.undo_plan import undo_plan

READS: Mapping[str, ReadHandler] = {"undo.plan": undo_plan}

ACTS: Mapping[str, ActRow] = {
    # The undo checks each path it puts back against the one there now, so
    # no turn may write while it works.
    "undo.apply": ActRow(handler=undo_apply, quiet_lanes=True),
}
