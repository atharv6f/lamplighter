"""The check of what you changed in a question's calls for a secret in use."""

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import Failure, Inbound


def secret_in_changes(
    redaction: Redaction, store: str, inbound: Inbound
) -> Failure | None:
    """Give the Failure for a yes whose changes hold a secret, or None.

    A scrub in place would run another call than the one you said yes to, so
    such a yes is not saved at all, and the question stays open.
    """
    for change in inbound.changes:
        clean = redaction.json(store, change.arguments)
        if clean is not change.arguments:
            return Failure(
                kind="invalid_input",
                effect="none",
                message="What you wrote holds a secret's value, so it is not saved.",
                source="redacting",
            )
    return None
