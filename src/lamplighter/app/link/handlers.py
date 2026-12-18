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
    compare_act,
    configs,
    connector_acts,
    connector_attention,
    connectors,
    delivery,
    folders,
    improvement,
    link,
    manage_sessions,
    memory,
    memory_test,
    model_comparisons,
    models,
    modes,
    notices,
    operations,
    phone,
    privacy,
    privacy_left,
    reply_place,
    repos,
    rules,
    safe_mode_messages,
    search,
    secrets,
    settings,
    sites,
    skills,
    usage,
)
from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.context import AttentionSource, MarkOf, ReadHandler
from lamplighter.core.link import built, listed
from lamplighter.ports.owner_records import CAPABILITIES, CollectionName

READS: Mapping[str, ReadHandler] = {
    **attention.READS,
    **candidates.READS,
    **configs.READS,
    **connectors.READS,
    **folders.READS,
    **improvement.READS,
    **link.READS,
    **memory.READS,
    **memory_test.READS,
    **model_comparisons.READS,
    **models.READS,
    **notices.READS,
    **operations.READS,
    **phone.READS,
    **privacy.READS,
    **privacy_left.READS,
    **repos.READS,
    **rules.READS,
    **search.READS,
    **secrets.READS,
    **settings.READS,
    **sites.READS,
    **skills.READS,
    **usage.READS,
}

ACTS: Mapping[str, ActRow] = {
    **candidate_moves.ACTS,
    **candidate_try.ACTS,
    **compare_act.ACTS,
    **configs.ACTS,
    **connector_acts.ACTS,
    **delivery.ACTS,
    **folders.ACTS,
    **improvement.ACTS,
    **manage_sessions.ACTS,
    **memory.ACTS,
    **memory_test.ACTS,
    **models.ACTS,
    **modes.ACTS,
    **operations.ACTS,
    **phone.ACTS,
    **privacy.ACTS,
    **reply_place.ACTS,
    **repos.ACTS,
    **rules.ACTS,
    **safe_mode_messages.ACTS,
    **secrets.ACTS,
    **settings.ACTS,
    **sites.ACTS,
    **skills.ACTS,
    **usage.ACTS,
}

MARKS: Mapping[CollectionName, MarkOf] = {
    **attention.MARKS,
    **connectors.MARKS,
    **folders.MARKS,
    **improvement.MARKS,
    **memory.MARKS,
    **models.MARKS,
    **operations.MARKS,
    **phone.MARKS,
    **repos.MARKS,
    **secrets.MARKS,
    **settings.MARKS,
    **sites.MARKS,
    **skills.MARKS,
}

# The source of each kind of attention entry built so far.
ATTENTION: tuple[AttentionSource, ...] = (
    attention.open_questions,
    memory.held_facts,
    safe_mode_messages.kept_messages,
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
