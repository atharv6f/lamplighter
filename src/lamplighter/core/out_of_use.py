"""The configs a revert or a withdrawal took out of use, read from the rollout."""

from lamplighter.ports import Failure, RolloutLedger, rollout_state


async def none_out_of_use() -> frozenset[str]:
    """Give no config, for a caller whose configs never go out of use."""
    return frozenset()


class OutOfUse:
    """Reads the rollout ledger each time it is asked, so a revert is seen at once."""

    def __init__(self, rollout: RolloutLedger) -> None:
        """Read from `rollout`."""
        self._rollout = rollout

    async def __call__(self) -> frozenset[str] | Failure:
        """Give the configs out of use now, or the ledger's failure."""
        rows = await self._rollout.rows()
        if isinstance(rows, Failure):
            return rows
        return rollout_state(rows).out_of_use
