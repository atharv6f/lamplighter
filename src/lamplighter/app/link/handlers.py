"""The table of the link's handlers, one line for each capability's module.

Which capabilities are built, and which of those are listed, is worked out
from this table and the contract's own rows, never kept by hand.
"""

from collections.abc import Mapping

from lamplighter.app.link import (
    attention,
    candidate_moves,
    candidate_try,
    candidates,
    connector_acts,
    connector_attention,
    connectors,
    delivery,
    improvement,
    link,
    modes,
    notices,
    operations,
    repos,
    settings,
    sites,
)
from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.context import AttentionSource, MarkOf, ReadHandler
from lamplighter.core.link import built, listed
from lamplighter.ports.owner_records import CAPABILITIES, CollectionName

READS: Mapping[str, ReadHandler] = {
    **attention.READS,
    **candidates.READS,
    **connectors.READS,
    **improvement.READS,
    **link.READS,
    **notices.READS,
    **operations.READS,
    **repos.READS,
    **settings.READS,
    **sites.READS,
}

ACTS: Mapping[str, ActRow] = {
    **candidate_moves.ACTS,
    **candidate_try.ACTS,
    **connector_acts.ACTS,
    **delivery.ACTS,
    **improvement.ACTS,
    **modes.ACTS,
    **operations.ACTS,
    **repos.ACTS,
    **settings.ACTS,
    **sites.ACTS,
}

MARKS: Mapping[CollectionName, MarkOf] = {
    **attention.MARKS,
    **connectors.MARKS,
    **improvement.MARKS,
    **operations.MARKS,
    **repos.MARKS,
    **settings.MARKS,
    **sites.MARKS,
}

# The source of each kind of attention entry built so far.
ATTENTION: tuple[AttentionSource, ...] = (
    attention.open_questions,
    *candidates.ATTENTION,
    *connector_attention.ATTENTION,
)

# The link service answers `link.hello` itself, and each connection opens
# and closes its own watch, so these count as handled.
_ANSWERED = frozenset({"link.hello", "watch.open", "watch.close", *READS, *ACTS})


def built_capabilities() -> tuple[str, ...]:
    """Give the capabilities whose every call has a handler, in the contract's order."""
    calls_of = {row.name: row.calls for row in CAPABILITIES.values()}
    found = built(calls_of, _ANSWERED)
    return tuple(name for name in CAPABILITIES if name in found)


def listed_capabilities() -> tuple[str, ...]:
    """Give the built capabilities whose needs are all listed.

    This is the list `link.hello` gives, and the one the capability gate holds calls to.
    """
    needs_of = {row.name: row.after for row in CAPABILITIES.values()}
    return listed(needs_of, built_capabilities())
