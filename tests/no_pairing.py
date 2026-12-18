"""The pairing hook of an intake with no pairing open: it takes no message."""

from lamplighter.ports import Inbound


async def no_pairing(inbound: Inbound) -> bool:
    """Take no message: no pairing is open."""
    del inbound
    return False
