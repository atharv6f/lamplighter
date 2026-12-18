"""The capability `run_record`: what a run did, read from the ledger and the blobs."""

from collections.abc import Mapping

from lamplighter.app.link.context import ReadHandler
from lamplighter.app.link.record_blob import record_blob
from lamplighter.app.link.run_change import run_change
from lamplighter.app.link.run_changes import run_changes
from lamplighter.app.link.run_step import run_step

READS: Mapping[str, ReadHandler] = {
    "record.blob": record_blob,
    "run.change": run_change,
    "run.changes": run_changes,
    "run.step": run_step,
}
