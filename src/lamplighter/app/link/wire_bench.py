"""The wire of the bench's book: the comparisons of models are among its rows."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import ExperimentLedger


@dataclass(frozen=True)
class BenchBook:
    """The bench's book of experiments, and the folder it is kept in.

    The folder is made by the first command that writes to the bench, so
    until then there is no book to read. Both processes have it, so the
    reader answers too.
    """

    ledger: ExperimentLedger
    folder: Path


def wire_bench(sources: WireSources) -> BenchBook | None:
    """Give the bench's book where the process was given one."""
    if sources.bench_ledger is None:
        return None
    return BenchBook(sources.bench_ledger, Path(sources.config.bench_dir))
