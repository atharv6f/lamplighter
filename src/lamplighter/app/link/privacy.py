"""The capability `privacy`: whether all work is kept on this Mac, and what it holds.

The switch is a key of the owner file. A change writes the file first,
forced to the drive, and then puts the new settings where the service
holds them: each run reads it at its next pass, and the worker wakes the
runs that hold a call once it reads off. A kill between the two leaves
the file, which the next start reads.

Switching it off lets every held piece of work go on, so its yes is bound
to the list of held work you were shown (`held_hash`): if a piece joined
the list since, the act is refused with `changed_since_shown`.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged, Written
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.held_work import held_hash, held_work
from lamplighter.app.link.wire_privacy import PrivacyParts
from lamplighter.app.owner import Owner
from lamplighter.core import harness_texts
from lamplighter.core.link import Difference, marked
from lamplighter.core.link.levels_privacy import KEEP_HERE
from lamplighter.ports import Failure, utc_text
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    HeldWork,
    MarkedText,
    PrivacyKeepHereParams,
    PrivacyKeepHereReturns,
    PrivacySetKeepHereParams,
    PrivacySetKeepHereReturns,
)


async def privacy_keep_here(
    context: LinkContext, params: PrivacyKeepHereParams
) -> PrivacyKeepHereReturns | Failure:
    """Give whether all work is kept here, since when, and the work held now."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    owner = context.settings.held.get()
    held = await _held_now(context, owner)
    if isinstance(held, Failure):
        return held
    return PrivacyKeepHereReturns(
        on=owner.keep_here,
        since=owner.keep_here_since,
        held=held,
        held_hash=held_hash(held),
        at_pos=at_pos,
    )


async def privacy_set_keep_here(
    context: LinkContext, params: PrivacySetKeepHereParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan switching it on or off. Asked as it is already, it changes nothing."""
    del client
    parts = context.settings
    was = parts.held.get()
    if params.on == was.keep_here:
        return Unchanged(PrivacySetKeepHereReturns(at_pos=0))
    if not params.on and params.held_hash is None:
        # Without the list you saw, a yes could let go work you never saw.
        return refusal("bad_request", "held_hash: needed to switch it off.")
    held = await _held_now(context, was)
    if isinstance(held, Failure):
        return held
    since = utc_text(context.clock.now()) if params.on else None
    now = dataclasses.replace(was, keep_here=params.on, keep_here_since=since)

    async def write() -> PrivacySetKeepHereReturns | Failure:
        failed = parts.write(now)
        if failed is not None:
            return failed
        parts.held.put(now)
        context.signals.status_changed()
        return PrivacySetKeepHereReturns(at_pos=0)

    return Plan(
        way=Written(write),
        # The held work is all the act touches beside the switch, which
        # the check above has read already.
        state=held_hash(held),
        shown=params.held_hash,
        differences=(Difference(KEEP_HERE, was.keep_here, params.on),),
        statement=_statement(params.on, held),
    )


async def _held_now(
    context: LinkContext, owner: Owner
) -> tuple[HeldWork, ...] | Failure:
    # While it is off nothing is held: a hold saved before is let go at the
    # run's next pass.
    if not owner.keep_here:
        return ()
    return await held_work(context.log, context.own.get(PrivacyParts).jobs)


def _statement(on: bool, held: tuple[HeldWork, ...]) -> tuple[MarkedText, ...]:
    # What a challenge says: what the switch does, then each held piece of
    # work, in the model's words, which are never folded in with others.
    first = marked(harness_texts.keep_here_asked(on, len(held)), "harness")
    return (first, *(work.wants for work in held))


READS: Mapping[str, ReadHandler] = {"privacy.keep_here": privacy_keep_here}

ACTS: Mapping[str, ActRow] = {
    "privacy.set_keep_here": ActRow(handler=privacy_set_keep_here)
}
