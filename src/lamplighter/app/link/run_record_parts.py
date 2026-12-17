"""What a run's record is read from beside the log."""

from dataclasses import dataclass

from lamplighter.ports import BlobStore, EffectLedger, Undoer


@dataclass(frozen=True)
class RunRecordParts:
    """The stores a run's record reads beside the log.

    `effects` is the action ledger, `blobs` the saved bodies, and `undoer`
    reads an effect's undo recipe into the paths it changed. It is None
    when the work folder could not be opened, and then no path is known.
    """

    effects: EffectLedger
    blobs: BlobStore
    undoer: Undoer | None
