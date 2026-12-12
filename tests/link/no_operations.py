"""Long work for a test that starts none: a store that holds no rows."""

from lamplighter.app.link import LongWork, SignalHub
from lamplighter.ports import Failure, OperationEnd, OperationRow
from tests.fake_clock import FakeClock


class NoOperations:
    """An operation store with no rows, as one is where no act started long work.

    Satisfies OperationStore. Its rows are made only by the act store, so
    a test whose acts start no work needs nothing more.
    """

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        """Give None: no row was saved."""
        del operation_id
        return None

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        """Give no rows."""
        return ()

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        """Refuse, as for an id never saved."""
        del done, of, line
        return _never_saved(operation_id)

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        """Refuse, as for an id never saved."""
        del ending
        return _never_saved(operation_id)

    async def fail_running(self, at: str) -> int | Failure:
        """Fail none: none runs."""
        del at
        return 0

    async def drop_ended_before(self, at: str) -> int | Failure:
        """Remove none: none ended."""
        del at
        return 0


def no_long_work(signals: SignalHub, clock: FakeClock | None = None) -> LongWork:
    """Give long work over a store with no rows, telling `signals`."""
    return LongWork(NoOperations(), FakeClock() if clock is None else clock, signals)


def _never_saved(operation_id: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"No work has the id {operation_id}.",
        source="no_operations",
    )
