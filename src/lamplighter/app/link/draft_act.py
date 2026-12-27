"""An act that changes your draft and puts the whole draft in use, in one step.

Rules, routes, instructions and skills are parts of the version in use.
An act that changes one of them changes your draft and puts the draft
in use, so a change made through the link is in use at the next run. The
draft may hold edits you made by hand that are not in use yet, and they
go in use too. So the plan's differences are every part in which the
draft, as it would be after the act, differs from the version in use,
and the challenge lists each.

The order of writes, and what a kill leaves:

1. The writes a promotion still owes your folder, done when the draft is
   read, so a promoted text never reads as a hand edit.
2. The act's own file: the settings file or a file of your folder.
3. Your draft read again: it must be what the plan said, or a hand edit
   came in between and nothing is put in use.
4. The draft stored and named by an override row you approved.
5. The act noted.

Killed after 2, the repeat finds the draft as the act leaves it, so the
act's own change is made already and the mark the client saw cannot be
checked against it: what goes in use is then shown on the challenge, and
put in use on its yes. Killed after 4, the repeat finds the draft in use
with no difference, so it asks for no yes and gets its answer.
"""

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.app.config_parts import (
    ENDS_ROLLOUT,
    Part,
    models_on_this_mac,
    part_line,
    parts_between,
)
from lamplighter.app.config_record import Draft, read_draft
from lamplighter.app.draft_in_use import (
    VersionNow,
    VersionStores,
    draft_hash,
    put_in_use,
)
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.configs import VERSION_COLLECTIONS, version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.model_catalog import models_as_listed
from lamplighter.core.link import marked
from lamplighter.core.link.levels_draft import (
    AS_LISTED,
    HELD_CHANGES,
    NOT_FETCHED,
    ON_THIS_MAC,
)
from lamplighter.ports import Failure, JsonObject, canonical_json, config_record_id
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import MarkedText

# The note on the override row of a change made through the link.
REASON = "Changed from the app."


@dataclass(frozen=True)
class DraftChange:
    """What one act does to your draft.

    `after` is the draft's record as it will be once `write` has written
    the act's own file. `write` gives None, the refusal of a file that
    would not take the change, or the drive's failure. `result` is the
    act's result record, built with `at_pos` 0, or a `Saved` that holds it with
    what the act changes in the store once the draft is in use. `lines` are
    the act's own lines for a challenge, said before the parts that go in use.
    `not_fetched` names the models whose weights are not on this Mac, and
    `as_offered` those the act writes just as an account you added has them.
    """

    after: JsonObject
    write: Callable[[], Awaitable[Refusal | Failure | None]]
    result: object
    lines: tuple[MarkedText, ...] = ()
    not_fetched: frozenset[str] = frozenset()
    as_offered: tuple[str, ...] = ()


def draft_plan(
    context: LinkContext,
    now: VersionNow,
    draft: Draft,
    shown: str | None,
    change: DraftChange,
) -> Plan:
    """Plan the act: its file, then the whole draft put in use.

    `draft` is your draft as read, and `shown` the mark of it the client
    passed back, or None for an act that takes no mark of your
    draft. A draft that is already as the act leaves it, and in
    use, has no difference, so the act is done with no yes: its file is
    written as it is, and nothing is put in use.
    """
    stores = version_stores(context)
    active = now.state.active
    made = config_record_id(draft.record) == config_record_id(change.after)
    parts = parts_between(now.active, change.after)
    held = bool(parts_between(now.active, draft.record))
    facts: JsonObject = {
        HELD_CHANGES: held,
        ON_THIS_MAC: models_on_this_mac(now.active, change.after),
        AS_LISTED: [*models_as_listed(change.after), *change.as_offered],
        NOT_FETCHED: sorted(change.not_fetched),
    }

    async def write() -> object:
        written = await change.write()
        if written is not None:
            return written
        # Your draft moved, and so may what is in use: a client holding a
        # page of either hears it.
        context.signals.collections_changed(VERSION_COLLECTIONS)
        return await _put_in_use(stores, change, active)

    return Plan(
        way=Written(write),
        state=draft_hash(draft.record, active),
        # A draft that holds the act's change already was written by this
        # act before a kill, or by hand: either way the mark you saw was of
        # the draft before it, and the challenge shows what goes in use.
        shown=None if made else shown,
        differences=tuple(part.difference() for part in parts),
        facts=facts,
        statement=(*change.lines, *_statement(parts, now, held)),
    )


def draft_mark(now: VersionNow) -> str:
    """Give the mark of your draft as it stands, also of a draft that does not load.

    A draft that does not load is marked by why, so once you mend it the
    mark moves and an act from before is refused.
    """
    if isinstance(now.draft, Draft):
        return draft_hash(now.draft.record, now.state.active)
    both = canonical_json([now.draft, now.state.active])
    return hashlib.sha256(both.encode("utf-8")).hexdigest()


def loaded(now: VersionNow) -> Draft | Refusal:
    """Give your draft, or the refusal of a draft that does not load.

    An act cannot put in use a draft that is no config, so you are told
    what to mend by hand first.
    """
    if isinstance(now.draft, str):
        return refusal(
            "bad_setting", f"Your draft does not load, so nothing changed: {now.draft}"
        )
    return now.draft


async def _put_in_use(
    stores: VersionStores, change: DraftChange, active: str | None
) -> object:
    expected = config_record_id(change.after)
    again = read_draft(stores.settings)
    if isinstance(again, str) or config_record_id(again.record) != expected:
        # A hand edit came in between the plan and the write: what would go
        # in use is not what you confirmed.
        return refusal(
            "changed_since_shown",
            "Your draft holds this change now, but it changed again while this"
            " was saved, so nothing was put in use. Look again.",
        )
    if expected == active:
        return change.result
    made = await put_in_use(stores, change.after, active, REASON)
    if isinstance(made, Failure):
        if made.kind != "invalid_input":
            return made
        # The draft was checked as it was read, so the refusal is the
        # ledger's: another config was put in use since.
        return refusal(
            "changed_since_shown",
            "Your draft holds this change now, but another config was put in"
            " use since you looked, so it is not in use. Look again.",
        )
    return change.result


def _statement(
    parts: tuple[Part, ...], now: VersionNow, held: bool
) -> tuple[MarkedText, ...]:
    if not held:
        return ()
    # Your own act is said by its own lines; with other changes in the
    # draft, every part that goes in use is named.
    lines = [marked("Your draft goes in use whole, with:", "harness")]
    lines.extend(marked(part_line(part), "harness") for part in parts)
    if now.state.rollout is not None:
        lines.append(marked(ENDS_ROLLOUT, "harness"))
    return tuple(lines)
