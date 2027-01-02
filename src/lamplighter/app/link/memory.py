"""The capability `memory`: your facts as records, read and changed from the app.

You see every fact, those kept on this Mac too, as each `lamplighter memory`
command at your terminal does: you own every one of them.
"""

from collections.abc import Mapping, Sequence

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.memory_writes import (
    decided_moves,
    new_item,
    retired_by_yes,
    your_fact,
)
from lamplighter.core import (
    Decision,
    approved,
    brought_back,
    confirmed,
    for_every_chat,
    forgotten,
    gate,
    outside_text,
    refused,
    retired,
    said_in,
    status_before,
    twin_in_use,
)
from lamplighter.core.link import (
    FORGOTTEN_IN_APP,
    SHOWN_FIRST,
    after_cursor,
    cursor_of,
    fact_of,
    held_fact_entry,
    listed_in_order,
    look_again,
    marked,
    memory_mark,
)
from lamplighter.ports import (
    KEPT_STATUSES,
    MOST_TEXT_CHARS,
    ByYou,
    Event,
    Failure,
    MemoryItem,
    utc_text,
)
from lamplighter.ports.owner_link import PAGE, TEXT_CHARS, Refusal, refusal
from lamplighter.ports.owner_records import (
    AttentionEntry,
    CollectionName,
    FactLookUp,
    MarkedText,
    MemoryAddParams,
    MemoryAddReturns,
    MemoryBringBackParams,
    MemoryBringBackReturns,
    MemoryConfirmParams,
    MemoryConfirmReturns,
    MemoryDecideParams,
    MemoryDecideReturns,
    MemoryForgetParams,
    MemoryForgetReturns,
    MemoryGetParams,
    MemoryGetReturns,
    MemoryListParams,
    MemoryListReturns,
    MemoryUseInEveryChatParams,
    MemoryUseInEveryChatReturns,
)

_NO_SUCH = "No fact has that id."
_NOT_SAVED = "The fact is not saved."
_FACT_CHANGED = "The fact changed. Look again."
_BAD_FACT = {
    "empty": "The fact is empty.",
    "too_long": f"A fact is at most {MOST_TEXT_CHARS} characters.",
    "hidden_character": "The fact holds a character that cannot be seen.",
    "looks_secret": "The fact looks like it holds a secret, so it is not saved.",
}


async def memory_list(
    context: LinkContext, params: MemoryListParams
) -> MemoryListReturns | Refusal | Failure:
    """Give a page of facts, held ones first, with the facts to look at again.

    A file the store could not read is named in `unreadable`, and its
    fact is left out, as each command at your terminal says and passes it
    over.
    """
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", "limit: must be 1 or more.")
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    stored = await context.own.get(MemoryParts).store.items()
    if isinstance(stored, Failure):
        return stored
    statuses = SHOWN_FIRST if params.statuses is None else params.statuses
    ordered = listed_in_order(stored.items, statuses)
    rest = ordered if params.cursor is None else after_cursor(ordered, params.cursor)
    if rest is None:
        return refusal("bad_request", "cursor: not one this service gave.")
    page = rest[:limit]
    looked_up = await _looked_up(context, stored.items)
    if isinstance(looked_up, Failure):
        return looked_up
    return MemoryListReturns(
        facts=tuple(fact_of(item) for item in page),
        look_again=look_again(stored.items, context.clock.now()),
        looked_up=looked_up,
        unreadable=stored.skipped,
        next=cursor_of(page[-1]) if len(rest) > limit else None,
        rev=memory_mark(stored.items, stored.skipped),
        at_pos=at_pos,
    )


async def _looked_up(
    context: LinkContext, items: Sequence[MemoryItem]
) -> tuple[FactLookUp, ...] | Failure:
    # The facts in use that runs looked up last.
    tally = await context.own.get(MemoryParts).uses.caught_up()
    if isinstance(tally, Failure):
        return tally
    in_use = {item.id: item for item in items if item.status == "active"}
    return tuple(
        FactLookUp(fact=fact_of(in_use[memory_id]), session=use.session, at=use.at)
        for memory_id, use in tally.last_looked_up(in_use)
    )


async def memory_get(
    context: LinkContext, params: MemoryGetParams
) -> MemoryGetReturns | Refusal | Failure:
    """Give one fact, where it came from, and the runs that had it."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(MemoryParts)
    item = await _item(parts, params.memory)
    if isinstance(item, Refusal | Failure):
        return item
    events = await _chat_of(context, item)
    if isinstance(events, Failure):
        return events
    uses = await parts.uses.of(item.id)
    if isinstance(uses, Failure):
        return uses
    return MemoryGetReturns(
        fact=fact_of(item),
        said_in=said_in(item, events),
        # A chat with no events left was deleted: it had some when the fact
        # was made in it.
        chat_deleted=item.session_id is not None and not events,
        source=_source(item, events),
        used_in=uses,
        at_pos=at_pos,
    )


async def memory_add(
    context: LinkContext, params: MemoryAddParams, client: str
) -> Plan:
    """Plan to save a fact in your own words, used at once, as `memory add` does.

    A fact that says what one in use says already is not saved again: that
    one is marked confirmed and given back. So a repeat after a kill gives
    the fact the first try saved.

    One that names a fact in `replaces` is that fact's new words: it goes out
    of use in the same act, so a change leaves one fact, never both or none.
    """
    by = ByYou(client)
    parts = context.own.get(MemoryParts)

    async def write() -> MemoryAddReturns | Refusal | Failure:
        stored = await parts.store.items()
        if isinstance(stored, Failure):
            return stored
        at = _now(context)
        old = next((i for i in stored.items if i.id == params.replaces), None)
        if params.replaces is not None and old is None:
            return refusal("changed_since_shown", _FACT_CHANGED)
        made = your_fact(params.text, params.memory_type, at, old)
        decision = gate(made, stored.items, parts.looks_secret)
        refused = _bad_fact(decision)
        if refused is not None:
            return refused
        item = new_item(decision)
        if item is not None:
            put = await parts.store.put(item, by)
            if isinstance(put, Failure):
                return put
        for before, after in decided_moves(decision, stored.items, at):
            moved = await parts.store.change(before, after, by)
            if isinstance(moved, Failure):
                return moved
        saved = await parts.store.get(_decided(decision).id)
        if isinstance(saved, Failure):
            return saved
        return MemoryAddReturns(fact=fact_of(saved), at_pos=0)

    return Plan(way=Written(write), state="")


async def memory_decide(
    context: LinkContext, params: MemoryDecideParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to keep or discard a held fact, as `memory review` does.

    A fact kept stays marked as having come after outside text, and
    retires the fact it names. A fact already as you decided, as a repeat
    after a kill finds it, is given back as it is.
    """
    by = ByYou(client)
    parts = context.own.get(MemoryParts)
    item = await _item(parts, params.memory)
    if isinstance(item, Refusal | Failure):
        return item
    done = _decided_already(item, params.keep)
    if item.status != "quarantined" and not done:
        return refusal("bad_request", "Only a held fact is kept or discarded.")

    async def write() -> MemoryDecideReturns | Refusal | Failure:
        at = _now(context)
        now = item
        if not done:
            after = approved(item, at) if params.keep else refused(item, at)
            changed = await parts.store.change(item, after, by)
            if isinstance(changed, Failure):
                return _changed_or(changed)
            now = after
        if now.status == "active":
            retiring = await _retire_named(parts, now, at, by)
            if retiring is not None:
                return _changed_or(retiring)
        return MemoryDecideReturns(fact=fact_of(now), at_pos=0)

    # A fact already as decided has nothing left to be stale about.
    shown = None if done else params.fact_rev
    return Plan(way=Written(write), state=fact_of(item).fact_rev, shown=shown)


async def memory_confirm(
    context: LinkContext, params: MemoryConfirmParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to mark a fact as confirmed now, as `memory upkeep` does with a yes."""
    by = ByYou(client)
    parts = context.own.get(MemoryParts)
    item = await _item(parts, params.memory)
    if isinstance(item, Refusal | Failure):
        return item

    async def write() -> MemoryConfirmReturns | Refusal | Failure:
        at = _now(context)
        after = confirmed(item, at)
        changed = await parts.store.change(item, after, by)
        if isinstance(changed, Failure):
            return _changed_or(changed)
        return MemoryConfirmReturns(at_pos=0)

    return Plan(way=Written(write), state=fact_of(item).fact_rev)


async def memory_use_in_every_chat(
    context: LinkContext, params: MemoryUseInEveryChatParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to let every chat use a fact kept on this Mac, whatever its model.

    The shared fact it corrects, which the other chats went by until now, goes
    out of use in the same act. One that every chat has in the same words is
    given in its place. A fact that every chat may use already, as a repeat after
    a kill finds it, is given back once that is done.
    """
    by = ByYou(client)
    parts = context.own.get(MemoryParts)
    item = await _item(parts, params.memory)
    if isinstance(item, Refusal | Failure):
        return item
    if item.status != "active":
        return refusal("changed_since_shown", _FACT_CHANGED)

    async def write() -> MemoryUseInEveryChatReturns | Refusal | Failure:
        at, now = _now(context), item
        if item.kept_here:
            now = for_every_chat(item, at)
            stored = await parts.store.items()
            if isinstance(stored, Failure):
                return stored
            twin = twin_in_use(now, stored.items)
            if twin is not None:
                return await _give_way_to(parts, item, twin, at, by)
            changed = await parts.store.change(item, now, by)
            if isinstance(changed, Failure):
                return _changed_or(changed)
        retiring = await _retire_named(parts, now, at, by)
        if retiring is not None:
            return _changed_or(retiring)
        return MemoryUseInEveryChatReturns(fact=fact_of(now), at_pos=0)

    # One that every chat uses already has nothing left to be stale about.
    shown = params.fact_rev if item.kept_here else None
    return Plan(way=Written(write), state=fact_of(item).fact_rev, shown=shown)


async def _give_way_to(
    parts: MemoryParts, item: MemoryItem, twin: MemoryItem, at: str, by: ByYou
) -> MemoryUseInEveryChatReturns | Refusal | Failure:
    # Every chat has the kept fact in the same words already. It goes last, so
    # a repeat after a kill still finds it here.
    failed = await _retire_named(parts, for_every_chat(item, at), at, by)
    if failed is None:
        failed = await parts.store.change(item, retired(item, twin.id, at), by)
    if failed is not None:
        return _changed_or(failed)
    return MemoryUseInEveryChatReturns(fact=fact_of(twin), at_pos=0)


async def memory_forget(
    context: LinkContext, params: MemoryForgetParams, client: str
) -> Plan | Refusal:
    """Plan to forget one fact, or every fact in use or held that one session made.

    A forgotten fact's row stays, marked forgotten. Facts forgotten already
    for the same ask are named again, so a repeat after a kill names them.
    """
    by = ByYou(client)
    if (params.memory is None) == (params.session is None):
        return refusal("bad_request", "memory or session: give exactly one.")
    parts = context.own.get(MemoryParts)

    async def write() -> MemoryForgetReturns | Refusal | Failure:
        stored = await parts.store.items()
        if isinstance(stored, Failure):
            return stored
        at = _now(context)
        why, chosen = _to_forget(params, stored.items)
        known = any(item.id == params.memory for item in stored.items)
        if params.memory is not None and not known:
            return refusal("no_such", _NO_SUCH)
        named: list[str] = []
        for item in chosen:
            if item.status != "forgotten":
                after = forgotten(item, why, at)
                changed = await parts.store.change(item, after, by)
                if isinstance(changed, Failure):
                    return _changed_or(changed)
            named.append(item.id)
        return MemoryForgetReturns(forgotten=tuple(named), at_pos=0)

    return Plan(way=Written(write), state="")


async def memory_bring_back(
    context: LinkContext, params: MemoryBringBackParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to undo a forget, so the fact is again in use or held, as it was.

    When a fact in use says the same by now, that one is given back and
    nothing changes. A fact that is there already, as a repeat after a kill
    finds it, is given back as it is.
    """
    by = ByYou(client)
    parts = context.own.get(MemoryParts)
    item = await _item(parts, params.memory)
    if isinstance(item, Refusal | Failure):
        return item
    if item.status not in ("forgotten", *KEPT_STATUSES):
        return refusal("changed_since_shown", _FACT_CHANGED)

    async def write() -> MemoryBringBackReturns | Refusal | Failure:
        if item.status in KEPT_STATUSES:
            return MemoryBringBackReturns(fact=fact_of(item), at_pos=0)
        stored = await parts.store.items()
        if isinstance(stored, Failure):
            return stored
        twin = twin_in_use(item, stored.items)
        if twin is not None:
            return MemoryBringBackReturns(fact=fact_of(twin), at_pos=0)
        changes = await parts.store.changes(item.id)
        if isinstance(changes, Failure):
            return changes
        after = brought_back(item, status_before(changes), _now(context))
        changed = await parts.store.change(item, after, by)
        if isinstance(changed, Failure):
            return _changed_or(changed)
        return MemoryBringBackReturns(fact=fact_of(after), at_pos=0)

    return Plan(way=Written(write), state=fact_of(item).fact_rev)


async def held_facts(context: LinkContext) -> Sequence[AttentionEntry] | Failure:
    """Give an entry for each fact that waits for your yes before it is used.

    A link with no memory, such as the reader where it cannot open one,
    has none.
    """
    parts = context.own.find(MemoryParts)
    if parts is None:
        return ()
    stored = await parts.store.items()
    if isinstance(stored, Failure):
        return stored
    return tuple(
        held_fact_entry(item) for item in stored.items if item.status == "quarantined"
    )


async def _chat_of(context: LinkContext, item: MemoryItem) -> Sequence[Event] | Failure:
    # A fact you typed as one came from no chat.
    if item.session_id is None:
        return ()
    return await context.log.read(item.session_id, 0)


def _source(item: MemoryItem, events: Sequence[Event]) -> MarkedText | None:
    # Only a fact that came after outside text has one, and the log holds it
    # unless the chat was deleted since.
    text = outside_text(item, events)
    if not text:
        return None
    shown = marked(text[:TEXT_CHARS], "outside")
    return MarkedText(
        text=shown.text,
        source=shown.source,
        unseen=shown.unseen,
        cut=len(text) > TEXT_CHARS,
    )


def _now(context: LinkContext) -> str:
    return utc_text(context.clock.now())


async def _item(parts: MemoryParts, memory_id: str) -> MemoryItem | Refusal | Failure:
    item = await parts.store.get(memory_id)
    if isinstance(item, Failure):
        # The store says `invalid_input` for an id that names no item.
        return refusal("no_such", _NO_SUCH) if item.kind == "invalid_input" else item
    return item


def _bad_fact(decision: Decision) -> Refusal | None:
    # A fact saved before, or one that says what a fact in use says, is not
    # refused: it is what you asked for.
    if decision.outcome != "rejected":
        return None
    if decision.reason in ("duplicate", "already_saved"):
        return None
    if decision.reason == "bad_replaces":
        return refusal("changed_since_shown", _FACT_CHANGED)
    return refusal("bad_fact", _BAD_FACT.get(decision.reason, _NOT_SAVED))


def _decided(decision: Decision) -> MemoryItem:
    if decision.item is None:
        raise ValueError("a fact the gate let through names its item")
    return decision.item


def _decided_already(item: MemoryItem, keep: bool) -> bool:
    if keep:
        return item.status == "active" and item.reason == "approved"
    return item.status == "rejected" and item.reason == "rejected"


async def _retire_named(
    parts: MemoryParts, kept: MemoryItem, at: str, by: ByYou
) -> None | Failure:
    # The second write of a yes, as at the terminal. A kill before it
    # leaves a move that `memory check` or a repeat of this act finishes,
    # and the old fact is out of use already.
    stored = await parts.store.items()
    if isinstance(stored, Failure):
        return stored
    named = retired_by_yes(kept, stored.items)
    if named is None:
        return None
    after = retired(named, kept.id, at)
    return await parts.store.change(named, after, by)


def _changed_or(failure: Failure) -> Refusal | Failure:
    # A conflict is the fact changed since it was read, by a run or a
    # command: you look again. Anything else is the store failing.
    if failure.kind == "conflict":
        return refusal("changed_since_shown", _FACT_CHANGED)
    return failure


def _to_forget(
    params: MemoryForgetParams, items: Sequence[MemoryItem]
) -> tuple[str, tuple[MemoryItem, ...]]:
    # The reason saved, and the items it names: those still in use or
    # held, and those this same ask forgot before.
    if params.memory is not None:
        why = FORGOTTEN_IN_APP
        chosen = [item for item in items if item.id == params.memory]
    else:
        why = f"session {params.session} forgotten"
        chosen = [item for item in items if item.session_id == params.session]
    reason = f"forgotten: {why}"
    return why, tuple(
        item
        for item in sorted(chosen, key=lambda each: each.id)
        if item.status in ("active", "quarantined")
        or (item.status == "forgotten" and item.reason == reason)
    )


async def _memory_rev(context: LinkContext) -> str | Failure:
    # A link with no memory shows an empty collection.
    parts = context.own.find(MemoryParts)
    if parts is None:
        return memory_mark((), ())
    stored = await parts.store.items()
    if isinstance(stored, Failure):
        return stored
    return memory_mark(stored.items, stored.skipped)


READS: Mapping[str, ReadHandler] = {
    "memory.list": memory_list,
    "memory.get": memory_get,
}

ACTS: Mapping[str, ActRow] = {
    "memory.add": ActRow(handler=memory_add),
    "memory.decide": ActRow(handler=memory_decide),
    "memory.confirm": ActRow(handler=memory_confirm),
    "memory.use_in_every_chat": ActRow(handler=memory_use_in_every_chat),
    "memory.forget": ActRow(handler=memory_forget),
    "memory.bring_back": ActRow(handler=memory_bring_back),
}

MARKS: Mapping[CollectionName, MarkOf] = {"memory": _memory_rev}
