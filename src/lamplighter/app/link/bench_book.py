"""The bench's book of experiments, as `app/main.py` hands it to the link's wires."""

from dataclasses import dataclass

from lamplighter.ports import ExperimentLedger


@dataclass(frozen=True)
class BenchBook:
    """The bench's book of experiments, which `app/main.py` opens.

    It holds the audit's labels and the checks' planted rows. It is a
    file of the bench's, beside the store, so no store the link holds has
    it.
    """

    ledger: ExperimentLedger
