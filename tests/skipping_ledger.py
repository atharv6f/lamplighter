"""The in-memory run ledger, holding the due times a test says you skipped."""

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.ports import Failure, JobSkip


class SkippingLedger(InMemoryJobLedger):
    """The in-memory ledger, holding the due times a test says you skipped.

    The real store saves a skip with the act that asks for it, which the
    in-memory ledger cannot take.
    """

    def __init__(self) -> None:
        super().__init__()
        self.skipped: tuple[JobSkip, ...] | Failure = ()

    async def skips(self) -> tuple[JobSkip, ...] | Failure:
        found = await super().skips()
        return found if isinstance(found, Failure) else self.skipped
