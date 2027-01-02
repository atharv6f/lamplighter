"""The write gate: what happens to a fact proposed for memory. Pure.

The first check whose condition holds gives the answer, in this order. An
agent's candidate with no source is rejected. One whose id is saved
already answers as saved, so a call run again after a kill gives its first
answer and finishes its writes. Then a run past its most proposals, an
empty or long text, a hidden character, an unknown type, or the look of a
secret is rejected. A change you made to a fact and saved already answers as
saved, or as a duplicate where another fact had the new words, for the same
reason. A correction must name an item in use. A twin, an
item with the same normal text, makes a duplicate, and a fact you said no
to before is not held again. The fact whose words you change is no twin of
its new words, so a change of one capital letter counts. Last, your command
is accepted, a tainted call is held, a quote found in your words is
accepted as yours, and anything else is held as inferred.

A kept item is kept on this Mac and reaches only the sessions kept here. So
an item never takes the place of one that reaches further: a kept twin is no
duplicate of a shared candidate, and a kept item never retires a shared
one. Each would leave the other sessions without the fact. A private
correction of a shared item is saved beside it: the sessions kept here go by
the correction, and the others by the item, until you let the correction out.
"""

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from lamplighter.core.memory_text import folded, hidden_character, normal
from lamplighter.core.your_words import quote_found
from lamplighter.ports import (
    MEMORY_TYPES,
    MOST_TEXT_CHARS,
    MemoryItem,
    MemorySource,
    MemoryType,
    canonical_json,
    in_use,
    visible,
)

type Proposer = Literal["agent", "you"]
type GateOutcome = Literal["accepted", "quarantined", "rejected"]
type LooksSecret = Callable[[str], str | None]

_ID_DIGITS = 12


@dataclass(frozen=True, slots=True)
class Candidate:
    """A fact proposed for memory, with all the gate needs to decide it.

    `type` is the model's word, checked by the gate. `kept_here` is the new
    item's flag, and `sees_kept` whether kept items are visible to the
    caller: the session's flag for `remember`, true for a command.
    `your_words` are the seq and text of each of your messages in the
    session, and only those before `reply_seq` count. `run_count` is how
    many candidates the run proposed before this one. `at` is the time the
    item is saved with: the reply's, so a rerun after a kill is the same.
    """

    text: str
    type: str
    quote: str | None
    replaces: str | None
    proposed_by: Proposer
    session_id: str | None
    reply_seq: int | None
    call_index: int | None
    tainted: bool
    kept_here: bool
    sees_kept: bool
    your_words: tuple[tuple[int, str], ...]
    run_count: int
    max_per_run: int
    at: str


@dataclass(frozen=True, slots=True)
class Decision:
    """What the gate decided, and the writes that carry it out.

    `item` is the item to put when accepted or quarantined, the saved one
    for `already_saved`, or the twin for `duplicate`. `replace` are the ids
    to move to `replaced` now, in order. `confirm` is an active item to mark
    confirmed. `detail` is the character or the rule a refusal names.
    """

    outcome: GateOutcome
    reason: str
    item: MemoryItem | None = None
    replace: tuple[str, ...] = ()
    confirm: str | None = None
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class _Verdict:
    outcome: GateOutcome
    reason: str
    source: MemorySource


def gate(
    candidate: Candidate, stored: Sequence[MemoryItem], looks_secret: LooksSecret
) -> Decision:
    """Decide a candidate against the items saved now.

    `looks_secret` names the secret rule a text breaks, or gives None.
    """
    if candidate.proposed_by == "agent" and _no_source(candidate):
        return Decision("rejected", "no_source")
    own_id = item_id(candidate)
    saved = next((item for item in stored if item.id == own_id), None)
    if saved is not None:
        return _as_saved(saved, stored, candidate.sees_kept)
    text = candidate.text.strip()
    quote = folded(candidate.quote or "") or _text_you_wrote(candidate, text)
    refused = _refused(candidate, text, quote, looks_secret)
    if refused is not None:
        return refused
    changed = _change_saved_already(candidate, text, stored)
    if changed is not None:
        return _as_saved(changed, stored, candidate.sees_kept)
    said = _change_said_already(candidate, text, stored)
    if said is not None:
        return _duplicate(candidate, said)
    if candidate.replaces is not None and not _names_one_in_use(candidate, stored):
        return Decision("rejected", "bad_replaces")
    verdict = _verdict(candidate, quote)
    twin = _twin_decision(candidate, text, stored, own_id, verdict)
    if twin is not None:
        return twin
    item = _item(candidate, own_id, text, quote, verdict)
    if verdict.outcome == "quarantined":
        return Decision("quarantined", verdict.reason, item)
    retired = retirements(item, (*stored, item), candidate.sees_kept)
    return Decision("accepted", verdict.reason, item, retired)


def item_id(candidate: Candidate) -> str:
    """Give the id of the item a candidate makes: the same call and text, the same id.

    A call's id hashes the session, the reply and the call's place in it; a
    command's hashes its time. Both hash the normal form of the text.
    """
    if candidate.proposed_by == "you":
        parts: list[str | int | None] = ["memory", "command", candidate.at]
    else:
        parts = [
            "memory",
            candidate.session_id,
            candidate.reply_seq,
            candidate.call_index,
        ]
    body = canonical_json([*parts, normal(candidate.text)])
    return "m-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:_ID_DIGITS]


def twins(
    text: str, items: Sequence[MemoryItem], kept_here: bool, own_id: str
) -> tuple[MemoryItem, ...]:
    """Give the visible items, other than `own_id`, with the same normal text."""
    wanted = normal(text)
    found = [
        item
        for item in items
        if item.id != own_id
        and visible(item, kept_here)
        and normal(item.text) == wanted
    ]
    return tuple(sorted(found, key=lambda item: item.id))


def retirements(
    item: MemoryItem, items: Sequence[MemoryItem], kept_here: bool
) -> tuple[str, ...]:
    """Give the ids an untainted active item retires, in order and each once.

    First the item its `replaces` names, while that one is still active and
    reaches no further.
    Then each held twin, since your words said what the held copy says.
    Then each active twin that is tainted, or that a correction kept on this
    Mac hides from this session, since your own copy now takes its place.
    A held or tainted item retires nothing.
    """
    if item.status != "active" or item.tainted:
        return ()
    found: list[str] = []
    named = next((other for other in items if other.id == item.replaces), None)
    if (
        named is not None
        and named.status == "active"
        and reaches_as_far(item.kept_here, named.kept_here)
    ):
        found.append(named.id)
    found_twins = twins(item.text, items, kept_here, item.id)
    same = [
        twin for twin in found_twins if reaches_as_far(item.kept_here, twin.kept_here)
    ]
    found += [twin.id for twin in same if twin.status == "quarantined"]
    found += [
        twin.id
        for twin in same
        if twin.status == "active"
        and (twin.tainted or not in_use(twin, items, kept_here))
    ]
    return tuple(dict.fromkeys(found))


def reaches_as_far(kept_here: bool, other_kept: bool) -> bool:
    """Say whether an item of `kept_here` reaches all that one of `other_kept` does.

    A shared item reaches every session, and a kept one only kept
    sessions.
    """
    return other_kept or not kept_here


def _no_source(candidate: Candidate) -> bool:
    return None in (candidate.session_id, candidate.reply_seq, candidate.call_index)


def _as_saved(
    saved: MemoryItem, stored: Sequence[MemoryItem], sees_kept: bool
) -> Decision:
    # The retirements are worked out again from the items as they are now,
    # so those a kill left undone are finished and none is written twice.
    if saved.status == "active":
        retired = retirements(saved, stored, sees_kept)
        return Decision("accepted", "already_saved", saved, retired)
    if saved.status == "quarantined":
        return Decision("quarantined", "already_saved", saved)
    return Decision("rejected", "already_saved", saved)


def _refused(
    candidate: Candidate, text: str, quote: str | None, looks_secret: LooksSecret
) -> Decision | None:
    if candidate.run_count >= candidate.max_per_run:
        return Decision("rejected", "too_many")
    if not text:
        return Decision("rejected", "empty")
    if len(text) > MOST_TEXT_CHARS:
        return Decision("rejected", "too_long")
    hidden = hidden_character(text) or (quote and hidden_character(quote))
    if hidden:
        return Decision("rejected", "hidden_character", detail=hidden)
    if candidate.type not in MEMORY_TYPES:
        return Decision("rejected", "bad_type")
    rule = looks_secret(text) or (quote and looks_secret(quote))
    if rule:
        return Decision("rejected", "looks_secret", detail=rule)
    return None


def _text_you_wrote(candidate: Candidate, text: str) -> str | None:
    # A small model often leaves the quote out. A fact that stands in one of
    # your messages word for word is its own quote.
    found = quote_found(text, candidate.your_words, candidate.reply_seq or 0)
    return folded(text) if found else None


def _names_one_in_use(candidate: Candidate, stored: Sequence[MemoryItem]) -> bool:
    return any(
        item.id == candidate.replaces
        and in_use(item, stored, candidate.sees_kept or _is_own(item, candidate))
        for item in stored
    )


def _is_own(item: MemoryItem, candidate: Candidate) -> bool:
    # A chat you sent out may name what it saved itself while it was kept here.
    return item.session_id is not None and item.session_id == candidate.session_id


def _change_saved_already(
    candidate: Candidate, text: str, stored: Sequence[MemoryItem]
) -> MemoryItem | None:
    # A command's id hashes its time, so your change asked for again after a
    # kill is known by the fact it names and its words, not by its id.
    if candidate.proposed_by != "you" or candidate.replaces is None:
        return None
    return next(
        (
            item
            for item in stored
            if item.status == "active"
            and item.replaces == candidate.replaces
            and item.text == text
        ),
        None,
    )


def _change_said_already(
    candidate: Candidate, text: str, stored: Sequence[MemoryItem]
) -> MemoryItem | None:
    # Your change to words another fact had already saved no new item: the
    # old fact names the one that took its place. The words are compared as
    # that first try compared them. A fact made by a change is left to
    # `_change_saved_already`, so a new capital letter in it still counts.
    if candidate.proposed_by != "you":
        return None
    old = next((item for item in stored if item.id == candidate.replaces), None)
    if old is None or old.replaced_by is None:
        return None
    return next(
        (
            item
            for item in stored
            if item.id == old.replaced_by
            and item.status == "active"
            and item.replaces != old.id
            and normal(item.text) == normal(text)
        ),
        None,
    )


def _duplicate(
    candidate: Candidate, twin: MemoryItem, gone: tuple[str, ...] = ()
) -> Decision:
    # A rerun after the confirm was written finds the same time, so it names
    # the same confirm, and its write changes nothing.
    confirm = twin.id if twin.confirmed_at <= candidate.at else None
    return Decision("rejected", "duplicate", twin, gone, confirm)


def _verdict(candidate: Candidate, quote: str | None) -> _Verdict:
    if candidate.proposed_by == "you":
        return _Verdict("accepted", "command", "you")
    if candidate.tainted:
        return _Verdict("quarantined", "tainted", "agent")
    reply_seq = candidate.reply_seq or 0
    if quote_found(quote, candidate.your_words, reply_seq):
        return _Verdict("accepted", "your_words", "you")
    return _Verdict("quarantined", "inferred", "agent")


def _twin_decision(
    candidate: Candidate,
    text: str,
    stored: Sequence[MemoryItem],
    own_id: str,
    verdict: _Verdict,
) -> Decision | None:
    # Only a twin that reaches every session the candidate would reach
    # makes it a duplicate.
    found = twins(text, stored, candidate.sees_kept, own_id)
    reworded = candidate.replaces if candidate.proposed_by == "you" else None
    same = [
        twin
        for twin in found
        if twin.id != reworded and reaches_as_far(twin.kept_here, candidate.kept_here)
    ]
    used = [twin for twin in same if in_use(twin, stored, candidate.sees_kept)]
    accepted = verdict.outcome == "accepted"
    clean = [twin for twin in used if not twin.tainted]
    if clean:
        if not accepted:
            return Decision("rejected", "duplicate", clean[0])
        # Your change to words another fact has already leaves that one alone
        # in use.
        gone = () if reworded is None else (reworded,)
        return _duplicate(candidate, clean[0], gone)
    if accepted:
        return None
    held = [twin for twin in same if twin in used or twin.status == "quarantined"]
    if held:
        return Decision("rejected", "duplicate", held[0])
    if any(twin.status == "rejected" for twin in same):
        return Decision("rejected", "refused_before")
    return None


def _item(
    candidate: Candidate,
    own_id: str,
    text: str,
    quote: str | None,
    verdict: _Verdict,
) -> MemoryItem:
    from_call = candidate.proposed_by == "agent"
    status = "active" if verdict.outcome == "accepted" else "quarantined"
    # The type check in _refused stopped a type outside MEMORY_TYPES.
    kind = cast(MemoryType, candidate.type)
    return MemoryItem(
        v=1,
        id=own_id,
        type=kind,
        status=status,
        text=text,
        source=verdict.source,
        via="remember" if from_call else "command",
        tainted=candidate.tainted,
        kept_here=candidate.kept_here,
        session_id=candidate.session_id if from_call else None,
        reply_seq=candidate.reply_seq if from_call else None,
        call_index=candidate.call_index if from_call else None,
        quote=quote,
        replaces=candidate.replaces,
        replaced_by=None,
        created_at=candidate.at,
        confirmed_at=candidate.at,
        changed_at=candidate.at,
        reason=verdict.reason,
    )
