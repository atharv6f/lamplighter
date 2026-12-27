"""The scrub of who made a change: a client on the Mac names itself."""

import dataclasses

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import ByYou, ChangedBy


def scrubbed_by(redaction: Redaction, store: str, by: ChangedBy) -> ChangedBy:
    """Give `by` with each secret in the client's name replaced.

    A run is named by ids the harness made, and Lamplighter by nothing at
    all, so neither holds a secret.
    """
    if not isinstance(by, ByYou):
        return by
    return dataclasses.replace(by, client=redaction.text(store, by.client))
