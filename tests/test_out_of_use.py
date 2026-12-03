"""The configs out of use, read from the rollout ledger each time they are asked for."""

import asyncio
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.core import OutOfUse
from lamplighter.ports import Failure, RolloutRow
from tests.rollout_kit import SECOND, in_share, whole_rollout, withdrawn

UNREADABLE = Failure(kind="unavailable", effect="none", message="Gone.", source="m")


class Unreadable(InMemoryRolloutLedger):
    """A ledger whose rows cannot be read."""

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        return UNREADABLE


def test_a_withdrawal_is_seen_at_the_next_read() -> None:
    async def scene() -> tuple[frozenset[str] | Failure, frozenset[str] | Failure]:
        ledger = InMemoryRolloutLedger()
        for row in in_share():
            assert await ledger.append(row) is None
        read = OutOfUse(ledger)
        before = await read()
        assert await ledger.append(withdrawn(SECOND)) is None
        return before, await read()

    assert asyncio.run(scene()) == (frozenset(), frozenset({SECOND}))


def test_a_promotion_takes_nothing_out_of_use() -> None:
    async def scene() -> frozenset[str] | Failure:
        ledger = InMemoryRolloutLedger()
        for row in whole_rollout():
            assert await ledger.append(row) is None
        return await OutOfUse(ledger)()

    assert asyncio.run(scene()) == frozenset()


def test_a_ledger_that_cannot_be_read_gives_its_failure() -> None:
    assert asyncio.run(OutOfUse(Unreadable())()) == UNREADABLE
