"""What the audit's handlers are given: the book of labels, and what a label needs."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import EffectLedger, EventLog, ExperimentLedger, IdSource


@dataclass(frozen=True)
class AuditBook:
    """The book of experiments the labels are kept in, which `app/main.py` opens.

    It is a file of the bench's, beside the store, so no store the link
    holds has it.
    """

    ledger: ExperimentLedger


@dataclass(frozen=True)
class AuditParts:
    """What the sample is read from: the labels, the log, and the store's folder.

    The store's folder holds the packets, each the text a label was given
    for, and the audit's lock.
    """

    ledger: ExperimentLedger
    log: EventLog
    store_dir: Path


@dataclass(frozen=True)
class LabelGiving:
    """What only the running service gives a label: the changes, ids, the code.

    `effects` names the changes each run made, which its packet shows.
    `code_revision` is the code the service runs, which a label names.
    """

    effects: EffectLedger
    ids: IdSource
    code_revision: str
