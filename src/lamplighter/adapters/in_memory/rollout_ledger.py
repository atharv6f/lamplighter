"""A rollout ledger kept in memory, for tests."""

from collections.abc import Sequence

from lamplighter.ports import Failure, RolloutLedger, RolloutRow, refused_rollout_row


class InMemoryRolloutLedger(RolloutLedger):
    """Keeps the rows in a list, and lets in only what the ledger's rules allow."""

    def __init__(self) -> None:
        """Start with no rows."""
        self._rows: list[RolloutRow] = []

    async def append(self, row: RolloutRow) -> Failure | None:
        """Add the row unless a rule refuses it."""
        refused = refused_rollout_row(self._rows, row)
        if refused is None:
            self._rows.append(row)
        return refused

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        """Give every row, in the order added."""
        return tuple(self._rows)
